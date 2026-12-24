"""Settings edited in the web UI: read them and change them.

Only sections that say ``exposed = True`` are visible here. A new section stays hidden until it
says so, so internal values (login, signing keys) can never become readable or editable by
accident. Sections are found by themselves (``core/settings/sections/``), so a new one needs no
change here.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, status
from fastapi.exceptions import RequestValidationError

from filmarr.api.deps import CurrentUserDep, SettingsStoreDep
from filmarr.api.security import KEY_NOT_ENOUGH
from filmarr.core.auth import AuthMethod
from filmarr.core.settings import (
    InvalidSettingError,
    SettingsSection,
    SettingsStore,
    UnknownSettingError,
)
from filmarr.core.settings.sections.audioarr import AudioarrSettings

router = APIRouter(prefix="/settings", tags=["settings"])

_CHANGES = Body(
    description=(
        "The fields to change. Fields that are left out keep their value. For a secret, null "
        "or an empty string removes the stored value."
    ),
    examples=[{"public_url": "https://filmarr.example.org"}],
)


def _exposed(store: SettingsStore, name: str) -> SettingsSection:
    section_class = store.section_classes.get(name)
    if section_class is None or not section_class.exposed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no settings section {name!r}")
    return store.section(name)


def _rejected(fields: dict[str, str]) -> RequestValidationError:
    """A store error as a 422 in the same shape as FastAPI's own, without the rejected value."""
    return RequestValidationError(
        [
            {"type": "value_error", "loc": ("body", *_location(field)), "msg": reason}
            for field, reason in fields.items()
        ]
    )


def _location(field: str) -> list[str | int]:
    return [int(part) if part.isdigit() else part for part in field.split(".")]


@router.get("")
async def get_all_settings(store: SettingsStoreDep) -> dict[str, dict[str, Any]]:
    """All sections the web UI edits. Secrets appear only as ``<field>_set``."""
    return {
        name: section.public_dump()
        for name, section in store.sections().items()
        if type(section).exposed
    }


@router.get("/{section}")
async def get_settings_section(section: str, store: SettingsStoreDep) -> dict[str, Any]:
    """One section. Secrets appear only as ``<field>_set``."""
    return _exposed(store, section).public_dump()


@router.patch("/{section}")
async def change_settings_section(
    section: str,
    store: SettingsStoreDep,
    user: CurrentUserDep,
    changes: Annotated[dict[str, Any], _CHANGES],
) -> dict[str, Any]:
    """Change some fields of one section and return it as it is afterwards. A new address of
    another server needs its secret again (422 without it)."""
    current = _exposed(store, section)
    if (
        user.method is AuthMethod.API_KEY
        and isinstance(current, AudioarrSettings)
        and changes.get("share_settings")
        and not current.share_settings
    ):
        # Else the key could hand itself every secret there is.
        raise HTTPException(status.HTTP_403_FORBIDDEN, KEY_NOT_ENOUGH)
    unknown = sorted(set(changes) - set(type(current).model_fields))
    if unknown:
        raise _rejected(dict.fromkeys(unknown, "unknown setting"))
    try:
        updated = await store.update(section, changes)
    except InvalidSettingError as error:
        raise _rejected(error.errors) from None
    except UnknownSettingError as error:  # pragma: no cover - checked above
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    return updated.public_dump()
