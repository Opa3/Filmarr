"""The hint that a newer release of Filmarr is out (``docs/updates.md``).

The switch and the GitHub token are the settings section ``updates`` (Einstellungen →
Verbindungen); here is the answer and the test of the token with the values of the form.
"""

import asyncio
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, SettingsStoreDep
from filmarr.connections import get_update_checker
from filmarr.core.settings import InvalidSettingError, UnknownSettingError
from filmarr.core.settings.sections.updates import UpdatesSettings
from filmarr.core.updates import (
    REPOSITORY,
    SERVICE,
    Release,
    UpdateStatus,
    classify,
    image_name,
    parse_releases,
)
from filmarr.core.updates.checker import TIMEOUT
from filmarr.integrations.base import IntegrationAuthError, IntegrationError, ServiceStatus

router = APIRouter(prefix="/system/update", tags=["system"])

_FORM = Body(
    description=(
        "The values of the form, saved or not. Fields that are left out keep their stored "
        "value. Nothing is saved."
    )
)


class ReleaseOut(BaseModel):
    version: str
    """``0.5.0``, as the compose file names the tag."""
    name: str
    notes: str
    """The notes of the release, in Markdown. Show them as text, not as HTML."""
    published_at: datetime
    url: str
    """The page of the release on GitHub."""


def _release_out(release: Release) -> ReleaseOut:
    return ReleaseOut(
        version=release.version,
        name=release.name,
        notes=release.body,
        published_at=release.published_at,
        url=release.url,
    )


class UpdateOut(BaseModel):
    status: UpdateStatus
    """``off``: the hint is switched off. ``ok``: GitHub answered. Otherwise why it did not:
    ``needs_token``, ``token_rejected``, ``rate_limited``, ``unreachable`` or ``invalid``."""
    message: str | None
    """What went wrong, in English, as the connection words it."""
    current: str
    """The running version."""
    current_known: bool
    """The running version is a release version. Otherwise nothing is compared."""
    update_available: bool
    latest: ReleaseOut | None
    """The highest release there is, also when it is not newer than the running one."""
    newer: list[ReleaseOut]
    """Releases newer than the running version, the highest first, at most ten."""
    image: str
    """The image without a tag, ``ghcr.io/opa3/filmarr``."""
    compose_line: str | None
    """The line for the compose file that installs the newest release, only if there is one:
    ``image: ghcr.io/opa3/filmarr:0.5.0``."""
    service: str
    """Name of the container in the compose file, for ``yams start <service>``."""
    checked_at: datetime | None


@router.get("")
async def update_hint(context: ContextDep, refresh: bool = False) -> UpdateOut:
    """Whether a newer release than the running one exists, with its notes and the compose
    line to install it. Reads GitHub only while the hint is switched on (Einstellungen →
    Verbindungen); the answer is kept for six hours (fifteen minutes after a failure) and
    ``refresh`` asks GitHub now."""
    found = await get_update_checker(context).state(force=refresh)
    image = image_name()
    return UpdateOut(
        status=found.status,
        message=found.message,
        current=found.current,
        current_known=found.current_known,
        update_available=found.update_available,
        latest=_release_out(found.latest) if found.latest else None,
        newer=[_release_out(release) for release in found.newer],
        image=image,
        compose_line=f"image: {image}:{found.newer[0].version}" if found.newer else None,
        service=SERVICE,
        checked_at=found.checked_at,
    )


@router.post("/test")
async def test_token(
    context: ContextDep,
    store: SettingsStoreDep,
    changes: Annotated[dict[str, Any] | None, _FORM] = None,
) -> ServiceStatus:
    """Read the releases of Filmarr on GitHub with the token of the form and name the newest
    one. Changes nothing."""
    try:
        settings = store.preview(UpdatesSettings.section, changes or {})
    except InvalidSettingError as error:
        raise RequestValidationError(
            [
                {"type": "value_error", "loc": ("body", *field.split(".")), "msg": reason}
                for field, reason in error.errors.items()
            ]
        ) from None
    except UnknownSettingError as error:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body",), "msg": str(error)}]
        ) from None
    if not isinstance(settings, UpdatesSettings):  # pragma: no cover
        raise TypeError("the section updates has an unexpected type")
    checker = get_update_checker(context)
    source = checker.source(settings)
    try:
        async with asyncio.timeout(TIMEOUT):
            releases = parse_releases(await source.list())
    except TimeoutError:
        return ServiceStatus(ok=False, message="GitHub: request timed out")
    except IntegrationError as error:
        return ServiceStatus(
            ok=False,
            message=classify(error, has_token=source.has_token)[1],
            auth_failed=isinstance(error, IntegrationAuthError),
        )
    finally:
        await source.aclose()
    if not releases:
        return ServiceStatus(ok=True, message=f"GitHub: {REPOSITORY} found, no release yet")
    return ServiceStatus(
        ok=True,
        version=releases[0].version,
        message=f"GitHub: {REPOSITORY} found, newest release {releases[0].version}",
    )
