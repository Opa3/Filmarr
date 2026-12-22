"""Write the history (table ``events``): who or what did what, and when.

Notifications and reports to Hermes read this table later, so every step that matters to a
person belongs here. Every call that changes something in another service is recorded as
``action.*`` with who caused it.
"""

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.events import Event

SYSTEM = "system"
"""Actor of what Filmarr does by itself."""
HERMES = "hermes"
"""Actor of what the chat agent asks for."""


def record(
    session: AsyncSession,
    event_type: str,
    message: str,
    *,
    actor: str = SYSTEM,
    data: dict[str, Any] | None = None,
    connection_id: int | None = None,
    title_id: int | None = None,
    occurred_at: datetime | None = None,
) -> Event:
    """Add an event to the session. It is written together with the caller's change.

    ``event_type`` is ``area.what`` (``connection.down``, ``request.created``,
    ``action.approved``). ``actor`` is ``user:<login>`` for a person (``Principal.actor``),
    ``HERMES`` or ``SYSTEM``. ``data`` must never contain credentials or download links.
    ``occurred_at`` only for something Filmarr learns after the fact (a service reports when
    it happened); otherwise the event carries the time it is written.
    """
    area, dot, what = event_type.partition(".")
    if not (area and dot and what):
        raise ValueError(f"event type {event_type!r} must look like 'area.what'")
    event = Event(
        event_type=event_type,
        message=message,
        actor=actor,
        data=data or {},
        connection_id=connection_id,
        title_id=title_id,
    )
    if occurred_at is not None:
        if occurred_at.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")
        event.occurred_at = occurred_at
    session.add(event)
    return event
