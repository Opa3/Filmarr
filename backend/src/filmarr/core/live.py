"""Live updates for the web UI (FP-12.6): new events and runs of the sync, as soon as they
happen.

One loop per process reads the events after the last ID it has seen and the times the sources of
the sync last ran, and hands both to every subscriber (the open ``/api/v1/live`` streams). The
history and the state of the sync stay the only sources, so nothing else in Filmarr has to
announce changes. A run of the sync matters on its own: the progress of a download changes the
queue without writing an event.

The loop runs only while somebody listens. A subscriber that cannot keep up gets ``RESET``
instead of what it missed and reloads everything it shows.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.context import AppContext
from filmarr.db.models.events import Event
from filmarr.db.models.sync import SyncState

logger = logging.getLogger(__name__)

POLL_EVERY = 1.0
"""Seconds between two looks at the database."""
QUEUE_SIZE = 200
BATCH = 500


@dataclass(frozen=True, slots=True)
class LiveEvent:
    """A new entry of the history."""

    id: int
    occurred_at: datetime
    event_type: str
    actor: str
    message: str | None
    data: dict[str, Any]
    connection_id: int | None
    title_id: int | None

    @classmethod
    def of(cls, event: Event) -> "LiveEvent":
        return cls(
            id=event.id,
            occurred_at=event.occurred_at,
            event_type=event.event_type,
            actor=event.actor,
            message=event.message,
            data=dict(event.data or {}),
            connection_id=event.connection_id,
            title_id=event.title_id,
        )


@dataclass(frozen=True, slots=True)
class SyncRun:
    """Sources of the sync that ran since the last look, such as ``radarr.queue``."""

    sources: tuple[str, ...]


class _Reset:
    def __repr__(self) -> str:
        return "RESET"


RESET: Final = _Reset()
"""Put into a subscription in place of what it missed."""

type LiveItem = LiveEvent | SyncRun | _Reset


@dataclass(eq=False)
class Subscription:
    queue: asyncio.Queue[LiveItem] = field(default_factory=lambda: asyncio.Queue(QUEUE_SIZE))
    start: int = 0
    """Last event ID before the subscription began."""

    def offer(self, item: LiveItem) -> None:
        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            # Too slow: drop what is waiting and tell the reader to reload.
            while not self.queue.empty():
                self.queue.get_nowait()
            self.queue.put_nowait(RESET)


class LiveFeed:
    """``autostart``: the loop starts with the first subscriber and stops after the last one.
    Without it, ``prime`` and ``poll`` are called by hand (the tests)."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        interval: float = POLL_EVERY,
        autostart: bool = True,
    ) -> None:
        self._session_factory = session_factory
        self._interval = interval
        self._autostart = autostart
        self._subscribers: set[Subscription] = set()
        self._last = 0
        self._runs: dict[str, datetime | None] = {}
        self._primed = False
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    @property
    def position(self) -> int:
        """Last event ID handed out."""
        return self._last

    @property
    def subscribers(self) -> int:
        return len(self._subscribers)

    @property
    def running(self) -> bool:
        return self._task is not None

    async def prime(self) -> None:
        """Start at the end of the history and at the current runs of the sync."""
        async with self._session_factory() as session:
            self._last = await session.scalar(select(func.max(Event.id))) or 0
            self._runs = await self._read_runs(session)
        self._primed = True

    @contextlib.asynccontextmanager
    async def subscribe(self) -> AsyncIterator[Subscription]:
        async with self._lock:
            if not self._primed:
                await self.prime()
            if self._autostart and self._task is None:
                self._task = asyncio.create_task(self._run(), name="live-feed")
        subscription = Subscription(start=self._last)
        self._subscribers.add(subscription)
        try:
            yield subscription
        finally:
            self._subscribers.discard(subscription)
            if not self._subscribers:
                await self._stop()

    async def since(self, after: int, *, limit: int) -> list[LiveEvent]:
        """Events after ``after`` up to the current position, oldest first."""
        async with self._session_factory() as session:
            rows = await session.scalars(
                select(Event)
                .where(Event.id > after, Event.id <= self._last)
                .order_by(Event.id)
                .limit(limit)
            )
            return [LiveEvent.of(row) for row in rows]

    async def poll(self) -> int:
        """Hand new events and runs of the sync to every subscriber. Returns how many items."""
        async with self._session_factory() as session:
            rows = (
                await session.scalars(
                    select(Event).where(Event.id > self._last).order_by(Event.id).limit(BATCH)
                )
            ).all()
            events = [LiveEvent.of(row) for row in rows]
            runs = await self._read_runs(session)
        ran = tuple(
            sorted(
                source
                for source, at in runs.items()
                if at is not None and at != self._runs.get(source)
            )
        )
        self._runs = runs
        items: list[LiveItem] = [*events]
        if ran:
            items.append(SyncRun(ran))
        for event in events:
            self._last = event.id
        for item in items:
            for subscription in list(self._subscribers):
                subscription.offer(item)
        return len(items)

    async def aclose(self) -> None:
        await self._stop()

    @staticmethod
    async def _read_runs(session: AsyncSession) -> dict[str, datetime | None]:
        states = await session.scalars(select(SyncState))
        return {state.source: state.last_run_at for state in states}

    async def _stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            # The next listener starts from what is there then.
            self._primed = False

    async def _run(self) -> None:
        while True:
            try:
                await self.poll()
            except Exception:
                logger.exception("Live updates: reading the history failed")
            await asyncio.sleep(self._interval)


def build_live_feed(context: AppContext) -> LiveFeed:
    return LiveFeed(context.session_factory)


def get_live_feed(context: AppContext) -> LiveFeed:
    """The feed of this application (one instance)."""
    return context.service(build_live_feed)
