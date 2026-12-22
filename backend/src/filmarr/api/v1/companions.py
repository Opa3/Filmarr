"""The sister apps (``docs/audioarr.md``). The address, the API key and the public address of
AudioARR are the settings section ``audioarr`` (``/api/v1/settings/audioarr``); here is the test
of the connection with the values of the form."""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body
from fastapi.exceptions import RequestValidationError

from filmarr.api.deps import ContextDep, SettingsStoreDep
from filmarr.connections import build_audioarr, get_companions
from filmarr.core.settings import InvalidSettingError, UnknownSettingError
from filmarr.core.settings.sections.audioarr import AudioarrSettings
from filmarr.integrations.base import ServiceStatus

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/companions", tags=["companions"])

_FORM = Body(
    description=(
        "The values of the form, saved or not. Fields that are left out keep their stored "
        "value. Nothing is saved."
    )
)


@router.post("/audioarr/test")
async def test_audioarr(
    context: ContextDep,
    store: SettingsStoreDep,
    changes: Annotated[dict[str, Any] | None, _FORM] = None,
) -> ServiceStatus:
    """Ask AudioARR for its version with the address and API key of the form."""
    try:
        settings = store.preview(AudioarrSettings.section, changes or {})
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
    if not isinstance(settings, AudioarrSettings):  # pragma: no cover
        raise TypeError("the section audioarr has an unexpected type")
    if not settings.configured():
        names = ", ".join(settings.missing())
        return ServiceStatus(ok=False, message=f"Not set up yet: {names} missing")
    companions = get_companions(context)
    async with build_audioarr(settings, transport=companions.audioarr_transport) as client:
        result = await client.status()
    return ServiceStatus(
        ok=result.ok,
        version=result.version,
        message=result.message,
        auth_failed=result.auth_failed,
    )
