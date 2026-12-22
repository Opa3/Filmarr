"""History: who or what did what, and when."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import UTCDateTime


class Event(Base):
    """Append-only, written through ``core.events.record``.

    IDs are never handed out twice (``AUTOINCREMENT``): notifications and reports to Hermes
    read the history by ID.

    The references are loose on purpose (plain numbers, no foreign keys): the tables they point
    to belong to other parts of Filmarr and arrive later, and an event outlives what it talks
    about.
    """

    __tablename__ = "events"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    """``area.what``, such as ``connection.down``, ``request.created``, ``action.approved``.
    A plain string: new events need no migration."""
    actor: Mapped[str] = mapped_column(String(255), default="system")
    """``user:<login>`` for people, ``hermes`` for the chat agent, ``system`` for Filmarr."""
    message: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """Details of the event. Must never contain credentials or download links."""

    connection_id: Mapped[int | None] = mapped_column(index=True)
    """The connection (a service) the event is about."""
    title_id: Mapped[int | None] = mapped_column(index=True)
    """The film or series the event is about."""

    def __repr__(self) -> str:
        return f"<Event {self.id} {self.event_type}>"
