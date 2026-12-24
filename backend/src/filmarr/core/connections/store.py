"""Stored connections: create, change, delete, and turn a row into a ``ConnectionConfig``.

Credentials are stored encrypted (``core.crypto``) and never leave this module in plain text,
except inside a ``ConnectionConfig`` for an adapter. Nothing here commits: the caller saves the
change together with its own (and with the events this module records).
"""

import logging
import secrets as _random
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.connections.kinds import (
    Authentication,
    InvalidOptionsError,
    check_options,
    kind_info,
    position,
)
from filmarr.core.crypto import SecretCipher, SecretDecryptionError
from filmarr.core.events import SYSTEM, record
from filmarr.core.settings.base import BaseUrl, TrimmedStr
from filmarr.core.settings.destinations import ENTER_AGAIN, same_server
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.logging import register_secret

logger = logging.getLogger(__name__)

WEBHOOK_SECRET_BYTES = 32


class ConnectionNotFoundError(LookupError):
    def __init__(self, connection_id: int) -> None:
        super().__init__(f"no connection with id {connection_id}")
        self.connection_id = connection_id


class ConnectionExistsError(Exception):
    """There is a connection of this kind already: one per kind."""

    def __init__(self, kind: ServiceKind) -> None:
        super().__init__(f"there is a {kind.value} connection already")
        self.kind = kind


class InvalidConnectionError(ValueError):
    """The values cannot be saved. ``errors`` maps the field to the reason."""

    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__("; ".join(f"{name}: {reason}" for name, reason in errors.items()))
        self.errors = errors


class UnreadableCredentialsError(Exception):
    """A stored credential does not belong to the current key (``/config/secret.key``)."""

    def __init__(self, name: str) -> None:
        super().__init__(
            f"{name}: the stored credentials cannot be decrypted with the current key, "
            "enter them again"
        )


class ConnectionDraft(BaseModel):
    """A new connection, or new values to test before saving."""

    model_config = ConfigDict(extra="forbid")

    kind: ServiceKind
    name: TrimmedStr = ""
    """Empty: the name of the service."""
    base_url: BaseUrl
    public_url: BaseUrl = ""
    username: TrimmedStr = ""
    api_key: SecretStr | None = None
    password: SecretStr | None = None
    options: dict[str, Any] = {}
    enabled: bool = True


class ConnectionChanges(BaseModel):
    """Changes to a stored connection. Only the fields that are sent count.

    A secret, ``public_url`` or ``username`` sent as ``null`` or ``""`` is removed. A secret that
    is left out keeps its stored value, but only for the server it was entered for: with an
    address of another server it has to be sent again.
    """

    model_config = ConfigDict(extra="forbid")

    name: TrimmedStr | None = None
    base_url: BaseUrl | None = None
    public_url: BaseUrl | None = None
    username: TrimmedStr | None = None
    api_key: SecretStr | None = None
    password: SecretStr | None = None
    options: dict[str, Any] | None = None
    enabled: bool | None = None


_ACCESS_FIELDS = frozenset({"base_url", "username", "api_key", "password", "options"})
"""Changing one of these makes the last check meaningless."""


@dataclass
class _Values:
    """The plain values of a connection while they are worked on."""

    name: str
    base_url: str
    public_url: str | None = None
    username: str | None = None
    api_key: str | None = None
    password: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    @classmethod
    def of_draft(cls, draft: ConnectionDraft) -> "_Values":
        return cls(
            name=draft.name,
            base_url=draft.base_url,
            public_url=draft.public_url or None,
            username=draft.username or None,
            api_key=_plain(draft.api_key),
            password=_plain(draft.password),
            options=dict(draft.options),
            enabled=draft.enabled,
        )

    @classmethod
    def of_row(cls, connection: Connection, cipher: SecretCipher) -> "_Values":
        """Stored values. A credential that cannot be decrypted counts as missing."""
        return cls(
            name=connection.name,
            base_url=connection.base_url,
            public_url=connection.public_url,
            username=connection.username,
            api_key=_decrypt_or_none(cipher, connection.api_key),
            password=_decrypt_or_none(cipher, connection.password),
            options=dict(connection.options),
            enabled=connection.enabled,
        )

    def changed(self, changes: ConnectionChanges) -> "_Values":
        sent = changes.model_fields_set
        updated = replace(self)
        if "name" in sent:
            updated.name = changes.name or ""
        if "base_url" in sent:
            updated.base_url = changes.base_url or ""
        if "public_url" in sent:
            updated.public_url = changes.public_url or None
        if "username" in sent:
            updated.username = changes.username or None
        if "api_key" in sent:
            updated.api_key = _plain(changes.api_key)
        if "password" in sent:
            updated.password = _plain(changes.password)
        if "options" in sent:
            updated.options = dict(changes.options or {})
        if "enabled" in sent and changes.enabled is not None:
            updated.enabled = changes.enabled
        return updated

    def checked(self, kind: ServiceKind) -> "_Values":
        """The values as they are saved. Raises ``InvalidConnectionError``."""
        info = kind_info(kind)
        errors: dict[str, str] = {}
        if not self.base_url:
            errors["base_url"] = "an address is needed"
        if info.authentication is Authentication.API_KEY and not self.api_key:
            errors["api_key"] = "an API key is needed"
        if self.password and not self.username:
            errors["username"] = "a password needs a user name"
        try:
            options = check_options(kind, self.options)
        except InvalidOptionsError as error:
            errors.update({f"options.{name}": reason for name, reason in error.errors.items()})
            options = {}
        if errors:
            raise InvalidConnectionError(errors)
        return replace(self, name=self.name or info.label, options=options)

    def config(self, connection_id: int, kind: ServiceKind) -> ConnectionConfig:
        return ConnectionConfig(
            id=connection_id,
            kind=kind,
            name=self.name or kind_info(kind).label,
            base_url=self.base_url,
            api_key=SecretStr(self.api_key) if self.api_key else None,
            username=self.username,
            password=SecretStr(self.password) if self.password else None,
            public_url=self.public_url,
            options=dict(self.options),
        )


def _plain(secret: SecretStr | None) -> str | None:
    value = secret.get_secret_value().strip() if secret is not None else ""
    return value or None


def _decrypt_or_none(cipher: SecretCipher, token: str | None) -> str | None:
    if token is None:
        return None
    try:
        value = cipher.decrypt(token)
    except SecretDecryptionError:
        return None
    register_secret(value)
    return value


def _changed(connection: Connection, before: _Values, changes: ConnectionChanges) -> _Values:
    """The connection with the changes, checked. A stored credential does not go along to
    another server (``core/settings/destinations.py``). Raises ``InvalidConnectionError``."""
    after = before.changed(changes)
    if after.base_url and not same_server(before.base_url, after.base_url):
        moved = [
            name
            for name in ("api_key", "password")
            if getattr(connection, name) is not None and name not in changes.model_fields_set
        ]
        if moved:
            raise InvalidConnectionError(dict.fromkeys(moved, ENTER_AGAIN))
    return after.checked(connection.kind)


def _encrypt(cipher: SecretCipher, value: str | None) -> str | None:
    return cipher.encrypt(value) if value else None


# ------------------------------------------------------------------------------ reading


async def list_connections(session: AsyncSession) -> list[Connection]:
    """All connections, in the order of the catalog."""
    rows = (await session.scalars(select(Connection))).all()
    return sorted(rows, key=lambda row: position(row.kind))


async def get_connection(session: AsyncSession, connection_id: int) -> Connection:
    connection = await session.get(Connection, connection_id)
    if connection is None:
        raise ConnectionNotFoundError(connection_id)
    return connection


async def connection_of_kind(session: AsyncSession, kind: ServiceKind) -> Connection | None:
    """The connection of this kind, switched on or not."""
    return await session.scalar(select(Connection).where(Connection.kind == kind))


def to_config(connection: Connection, cipher: SecretCipher) -> ConnectionConfig:
    """What an adapter gets. Raises ``UnreadableCredentialsError``."""
    try:
        api_key = cipher.decrypt(connection.api_key) if connection.api_key else None
        password = cipher.decrypt(connection.password) if connection.password else None
    except SecretDecryptionError:
        raise UnreadableCredentialsError(connection.name) from None
    return ConnectionConfig(
        id=connection.id,
        kind=connection.kind,
        name=connection.name,
        base_url=connection.base_url,
        api_key=SecretStr(api_key) if api_key else None,
        username=connection.username,
        password=SecretStr(password) if password else None,
        public_url=connection.public_url,
        options=dict(connection.options),
    )


def draft_config(draft: ConnectionDraft) -> ConnectionConfig:
    """New values as an adapter would get them, to test them before saving."""
    return _Values.of_draft(draft).checked(draft.kind).config(0, draft.kind)


def changed_config(
    connection: Connection, cipher: SecretCipher, changes: ConnectionChanges
) -> ConnectionConfig:
    """A stored connection with changes that are not saved, to test them first. A credential
    that is not sent is the stored one, unless the address leads to another server."""
    values = _changed(connection, _Values.of_row(connection, cipher), changes)
    return values.config(connection.id, connection.kind)


# ------------------------------------------------------------------------------ writing


async def create_connection(
    session: AsyncSession,
    cipher: SecretCipher,
    draft: ConnectionDraft,
    *,
    actor: str = SYSTEM,
) -> Connection:
    """Add the connection of a kind. Raises ``ConnectionExistsError``,
    ``InvalidConnectionError``. Flushes, so the new row has its ID."""
    values = _Values.of_draft(draft).checked(draft.kind)
    if await connection_of_kind(session, draft.kind) is not None:
        raise ConnectionExistsError(draft.kind)
    connection = Connection(
        kind=draft.kind,
        name=values.name,
        base_url=values.base_url,
        public_url=values.public_url,
        username=values.username,
        api_key=_encrypt(cipher, values.api_key),
        password=_encrypt(cipher, values.password),
        options=values.options,
        enabled=values.enabled,
        webhook_secret=cipher.encrypt(new_webhook_secret()),
        state=ConnectionState.UNKNOWN,
        failures=0,
    )
    session.add(connection)
    await session.flush()
    record(
        session,
        "connection.created",
        f"Verbindung zu {connection.name} angelegt",
        actor=actor,
        connection_id=connection.id,
        data={"kind": connection.kind.value},
    )
    return connection


async def update_connection(
    session: AsyncSession,
    cipher: SecretCipher,
    connection: Connection,
    changes: ConnectionChanges,
    *,
    actor: str = SYSTEM,
) -> bool:
    """Apply the changes. Raises ``InvalidConnectionError``.

    Returns whether the connection needs a new check: an address, a credential or an option
    changed, or it was switched on.
    """
    before = _Values.of_row(connection, cipher)
    after = _changed(connection, before, changes)
    sent = changes.model_fields_set
    switched_on = after.enabled and not connection.enabled
    access_changed = any(getattr(before, name) != getattr(after, name) for name in _ACCESS_FIELDS)

    connection.name = after.name
    connection.base_url = after.base_url
    connection.public_url = after.public_url
    connection.username = after.username
    # A credential that is not sent stays as it is stored, also one that cannot be decrypted:
    # the check then says so (``UnreadableCredentialsError``).
    if "api_key" in sent:
        connection.api_key = _encrypt(cipher, after.api_key)
    if "password" in sent:
        connection.password = _encrypt(cipher, after.password)
    connection.options = after.options
    connection.enabled = after.enabled
    connection.updated_at = utcnow()
    if access_changed:
        # The pause between checks starts anew; the state stays until the next check tells
        # otherwise, so a service that was down and is fine now still reports that it is up.
        connection.failures = 0

    if before.enabled != after.enabled:
        record(
            session,
            "connection.enabled" if after.enabled else "connection.disabled",
            f"Verbindung zu {connection.name} "
            + ("eingeschaltet" if after.enabled else "abgeschaltet"),
            actor=actor,
            connection_id=connection.id,
            data={"kind": connection.kind.value},
        )
    if sent - {"enabled"}:
        record(
            session,
            "connection.changed",
            f"Verbindung zu {connection.name} geändert",
            actor=actor,
            connection_id=connection.id,
            data={"kind": connection.kind.value, "fields": sorted(sent - {"enabled"})},
        )
    return after.enabled and (access_changed or switched_on)


async def delete_connection(
    session: AsyncSession, connection: Connection, *, actor: str = SYSTEM
) -> None:
    """Remove the connection. What other tables keep about it is theirs to clean up."""
    record(
        session,
        "connection.deleted",
        f"Verbindung zu {connection.name} gelöscht",
        actor=actor,
        connection_id=connection.id,
        data={"kind": connection.kind.value},
    )
    await session.delete(connection)


# ------------------------------------------------------------------------------ webhooks


def new_webhook_secret() -> str:
    return _random.token_urlsafe(WEBHOOK_SECRET_BYTES)


def webhook_secret(connection: Connection, cipher: SecretCipher) -> str | None:
    """The secret the service sends with its webhook calls. ``None``: it cannot be decrypted
    with the current key, and only a new one helps."""
    return _decrypt_or_none(cipher, connection.webhook_secret)


def renew_webhook_secret(
    connection: Connection, cipher: SecretCipher, *, actor: str = SYSTEM, session: AsyncSession
) -> str:
    """Give the connection a new webhook secret. The old one stops working at once."""
    secret = new_webhook_secret()
    connection.webhook_secret = cipher.encrypt(secret)
    register_secret(secret)
    record(
        session,
        "connection.webhook_renewed",
        f"Neues Geheimnis für die Webhooks von {connection.name}",
        actor=actor,
        connection_id=connection.id,
        data={"kind": connection.kind.value},
    )
    return secret


def note_webhook(connection: Connection, when: datetime) -> None:
    connection.last_webhook_at = when
