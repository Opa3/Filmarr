"""Live updates as Server-Sent Events (FP-12.6): ``GET /api/v1/live``.

- ``event: history``: a new event, with its ID as event ID (``data``: ID, time, type, actor,
  message, details, connection, title).
- ``event: sync``: sources of the sync ran (``data``: ``{"sources": ["radarr.queue", ...]}``);
  the queue and the progress of downloads may have changed without an event.
- ``event: reset``: too much was missed, reload what the page shows.

A browser that loses the connection reconnects by itself and sends ``Last-Event-ID``; the
stream first sends the events it missed. A comment line every 15 seconds keeps proxies from
closing the connection. Only for admins, like every route below ``/api``.

Not in the OpenAPI description: a stream that never ends does not fit there, and a test that
calls every documented route would wait for it forever. ``/api/v1/events`` is the list of the
history (system page).
"""

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Annotated, Any

from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse

from filmarr.api.deps import ContextDep
from filmarr.core.live import LiveEvent, LiveFeed, SyncRun, get_live_feed

router = APIRouter(prefix="/live", tags=["live"])

KEEPALIVE_SECONDS = 15.0
BACKLOG = 200
"""Events sent after a reconnect at most. More missed events: ``reset``."""
RETRY_MS = 3000
RESET_FRAME = "event: reset\ndata: {}\n\n"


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


async def stream_live(
    feed: LiveFeed,
    *,
    last_event_id: int | None = None,
    keepalive: float = KEEPALIVE_SECONDS,
) -> AsyncGenerator[str]:
    yield f"retry: {RETRY_MS}\n\n"
    async with feed.subscribe() as subscription:
        sent = subscription.start
        if last_event_id is not None and last_event_id < subscription.start:
            missed = await feed.since(last_event_id, limit=BACKLOG + 1)
            if len(missed) > BACKLOG:
                yield RESET_FRAME
            else:
                for event in missed:
                    yield _frame(event)
        while True:
            try:
                item = await asyncio.wait_for(subscription.queue.get(), keepalive)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            if isinstance(item, SyncRun):
                yield _sync_frame(item)
            elif isinstance(item, LiveEvent):
                if item.id <= sent:
                    continue
                sent = item.id
                yield _frame(item)
            else:
                yield RESET_FRAME


def _last_event_id(value: str | None) -> int | None:
    if value is None or not value.strip().isdigit():
        return None
    return int(value.strip())


@router.get("", include_in_schema=False)
async def live(
    context: ContextDep, last_event_id: Annotated[str | None, Header()] = None
) -> StreamingResponse:
    return StreamingResponse(
        stream_live(get_live_feed(context), last_event_id=_last_event_id(last_event_id)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
