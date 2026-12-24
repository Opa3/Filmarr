"""Live updates as Server-Sent Events (FP-12.6): ``GET /api/v1/live``.

- ``event: history``: a new event, with its ID as event ID (``data``: ID, time, type, actor,
  message, details, connection, title).
- ``event: sync``: sources of the sync ran (``data``: ``{"sources": ["radarr.queue", ...]}``);
  the queue and the progress of downloads may have changed without an event.
- ``event: reset``: too much was missed, reload what the page shows.

A browser that loses the connection reconnects by itself and sends ``Last-Event-ID``; the
stream first sends the events it missed. A comment line every 15 seconds keeps proxies from
closing the connection.

A stream ends with the login it was opened with. Admins get everything. A reader gets the
history of the titles, as ``/api/v1/activity/history`` shows it to them, and of problems and
actions only that there is something new (no text, no details), so their pages reload. Nothing
else of the history reaches a reader.

Not in the OpenAPI description: a stream that never ends does not fit there, and a test that
calls every documented route would wait for it forever. ``/api/v1/events`` is the list of the
history (system page).
"""

import asyncio
import json
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse

from filmarr.api.deps import AuthDep, ContextDep, CurrentUserDep
from filmarr.api.security import authenticate
from filmarr.core.auth import Principal
from filmarr.core.live import LiveEvent, LiveFeed, SyncRun, get_live_feed
from filmarr.core.titles.events import EVENT_TYPES

router = APIRouter(prefix="/live", tags=["live"])

KEEPALIVE_SECONDS = 15.0
BACKLOG = 200
"""Events sent after a reconnect at most. More missed events: ``reset``."""
RETRY_MS = 3000
RESET_FRAME = "event: reset\ndata: {}\n\n"
_READER_HINTS = ("problem.", "action.")
"""Events a reader learns of without their text and details: pages they see reload on them."""


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _frame(event: LiveEvent) -> str:
    payload = {
        "id": event.id,
        "occurred_at": event.occurred_at.isoformat(),
        "event_type": event.event_type,
        "actor": event.actor,
        "message": event.message,
        "data": event.data,
        "connection_id": event.connection_id,
        "title_id": event.title_id,
    }
    return f"id: {event.id}\nevent: history\ndata: {_json(payload)}\n\n"


def _sync_frame(run: SyncRun) -> str:
    return f"event: sync\ndata: {_json({'sources': list(run.sources)})}\n\n"


def _for_reader(event: LiveEvent) -> LiveEvent | None:
    """What of ``event`` a reader may see, ``None``: nothing."""
    if event.event_type in EVENT_TYPES:
        return event
    if event.event_type.startswith(_READER_HINTS):
        return replace(event, actor="", message=None, data={}, connection_id=None)
    return None


async def stream_live(
    feed: LiveFeed,
    *,
    reader: bool = False,
    caller: Callable[[], Principal | None] | None = None,
    last_event_id: int | None = None,
    keepalive: float = KEEPALIVE_SECONDS,
) -> AsyncGenerator[str]:
    """``caller``: who the stream is for by now. Asked again before everything it sends: the
    connection may be older than a logout or a new role."""

    def frame(event: LiveEvent) -> str | None:
        shown = _for_reader(event) if reader else event
        return None if shown is None else _frame(shown)

    yield f"retry: {RETRY_MS}\n\n"
    async with feed.subscribe() as subscription:
        sent = subscription.start
        if last_event_id is not None and last_event_id < subscription.start:
            missed = await feed.since(last_event_id, limit=BACKLOG + 1)
            if len(missed) > BACKLOG:
                yield RESET_FRAME
            else:
                for event in missed:
                    if (text := frame(event)) is not None:
                        yield text
        while True:
            try:
                item = await asyncio.wait_for(subscription.queue.get(), keepalive)
            except TimeoutError:
                item = None
            if caller is not None:
                user = caller()
                if user is None:
                    return
                reader = not user.is_admin
            if item is None:
                yield ": ping\n\n"
            elif isinstance(item, SyncRun):
                yield _sync_frame(item)
            elif isinstance(item, LiveEvent):
                if item.id <= sent:
                    continue
                sent = item.id
                if (text := frame(item)) is not None:
                    yield text
            else:
                yield RESET_FRAME


def _last_event_id(value: str | None) -> int | None:
    if value is None or not value.strip().isdigit():
        return None
    return int(value.strip())


@router.get("", include_in_schema=False)
async def live(
    context: ContextDep,
    request: Request,
    auth: AuthDep,
    user: CurrentUserDep,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    return StreamingResponse(
        stream_live(
            get_live_feed(context),
            reader=not user.is_admin,
            caller=lambda: authenticate(request, auth)[0],
            last_event_id=_last_event_id(last_event_id),
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
