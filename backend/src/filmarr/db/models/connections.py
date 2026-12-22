"""Connections to the services Filmarr talks to: one per kind of service."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import StrEnumType, UTCDateTime
from filmarr.integrations.base import ServiceKind


class ConnectionState(StrEnum):
    """What the last check of a connection found."""

    UNKNOWN = "unknown"
    """Not checked yet."""
    OK = "ok"
    DOWN = "down"
    """Not reachable, or it answered in a way Filmarr cannot use."""
    AUTH_FAILED = "auth_failed"
    """The service refused the credentials (or the address Filmarr comes from)."""
    NO_ADAPTER = "no_adapter"
    """This version of Filmarr cannot talk to this kind of service yet."""


class Connection(Base):
    """One service. Read and written only by ``core.connections``.

    There is one instance of every service, so there is at most one row per kind. Other
    tables point to ``id`` later; IDs are never handed out twice (``AUTOINCREMENT``), so a
    reference to a deleted connection never lands on a new one.
    """

    __tablename__ = "connections"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ServiceKind] = mapped_column(StrEnumType(ServiceKind), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(500))
    """How Filmarr reaches the service."""
    public_url: Mapped[str | None] = mapped_column(String(500))
    """For links a person clicks. Empty: ``base_url``."""
    username: Mapped[str | None] = mapped_column(String(255))
    api_key: Mapped[str | None] = mapped_column(Text)
    """Ciphertext (``core.crypto``)."""
    password: Mapped[str | None] = mapped_column(Text)
    """Ciphertext (``core.crypto``)."""
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """Per kind, checked by ``core.connections.kinds``."""
    enabled: Mapped[bool] = mapped_column(default=True)
    webhook_secret: Mapped[str] = mapped_column(Text)
    """Ciphertext. The service sends it with every webhook call (``/api/hooks/<kind>``)."""

    state: Mapped[ConnectionState] = mapped_column(
        StrEnumType(ConnectionState), default=ConnectionState.UNKNOWN
    )
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_ok_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    failures: Mapped[int] = mapped_column(default=0)
    """Failed checks in a row. The pause between checks grows with it."""
    version: Mapped[str | None] = mapped_column(String(100))
    instance_name: Mapped[str | None] = mapped_column(String(255))
    last_error: Mapped[str | None] = mapped_column(Text)
    last_webhook_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    """When a person last changed the connection. Checks do not touch it."""

    def __repr__(self) -> str:
        return f"<Connection {self.id} {self.kind}>"
