"""The runs that keep the history of playbacks (FP-25.2).

Three sources, each with its own row in ``sync_states`` (so a failing one is asked less often
and shows on the overview, and the live updates of the web UI hear about every run):

- ``playback.sessions`` every 30 seconds: what runs now. Opens, updates and closes playbacks.
- ``playback.activity`` every 5 minutes: the activity log of Jellyfin, for what the sessions
  missed (a short playback between two looks, a time when Filmarr was not running). Its first
  run reads all Jellyfin still has.
- ``playback.states`` every 6 hours: the accounts and what each of them last played
  (``watch_states``). Its first run also writes one playback per account and entry that no
  other source has, from the last time it was played, so the evaluations do not start at zero.

The webhook plugin of Jellyfin adds starts and stops the moment they happen (``take``). All
ways lead through ``Recorder``, which keeps a playback reported twice as one row. One lock
around every run keeps two runs from writing the same rows at once.
"""

import asyncio
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, Protocol, cast

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.sync.run import Run, is_due, note_failure, note_success, state_snapshot
from filmarr.db.base import utcnow
from filmarr.db.models.playback import (
    MediaAccount,
    Playback,
    PlaybackEnd,
    PlaybackSource,
    WatchStateRow,
)
from filmarr.db.models.sync import SyncState
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.mediaserver.base import (
    MAX_PAGE_SIZE,
    ActivityEntry,
    ActivityKind,
    MediaEventKind,
    MediaItem,
    MediaKind,
    MediaNotFoundError,
    MediaServerEvent,
    MediaUser,
    Page,
    PlaybackSession,
    WatchState,
    collect_pages,
)
from filmarr.logging import redact

from .record import (
    LOOKBACK,
    STALE,
    WATCHED_KINDS,
    Recorder,
    Sighting,
    SightingKind,
    close_stale,
    close_vanished,
    fill_from_states,
    link_titles,
)

logger = logging.getLogger(__name__)

SESSIONS = "playback.sessions"
ACTIVITY = "playback.activity"
STATES = "playback.states"

SESSIONS_EVERY = timedelta(seconds=30)
ACTIVITY_EVERY = timedelta(minutes=5)
STATES_EVERY = timedelta(hours=6)
STALE_AFTER = timedelta(days=2)
"""Watched states older than this are no ground for saying something was not watched, and for
deleting anything."""
FIRST_ACTIVITY = timedelta(days=400)
"""How far back the first run reads the activity log: all Jellyfin still has."""
ACTIVITY_OVERLAP = timedelta(minutes=5)
"""Each run reads a little of what the last one read: lines with the same second."""
MAX_LOOKUPS = 100
"""Entries of the activity log looked up at Jellyfin per run. The rest waits for the next."""


async def watched_outdated(
    session: AsyncSession, *, enabled: bool, now: datetime
) -> tuple[Literal["off", "stale"] | None, datetime | None]:
    """Why what the accounts have watched is not current (``off``: the playbacks are not
    written down; ``stale``: not read for two days), and when it was read last."""
    state = await session.get(SyncState, STATES)
    read_at = state.last_ok_at if state is not None else None
    if not enabled:
        return "off", read_at
    if read_at is None or now - read_at > STALE_AFTER:
        return "stale", read_at
    return None, read_at


class PlaybackServer(Protocol):
    """What the watcher reads from Jellyfin."""

    async def list_sessions(self) -> list[PlaybackSession]: ...

    async def list_users(self) -> list[MediaUser]: ...

    async def list_watched(
        self, user_id: str, *, start: int = 0, limit: int = 200
    ) -> Page[WatchState]: ...

    async def list_started(
        self, user_id: str, *, start: int = 0, limit: int = 200
    ) -> Page[WatchState]: ...

    async def activity_log(
        self, since: datetime, *, start: int = 0, limit: int = 200
    ) -> Page[ActivityEntry]: ...

    async def get_item(self, item_id: str) -> MediaItem | None: ...


class AdapterSource(Protocol):
    """Where the watcher gets Jellyfin: ``filmarr.connections.Connections`` in the application,
    a test double in the tests."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[object]: ...


@dataclass
class TickResult:
    sources: dict[str, Any] = field(default_factory=dict)
    running: int = 0
    """Playbacks running after the tick: the next one comes sooner while somebody watches."""

    def summary(self) -> dict[str, Any]:
        return {"sources": self.sources, "running": self.running}


def _item_of(row: Playback) -> MediaItem:
    kind = MediaKind(row.item_kind) if row.item_kind in MediaKind else MediaKind.OTHER
    return MediaItem(
        id=row.item_id,
        kind=kind,
        name=row.name,
        year=row.year,
        series_id=row.series_item_id,
        series_name=row.series_name,
        season_number=row.season_number,
        episode_number=row.episode_number,
        episode_number_end=row.episode_number_end,
    )


class Watcher:
    """Runs the sources. One per application (``jobs/handlers/playback.py``)."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        adapters: AdapterSource,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session_factory = session_factory
        self._adapters = adapters
        self._clock = clock
        self._lock = asyncio.Lock()

    async def _config(self) -> ConnectionConfig | None:
        try:
            return await self._adapters.config(ServiceKind.JELLYFIN)
        except UnreadableCredentialsError:
            return None  # the connections page says so

    # ----------------------------------------------------------------------- tick

    async def tick(self, *, force: bool = False) -> TickResult:
        """Run every source that is due (all of them with ``force``)."""
        result = TickResult()
        config = await self._config()
        if config is not None:
            for name, every, work in (
                (SESSIONS, SESSIONS_EVERY, self._sessions),
                (ACTIVITY, ACTIVITY_EVERY, self._activity),
                (STATES, STATES_EVERY, self._states),
            ):
                await self._source(result, config, name, every, work, force=force)
        async with self._lock, self._session_factory() as session:
            closed = await close_stale(session, now=self._clock())
            result.running = await self._running(session)
            await session.commit()
        if closed:
            result.sources["stale"] = {"closed": closed}
        return result

    async def _running(self, session: AsyncSession) -> int:
        rows = await session.scalars(select(Playback.id).where(Playback.ended_at.is_(None)))
        return len(rows.all())

    async def _source(
        self,
        result: TickResult,
        config: ConnectionConfig,
        name: str,
        every: timedelta,
        work: Callable[[PlaybackServer, Run], Any],
        *,
        force: bool,
    ) -> None:
        async with self._lock:
            now = self._clock()
            async with self._session_factory() as session:
                state = await session.get(SyncState, name)
                if not force and not is_due(state, config.id, now):
                    return
                cursor, baseline = state_snapshot(state, config.id)
            run = Run(self._session_factory, config, now, baseline, cursor)
            try:
                async with self._adapters.build(config) as adapter:
                    outcome = await work(cast(PlaybackServer, adapter), run)
            except Exception as error:
                message = redact(f"{type(error).__name__}: {error}")
                async with self._session_factory() as session:
                    state = await session.get(SyncState, name) or SyncState(
                        source=name, failures=0, cursor={}
                    )
                    session.add(state)
                    pause = note_failure(state, config.id, now, message)
                    await session.commit()
                log = logger.warning if state.failures < 3 else logger.info
                log("Playback %s failed, next try in %ds: %s", name, pause.total_seconds(), message)
                result.sources[name] = {"error": message}
                return
            async with self._session_factory() as session:
                state = await session.get(SyncState, name) or SyncState(
                    source=name, failures=0, cursor={}
                )
                session.add(state)
                note_success(state, run, every, self._clock())
                await session.commit()
            result.sources[name] = outcome

    # ------------------------------------------------------------------- sessions

    async def _sessions(self, server: PlaybackServer, run: Run) -> dict[str, Any]:
        sessions = await server.list_sessions()
        async with run.session() as session:
            recorder = Recorder(session, run.connection_id)
            running: set[int] = set()
            for found in sessions:
                if found.user_id is None or found.item.kind not in WATCHED_KINDS:
                    continue
                row = await recorder.record(
                    Sighting(
                        kind=SightingKind.RUNNING,
                        source=PlaybackSource.SESSIONS,
                        at=run.now,
                        user_id=found.user_id,
                        user_name=found.user_name,
                        item=found.item,
                        device=found.device,
                        client=found.client,
                        method=found.method.value if found.method else None,
                        session_id=found.id or None,
                        position=found.position,
                        progress=found.progress,
                        paused=found.paused,
                        bitrate=found.bitrate,
                        remote=found.remote,
                        reasons=found.transcode_reasons,
                    ),
                    now=run.now,
                )
                if row is not None:
                    await session.flush()
                    running.add(row.id)
            closed = await close_vanished(session, run.connection_id, running, now=run.now)
            await link_titles(session, run.connection_id)
            await session.commit()
        return {"running": len(running), "new": recorder.created, "closed": closed}

    # --------------------------------------------------------------- activity log

    async def _activity(self, server: PlaybackServer, run: Run) -> dict[str, Any]:
        last_at = _moment(run.cursor.get("last_at"))
        last_id = int(run.cursor.get("last_id") or 0)
        since = last_at - ACTIVITY_OVERLAP if last_at else run.now - FIRST_ACTIVITY
        entries = await collect_pages(
            lambda start: server.activity_log(since, start=start, limit=MAX_PAGE_SIZE),
            max_pages=200,
        )
        fresh = sorted(
            {
                entry.id: entry
                for entry in entries
                if entry.kind is not ActivityKind.OTHER
                and entry.user_id
                and entry.item_id
                and (entry.id > last_id or last_at is None or entry.at > last_at)
            }.values(),
            key=lambda entry: (entry.at, entry.id),
        )
        async with run.session() as session:
            await self._ensure_accounts(server, session, run)
            items = await _known_items(session, run.connection_id, fresh)
            recorder = Recorder(session, run.connection_id)
            lookups = 0
            done: ActivityEntry | None = None
            for entry in fresh:
                if entry.item_id is None or entry.user_id is None:
                    continue  # left out above already
                if entry.item_id not in items:
                    if lookups >= MAX_LOOKUPS:
                        break  # the rest comes with the next run
                    lookups += 1
                    items[entry.item_id] = await server.get_item(entry.item_id)
                item = items[entry.item_id]
                if item is not None:
                    await recorder.record(
                        Sighting(
                            kind=(
                                SightingKind.START
                                if entry.kind is ActivityKind.PLAYBACK_START
                                else SightingKind.STOP
                            ),
                            source=PlaybackSource.ACTIVITY,
                            at=entry.at,
                            user_id=entry.user_id,
                            item=item,
                        ),
                        now=run.now,
                    )
                    await session.flush()
                done = entry
            await link_titles(session, run.connection_id)
            await session.commit()
        if done is not None:
            newest = max(done.at, last_at) if last_at else done.at
            run.cursor = {"last_at": newest.isoformat(), "last_id": max(done.id, last_id)}
        elif last_at is None:
            run.cursor = {"last_at": since.isoformat(), "last_id": last_id}
        return {"lines": len(fresh), "new": recorder.created, "looked_up": lookups}

    # ---------------------------------------------------------------------- states

    async def _ensure_accounts(
        self, server: PlaybackServer, session: AsyncSession, run: Run
    ) -> None:
        known = await session.scalar(
            select(MediaAccount.id).where(MediaAccount.connection_id == run.connection_id).limit(1)
        )
        if known is None:
            await _store_accounts(session, run, await server.list_users())

    async def _states(self, server: PlaybackServer, run: Run) -> dict[str, Any]:
        users = await server.list_users()
        found: dict[str, list[WatchState]] = {}
        for user in users:
            try:
                watched = await _all_states(server.list_watched, user.id)
                started = await _all_states(server.list_started, user.id)
            except MediaNotFoundError:
                continue  # deleted while the accounts were read
            states = {state.item.id: state for state in started}
            states.update({state.item.id: state for state in watched})
            found[user.id] = [
                state for state in states.values() if state.item.kind in WATCHED_KINDS
            ]
        async with run.session() as session:
            await _store_accounts(session, run, users)
            written = await _store_states(session, run, found)
            history = await _history(session, run, found) if run.baseline else 0
            filled = await fill_from_states(session, run.connection_id)
            await link_titles(session, run.connection_id)
            await session.commit()
        return {"accounts": len(users), "states": written, "history": history, "filled": filled}

    # -------------------------------------------------------------------- webhooks

    async def take(
        self, connection_id: int, event: MediaServerEvent, received_at: datetime
    ) -> bool:
        """Record a start or a stop the webhook plugin reported. ``False`` if it was not
        recorded (no account, not a film or episode, another connection)."""
        if event.kind is MediaEventKind.ITEM_ADDED or event.user_id is None:
            return False
        config = await self._config()
        if config is None or config.id != connection_id:
            return False
        item = event.item
        progress = None
        if event.position is not None and item.runtime:
            progress = min(max(event.position / item.runtime, 0.0), 1.0)
        sighting = Sighting(
            kind=(
                SightingKind.START
                if event.kind is MediaEventKind.PLAYBACK_START
                else SightingKind.STOP
            ),
            source=PlaybackSource.WEBHOOK,
            at=event.occurred_at or received_at,
            user_id=event.user_id,
            user_name=event.user_name,
            item=item,
            device=event.device,
            client=event.client,
            position=event.position,
            progress=progress,
            completed=event.played_to_completion,
        )
        async with self._lock, self._session_factory() as session:
            row = await Recorder(session, connection_id).record(sighting, now=self._clock())
            await session.commit()
        return row is not None

    # ---------------------------------------------------------------------- purge

    async def purge(self, keep_days: int) -> int:
        """Delete playbacks that ended more than ``keep_days`` ago. 0 keeps everything."""
        if keep_days <= 0:
            return 0
        limit = self._clock() - timedelta(days=keep_days)
        async with self._lock, self._session_factory() as session:
            result = await session.execute(
                delete(Playback).where(Playback.ended_at.is_not(None), Playback.started_at < limit)
            )
            await session.commit()
        return int(getattr(result, "rowcount", 0) or 0)


# ------------------------------------------------------------------------- helpers


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


class _StateListing(Protocol):
    async def __call__(
        self, user_id: str, *, start: int = 0, limit: int = 200
    ) -> Page[WatchState]: ...


async def _all_states(listing: _StateListing, user_id: str) -> list[WatchState]:
    async def page(start: int) -> Page[WatchState]:
        return await listing(user_id, start=start, limit=MAX_PAGE_SIZE)

    return await collect_pages(page)


async def _known_items(
    session: AsyncSession, connection_id: int, entries: list[ActivityEntry]
) -> dict[str, MediaItem | None]:
    """Films and episodes of these lines that are in the history already, without asking."""
    wanted = {entry.item_id for entry in entries if entry.item_id}
    if not wanted:
        return {}
    rows = await session.scalars(
        select(Playback).where(
            Playback.connection_id == connection_id, Playback.item_id.in_(wanted)
        )
    )
    return {row.item_id: _item_of(row) for row in rows if row.name}


async def _store_accounts(session: AsyncSession, run: Run, users: list[MediaUser]) -> None:
    rows = {
        row.user_id: row
        for row in await session.scalars(
            select(MediaAccount).where(MediaAccount.connection_id == run.connection_id)
        )
    }
    for user in users:
        row = rows.pop(user.id, None)
        if row is None:
            row = MediaAccount(
                connection_id=run.connection_id, user_id=user.id, first_seen_at=run.now
            )
            session.add(row)
        row.name = user.name
        row.is_admin = user.is_admin
        row.is_disabled = user.is_disabled
        row.last_activity_at = user.last_activity_at
        row.synced_at = run.now
        row.gone_at = None
    for row in rows.values():
        if row.gone_at is None:
            row.gone_at = run.now


async def _store_states(session: AsyncSession, run: Run, found: dict[str, list[WatchState]]) -> int:
    rows = {
        (row.user_id, row.item_id): row
        for row in await session.scalars(
            select(WatchStateRow).where(WatchStateRow.connection_id == run.connection_id)
        )
    }
    written = 0
    for user_id, states in found.items():
        for state in states:
            item = state.item
            row = rows.pop((user_id, item.id), None)
            if row is None:
                row = WatchStateRow(
                    connection_id=run.connection_id, user_id=user_id, item_id=item.id
                )
                session.add(row)
            row.item_kind = item.kind.value
            row.series_item_id = item.series_id
            row.season_number = item.season_number
            row.episode_number = item.episode_number
            row.played = state.played
            row.play_count = state.play_count
            row.last_played_at = state.last_played_at
            row.position_seconds = (
                int(state.position.total_seconds()) if state.position is not None else None
            )
            row.synced_at = run.now
            written += 1
    # Reset to "not played" in Jellyfin, or the account is gone.
    for row in rows.values():
        await session.delete(row)
    return written


async def _history(session: AsyncSession, run: Run, found: dict[str, list[WatchState]]) -> int:
    """One playback per account and entry from the last time it was played, where no other
    source has one near that time. Only the first run does this."""
    created = 0
    recorder = Recorder(session, run.connection_id)
    for user_id, states in found.items():
        for state in states:
            at = state.last_played_at
            if at is None:
                continue
            nearby = await session.scalar(
                select(Playback.id)
                .where(
                    Playback.connection_id == run.connection_id,
                    Playback.user_id == user_id,
                    Playback.item_id == state.item.id,
                    Playback.started_at <= at + LOOKBACK,
                    Playback.last_seen_at >= at - STALE,
                )
                .limit(1)
            )
            if nearby is not None:
                continue
            row = await recorder.record(
                Sighting(
                    kind=SightingKind.STOP,
                    source=PlaybackSource.HISTORY,
                    at=at,
                    user_id=user_id,
                    item=state.item,
                    position=state.position,
                    completed=state.played,
                ),
                now=run.now,
            )
            if row is None:
                continue
            row.end = PlaybackEnd.UNKNOWN
            row.start_known = False
            await session.flush()
            created += 1
    return created
