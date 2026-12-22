"""What happened, newest first (table ``events``)."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from filmarr.api.deps import SessionDep
from filmarr.db.models.events import Event

router = APIRouter(prefix="/events", tags=["events"])


class EventOut(BaseModel):
    id: int
    occurred_at: datetime
    event_type: str
    """``area.what``, such as ``connection.down``, ``request.created``, ``action.approved``."""
    actor: str
    """``user:<login>``, ``hermes`` or ``system``."""
    message: str | None
    data: dict[str, Any]
    connection_id: int | None
    title_id: int | None


@router.get("")
async def list_events(
    session: SessionDep,
    event_type: Annotated[str | None, Query(max_length=64)] = None,
    actor: Annotated[str | None, Query(max_length=255)] = None,
    connection_id: int | None = None,
    title_id: int | None = None,
    since: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[EventOut]:
    """The history, newest first.

    ``event_type`` ending in a dot (``action.``) matches all events of that area. ``since``:
    only events at or after this time.
    """
    query = select(Event)
    if event_type:
        if event_type.endswith("."):
            query = query.where(Event.event_type.startswith(event_type, autoescape=True))
        else:
            query = query.where(Event.event_type == event_type)
    if actor:
        query = query.where(Event.actor == actor)
    if connection_id is not None:
        query = query.where(Event.connection_id == connection_id)
    if title_id is not None:
        query = query.where(Event.title_id == title_id)
    if since is not None:
        query = query.where(Event.occurred_at >= since)
    query = query.order_by(Event.occurred_at.desc(), Event.id.desc())
    events = await session.scalars(query.limit(limit).offset(offset))
    return [
        EventOut(
            id=event.id,
            occurred_at=event.occurred_at,
            event_type=event.event_type,
            actor=event.actor,
            message=event.message,
            data=event.data or {},
            connection_id=event.connection_id,
            title_id=event.title_id,
        )
        for event in events
    ]
