"""The hint that a newer release of Filmarr is out (``docs/updates.md``).

The switch and the GitHub token are the settings section ``updates`` (Einstellungen →
Verbindungen); here is the answer and the test of the token with the values of the form. Where
``arr`` runs on the server, a newer release can also be installed from here.
"""

import asyncio
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi import status as http_status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from filmarr.api.deps import (
    ContextDep,
    CurrentUserDep,
    SessionDep,
    SettingsStoreDep,
)
from filmarr.connections import get_update_checker
from filmarr.context import AppContext
from filmarr.core.auth import AuthMethod
from filmarr.core.events import record
from filmarr.core.settings import InvalidSettingError, UnknownSettingError
from filmarr.core.settings.sections.updates import UpdatesSettings
from filmarr.core.updates import (
    REPOSITORY,
    SERVICE,
    InstallerBusyError,
    InstallerUnavailableError,
    InstallJobState,
    InstallState,
    InstallStep,
    Release,
    UpdateInstaller,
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


# --- Installing it, where ``arr`` runs --------------------------------------------------------


def _build_installer(context: AppContext) -> UpdateInstaller:
    return UpdateInstaller(context.config.arr_dir)


def _installer(context: ContextDep) -> UpdateInstaller:
    return context.service(_build_installer)


InstallerDep = Annotated[UpdateInstaller, Depends(_installer)]


class InstallJobOut(BaseModel):
    id: str
    """The ``request_id`` of the request it belongs to."""
    old: str
    new: str
    state: InstallJobState
    """``running``, ``done``, ``failed`` (nothing was replaced, the old version ran on),
    ``rolled_back`` (the new version did not run, the old one does again, with its settings) or
    ``broken`` (neither runs)."""
    step: InstallStep
    code: str
    """Why it did not go well: ``crashed``, ``no_space``, ... Empty if it did."""
    detail: str
    """What Docker or the log said. Show it as text."""
    started_at: datetime | None
    finished_at: datetime | None


class InstallOut(BaseModel):
    available: bool
    """``arr`` runs on the server and takes requests (``arr updater on``)."""
    request_id: str | None
    """The request that ``arr`` has not taken yet; with ``POST`` the new one."""
    requested_at: datetime | None
    job: InstallJobOut | None
    """The update under way, else the last one."""


class InstallRequest(BaseModel):
    version: str = Field(max_length=40)
    """One of ``newer`` in ``GET /system/update``."""


def _install_out(state: InstallState) -> InstallOut:
    job = state.job
    return InstallOut(
        available=state.available,
        request_id=state.waiting_id,
        requested_at=state.waiting_since,
        job=InstallJobOut.model_validate(job, from_attributes=True) if job else None,
    )


@router.get("/install")
async def update_install_state(installer: InstallerDep) -> InstallOut:
    """Whether ``arr`` can install a newer release from here, and how far it is with it."""
    return _install_out(await asyncio.to_thread(installer.state))


@router.post("/install", status_code=http_status.HTTP_202_ACCEPTED)
async def install_update(
    body: InstallRequest,
    session: SessionDep,
    user: CurrentUserDep,
    context: ContextDep,
    installer: InstallerDep,
) -> InstallOut:
    """Ask ``arr`` on the server to bring Filmarr to a newer release. It copies the settings
    before and goes back if the new version does not run. Only for admins who are signed in
    themselves, not with the API key. 409 if ``arr`` takes no requests here, is busy, or the
    version is not one of the newer releases."""
    if user.method is AuthMethod.API_KEY:
        raise HTTPException(
            http_status.HTTP_403_FORBIDDEN,
            "Ein Update kann nur ein angemeldeter Admin starten, nicht der API-Key",
        )
    known = await get_update_checker(context).state()
    if body.version not in {release.version for release in known.newer}:
        raise HTTPException(
            http_status.HTTP_409_CONFLICT, "Diese Version ist kein neueres Release von Filmarr"
        )
    before = await asyncio.to_thread(installer.state)
    if before.available and not before.busy:
        # Before arr hears of it: it may stop Filmarr at any moment then.
        text = f"Update von {known.current} auf {body.version} angefordert durch {user.name}"
        record(session, "system.update", text, actor=user.actor)
        await session.commit()
    try:
        request_id = await asyncio.to_thread(installer.request, body.version)
    except InstallerBusyError:
        raise HTTPException(http_status.HTTP_409_CONFLICT, "Ein Update läuft schon") from None
    except InstallerUnavailableError:
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            "arr nimmt hier keine Aufträge an. Auf dem Server: sudo arr updater on",
        ) from None
    out = _install_out(await asyncio.to_thread(installer.state))
    return out.model_copy(update={"request_id": request_id})


@router.delete("/install", status_code=http_status.HTTP_204_NO_CONTENT)
async def withdraw_update(installer: InstallerDep) -> None:
    """Take the request back while ``arr`` has not started with it. 409 if it has."""
    if not await asyncio.to_thread(installer.withdraw):
        raise HTTPException(http_status.HTTP_409_CONFLICT, "Der Auftrag wartet nicht mehr")
