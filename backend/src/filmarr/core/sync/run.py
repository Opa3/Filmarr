"""One run of one source of the sync, and the bookkeeping around it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.db.models.sync import SyncState
from filmarr.integrations.base import ConnectionConfig

BACKOFF_BASE = timedelta(seconds=30)
BACKOFF_MAX = timedelta(minutes=30)


def backoff(failures: int) -> timedelta:
    """Pause after ``failures`` failed runs in a row: 30 s, 1 min, 2 min, ... at most 30 min."""
    seconds = BACKOFF_BASE.total_seconds() * 2 ** min(max(failures - 1, 0), 16)
    return timedelta(seconds=min(seconds, BACKOFF_MAX.total_seconds()))


@dataclass
class Run:
    """What a source gets for one run."""

    session_factory: async_sessionmaker[AsyncSession]
    connection: ConnectionConfig
    now: datetime
    baseline: bool
    """The first run of this source for this connection: learn what is there, write no
    events."""
    cursor: dict[str, Any] = field(default_factory=dict)
    """Where reading stopped last time. A source changes it; it is kept if the run succeeds."""
    touched: set[int] = field(default_factory=set)
    """Titles whose rows changed: their status is worked out again after the run."""

    @property
    def connection_id(self) -> int:
        return self.connection.id

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            yield session


def state_snapshot(state: SyncState | None, connection_id: int) -> tuple[dict[str, Any], bool]:
    """Cursor and "first run" of a stored state, as a run of ``connection_id`` sees it."""
    if state is None or state.connection_id != connection_id:
        return {}, True
    return dict(state.cursor or {}), state.last_ok_at is None


def is_due(state: SyncState | None, connection_id: int, now: datetime) -> bool:
    if state is None or state.connection_id != connection_id or state.next_run_at is None:
        return True
    return state.next_run_at <= now


def note_success(state: SyncState, run: Run, every: timedelta, finished_at: datetime) -> None:
    state.connection_id = run.connection_id
    state.last_run_at = run.now
    state.last_ok_at = finished_at
    state.failures = 0
    state.last_error = None
    state.next_run_at = run.now + every
    state.cursor = run.cursor


def note_failure(state: SyncState, connection_id: int, now: datetime, error: str) -> timedelta:
    if state.connection_id != connection_id:
        state.connection_id = connection_id
        state.cursor = {}
        state.last_ok_at = None
        state.failures = 0
    state.failures += 1
    state.last_run_at = now
    state.last_error = error[:1000]
    pause = backoff(state.failures)
    state.next_run_at = now + pause
    return pause
