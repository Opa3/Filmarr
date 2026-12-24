"""Settings that both apps need, entered once (``docs/einstellungen-teilen.md``).

The same module reads the same in AudioARR (``audioarr/core/companion/transfer.py``): three
groups, each a list of sections with the fields that make sense in both apps.

- ``ai``: the language model, with its keys and models. The limits stay per app.
- ``channels``: how messages leave the app (ntfy, Matrix, mail, webhook): the addresses and
  logins, not the switches or what each channel reports.
- ``downloads``: where Prowlarr, SABnzbd and qBittorrent are and how to log in. In Filmarr they
  are connections: ``url`` is the address of the connection. Categories and the like belong to
  the app and stay as they are.

One side ``offer``s its values (what it hands out to the other app's API key), the other
``compare``s them with its own and ``apply``s the ones the person chose. A field that holds
nothing (or its default) at the source is not offered: taking over never empties a field. A
field that holds nothing (or its default) here counts as "new" and is filled without asking, a
field that holds another value only when the person agrees to overwrite it.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, SecretStr, ValidationError

from filmarr.context import AppContext
from filmarr.core.connections.store import (
    ConnectionChanges,
    ConnectionDraft,
    InvalidConnectionError,
    UnreadableCredentialsError,
    connection_of_kind,
    create_connection,
    to_config,
    update_connection,
)
from filmarr.core.events import SYSTEM
from filmarr.core.settings import InvalidSettingError, SettingsSection
from filmarr.core.settings.destinations import with_offered_secrets
from filmarr.core.settings.sections.ai import AiSettings
from filmarr.db.models.connections import Connection
from filmarr.integrations.base import ServiceKind

logger = logging.getLogger(__name__)

type Group = Literal["ai", "channels", "downloads"]
type Status = Literal["new", "same", "different"]

GROUPS: tuple[Group, ...] = ("ai", "channels", "downloads")

_CHANNELS: dict[str, tuple[str, ...]] = {
    "email": ("host", "port", "security", "username", "password", "sender", "to"),
    "ntfy": ("url", "topic", "token"),
    "matrix": ("homeserver_url", "room", "access_token"),
    "webhook": ("url", "format"),
}
_DOWNLOADS: dict[str, tuple[str, ...]] = {
    "prowlarr": ("url", "api_key"),
    "sabnzbd": ("url", "api_key"),
    "qbittorrent": ("url", "username", "password", "api_key"),
}
_KINDS = {
    "prowlarr": ServiceKind.PROWLARR,
    "sabnzbd": ServiceKind.SABNZBD,
    "qbittorrent": ServiceKind.QBITTORRENT,
}
_CONNECTION_FIELDS = {"url": "base_url", "username": "username"}
"""Neutral name to the name on a connection; the secrets keep theirs."""
_SECRET_CONNECTION_FIELDS = frozenset({"api_key", "password"})


def layout(group: Group) -> dict[str, tuple[str, ...]]:
    """The sections of a group and their fields, in the order they are shown."""
    if group == "ai":
        # Everything of the section but the limits: a second app may have a smaller budget.
        return {
            "ai": tuple(name for name in AiSettings.model_fields if not name.startswith("max_"))
        }
    return _CHANNELS if group == "channels" else _DOWNLOADS


class Shared(BaseModel):
    """What one app hands out to the other: ``GET /api/v1/companion/settings/{group}``."""

    app: Literal["audioarr", "filmarr"]
    version: str
    group: Group
    sections: dict[str, dict[str, Any]]
    """Section name to field to value, secrets in plain text."""


class Row(BaseModel):
    """One field of the other app, as it compares with this one."""

    section: str
    field: str
    secret: bool
    """Secrets are compared, but never shown: ``own`` and ``other`` are ``None``."""
    status: Status
    own: Any | None = None
    other: Any | None = None


class TransferResult(BaseModel):
    applied: int
    """How many fields were written."""
    errors: dict[str, str]
    """Sections that could not be taken over, with the fields and the reason, no values."""


@dataclass(frozen=True)
class Applied:
    result: TransferResult
    check: list[int]
    """Connections that were created or whose access changed: they want a check soon."""


def plain(value: Any) -> Any:
    """A value as it goes over the wire: secrets in plain text, enums as their value."""
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple | list):
        return [plain(entry) for entry in value]
    return value


@dataclass(frozen=True)
class Own:
    """What this app has in one section, as plain values."""

    values: Mapping[str, Any]
    """Every field this app knows in the section; nothing entered is ``None`` or empty."""
    empty: frozenset[str]
    """The fields that hold nothing of their own: no value, or the one they start with."""
    secrets: frozenset[str]


def _of_section(section: SettingsSection, fields: tuple[str, ...]) -> Own:
    model = type(section)
    known = [name for name in fields if name in model.model_fields]
    values = {name: plain(getattr(section, name)) for name in known}
    empty = frozenset(
        name
        for name in known
        if values[name] is None
        or values[name] in ("", [])
        or values[name] == plain(model.model_fields[name].default)
    )
    return Own(values, empty, model.secret_fields())


def _of_connection(connection: Connection | None, context: AppContext) -> Own:
    fields = ("url", "username", "api_key", "password")
    if connection is None:
        return Own({}, frozenset(fields), _SECRET_CONNECTION_FIELDS)
    api_key = password = None
    try:
        config = to_config(connection, context.cipher)
    except UnreadableCredentialsError:
        pass  # Credentials of another key count as not entered.
    else:
        api_key = plain(config.api_key)
        password = plain(config.password)
    values = {
        "url": connection.base_url,
        "username": connection.username,
        "api_key": api_key,
        "password": password,
    }
    return Own(
        values,
        frozenset(name for name, value in values.items() if not value),
        _SECRET_CONNECTION_FIELDS,
    )


async def _read(context: AppContext, group: Group) -> dict[str, Own]:
    """Every section of the group as this app has it now."""
    if group != "downloads":
        return {
            name: _of_section(context.settings_store.section(name), fields)
            for name, fields in layout(group).items()
        }
    async with context.session_factory() as session:
        return {
            name: _of_connection(await connection_of_kind(session, _KINDS[name]), context)
            for name in layout(group)
        }


async def offer(context: AppContext, group: Group) -> dict[str, dict[str, Any]]:
    """What this app hands out for ``group``: the fields that hold something of their own."""
    offered: dict[str, dict[str, Any]] = {}
    for name, own in (await _read(context, group)).items():
        values = {
            field: own.values[field]
            for field in layout(group)[name]
            if field in own.values and field not in own.empty
        }
        if values:
            offered[name] = values
    return offered


def _rows(
    owns: Mapping[str, Own], group: Group, offered: Mapping[str, Mapping[str, Any]]
) -> list[Row]:
    rows: list[Row] = []
    for name, fields in layout(group).items():
        own = owns[name]
        values = offered.get(name, {})
        for field in fields:
            known = field in own.values or field in own.empty
            if field not in values or not known:
                continue
            other = values[field]
            mine = own.values.get(field)
            if mine == other:
                status: Status = "same"
            elif field in own.empty:
                status = "new"
            else:
                status = "different"
            secret = field in own.secrets
            rows.append(
                Row(
                    section=name,
                    field=field,
                    secret=secret,
                    status=status,
                    own=None if secret else mine,
                    other=None if secret else other,
                )
            )
    return rows


async def compare(
    context: AppContext, group: Group, offered: Mapping[str, Mapping[str, Any]]
) -> list[Row]:
    """The other app's values against this app's, for the fields both know."""
    return _rows(await _read(context, group), group, offered)


async def apply(
    context: AppContext,
    group: Group,
    offered: Mapping[str, Mapping[str, Any]],
    *,
    overwrite: bool,
) -> Applied:
    """Write the new fields, and the different ones if ``overwrite``. A section whose values
    are not accepted here (another version) is left as it is and named in ``errors``."""
    rows = _rows(await _read(context, group), group, offered)
    wanted = {"new", "different"} if overwrite else {"new"}
    changes: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.status in wanted:
            changes.setdefault(row.section, {})[row.field] = offered[row.section][row.field]
    errors: dict[str, str] = {}
    check: list[int] = []
    applied = 0
    if group == "downloads":
        applied, check = await _apply_connections(context, changes, offered, errors)
    else:
        for section, chosen in changes.items():
            before = context.settings_store.section(section)
            values = with_offered_secrets(before, chosen, offered[section])
            try:
                await context.settings_store.update(section, values)
            except InvalidSettingError as error:
                errors[section] = "; ".join(f"{name}: {why}" for name, why in error.errors.items())
                logger.warning(
                    "Settings of %s not taken over from the sister app: %s",
                    section,
                    errors[section],
                )
                continue
            applied += len(chosen)
    if applied:
        logger.info("Settings taken over from the sister app: %s (%d fields)", group, applied)
    return Applied(TransferResult(applied=applied, errors=errors), check)


async def _apply_connections(
    context: AppContext,
    changes: Mapping[str, Mapping[str, Any]],
    offered: Mapping[str, Mapping[str, Any]],
    errors: dict[str, str],
) -> tuple[int, list[int]]:
    applied = 0
    check: list[int] = []
    for section, values in changes.items():
        kind = _KINDS[section]
        fields = {
            _CONNECTION_FIELDS.get(name, name): SecretStr(value)
            if name in _SECRET_CONNECTION_FIELDS
            else value
            for name, value in values.items()
        }
        if "url" in values:
            # The credentials belong to the address: what the other app has for it, or none.
            for name in _SECRET_CONNECTION_FIELDS & set(layout("downloads")[section]):
                secret = offered[section].get(name)
                fields.setdefault(name, SecretStr(secret) if secret else None)
        try:
            async with context.session_factory() as session:
                connection = await connection_of_kind(session, kind)
                if connection is None:
                    connection = await create_connection(
                        session, context.cipher, ConnectionDraft(kind=kind, **fields), actor=SYSTEM
                    )
                    needs_check = connection.enabled
                else:
                    needs_check = await update_connection(
                        session,
                        context.cipher,
                        connection,
                        ConnectionChanges(**fields),
                        actor=SYSTEM,
                    )
                await session.commit()
                if needs_check:
                    check.append(connection.id)
        except InvalidConnectionError as error:
            errors[section] = "; ".join(
                f"{_neutral(name)}: {why}" for name, why in error.errors.items()
            )
            continue
        except ValidationError as error:
            errors[section] = "; ".join(
                f"{_neutral('.'.join(str(part) for part in item['loc']))}: {item['msg']}"
                for item in error.errors(
                    include_input=False, include_context=False, include_url=False
                )
            )
            continue
        applied += len(values)
    for section, why in errors.items():
        logger.warning("Connection %s not taken over from the sister app: %s", section, why)
    return applied, check


def _neutral(name: str) -> str:
    return "url" if name == "base_url" else name
