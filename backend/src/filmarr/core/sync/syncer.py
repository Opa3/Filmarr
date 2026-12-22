"""The sync with the services in three beats (FP-11.2 to FP-11.5).

- fast: the queues of Radarr and Sonarr, the downloads in SABnzbd and qBittorrent. Every
  20 s while something loads, else every 2 min (the job decides, ``FAST_*``).
- medium: requests in Seerr, new history of Radarr and Sonarr, the newest in Jellyfin. Every
  minute.
- slow: all titles of Radarr and Sonarr, the whole library of Jellyfin, missing subtitles, all
  requests, the categories of the clients. Every 15 to 60 min, per source.

Every source keeps its own state (``sync_states``): a source that fails is asked less and less
often (30 s, 1 min, ... at most 30 min), the others go on. A kind without an active connection
is skipped quietly: its state is on the connections page already. Sources run one at a time,
so two beats never write the same rows at once.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.titles.refresh import refresh_titles
from filmarr.db.base import utcnow
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import DownloadItem, QueueItem, TitleKind
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.logging import redact

from . import downloads, library, managers, requests, subtitles
from .run import Run, is_due, note_failure, note_success, state_snapshot
from .sources import (
    AdapterSource,
    DownloadSource,
    LibrarySource,
    ManagerSource,
    RequestSource,
    SubtitleSource,
)

logger = logging.getLogger(__name__)

FAST_ACTIVE = timedelta(seconds=20)
"""Pause of the fast beat while something loads."""
FAST_IDLE = timedelta(minutes=2)
"""Pause of the fast beat while nothing loads."""
MEDIUM = timedelta(minutes=1)
SLOW = timedelta(minutes=15)
TITLES_EVERY = timedelta(minutes=30)
"""All films and series of Radarr and Sonarr."""
LIBRARY_EVERY = timedelta(minutes=30)
"""The whole library of Jellyfin."""
ALL_REQUESTS_EVERY = timedelta(minutes=60)
"""All requests of Seerr, to notice deleted ones."""
CLIENTS_EVERY = timedelta(minutes=60)
"""The categories Radarr and Sonarr use in the download clients."""

_ALWAYS = timedelta(seconds=5)
"""For sources that run on every beat of their job."""

ACTIVE_DOWNLOAD_STATES = ("queued", "downloading", "processing")
ACTIVE_QUEUE_STATES = ("downloading", "queued", "delay", "paused")

type Work = Callable[["Syncer", object, Run], Awaitable[dict[str, Any]]]
"""What a source does with the adapter of its connection."""


@dataclass
class BeatResult:
    sources: dict[str, Any] = field(default_factory=dict)
    titles_changed: int = 0
    active: bool = False
    """Something loads, so the fast beat should come back soon."""

    def summary(self) -> dict[str, Any]:
        return {
            "sources": self.sources,
            "titles_changed": self.titles_changed,
            "active": self.active,
        }


@dataclass(frozen=True)
class Source:
    name: str
    kind: ServiceKind
    every: timedelta
    """Pause after a successful run. The beat that runs the source asks it at most this often."""
    work: Work


def _manager(kind: ServiceKind) -> TitleKind:
    return TitleKind.MOVIE if kind is ServiceKind.RADARR else TitleKind.SERIES


async def _queue(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    kind = _manager(run.connection.kind)
    return await managers.sync_queue(cast(ManagerSource, adapter), kind, run)


async def _history(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    kind = _manager(run.connection.kind)
    return await managers.sync_history(cast(ManagerSource, adapter), kind, run)


async def _titles(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    kind = _manager(run.connection.kind)
    return await managers.sync_titles(cast(ManagerSource, adapter), kind, run)


async def _clients(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    return await managers.sync_client_categories(cast(ManagerSource, adapter), run)


async def _new_requests(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    return await requests.sync_requests(cast(RequestSource, adapter), run, full=False)


async def _all_requests(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    return await requests.sync_requests(cast(RequestSource, adapter), run, full=True)


async def _recent(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    return await library.sync_recent(cast(LibrarySource, adapter), run)


async def _library(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    return await library.sync_library(cast(LibrarySource, adapter), run)


async def _downloads(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    categories = await syncer.categories(run.connection)
    return await downloads.sync_downloads(cast(DownloadSource, adapter), run, categories)


async def _subtitles(syncer: "Syncer", adapter: object, run: Run) -> dict[str, Any]:
    # Bazarr works for the one Radarr and the one Sonarr Filmarr knows.
    return await subtitles.sync_subtitles(
        cast(SubtitleSource, adapter),
        run,
        radarr_connection_id=await syncer.connection_id(ServiceKind.RADARR),
        sonarr_connection_id=await syncer.connection_id(ServiceKind.SONARR),
    )


_RADARR, _SONARR = ServiceKind.RADARR, ServiceKind.SONARR

SOURCES: dict[str, Source] = {
    source.name: source
    for source in (
        Source("radarr.queue", _RADARR, _ALWAYS, _queue),
        Source("sonarr.queue", _SONARR, _ALWAYS, _queue),
        Source("sabnzbd.downloads", ServiceKind.SABNZBD, _ALWAYS, _downloads),
        Source("qbittorrent.downloads", ServiceKind.QBITTORRENT, _ALWAYS, _downloads),
        Source("seerr.requests", ServiceKind.SEERR, _ALWAYS, _new_requests),
        Source("radarr.history", _RADARR, _ALWAYS, _history),
        Source("sonarr.history", _SONARR, _ALWAYS, _history),
        Source("jellyfin.recent", ServiceKind.JELLYFIN, _ALWAYS, _recent),
        Source("radarr.titles", _RADARR, TITLES_EVERY, _titles),
        Source("radarr.clients", _RADARR, CLIENTS_EVERY, _clients),
        Source("sonarr.titles", _SONARR, TITLES_EVERY, _titles),
        Source("sonarr.clients", _SONARR, CLIENTS_EVERY, _clients),
        Source("seerr.requests.all", ServiceKind.SEERR, ALL_REQUESTS_EVERY, _all_requests),
        Source("jellyfin.library", ServiceKind.JELLYFIN, LIBRARY_EVERY, _library),
        Source("bazarr.subtitles", ServiceKind.BAZARR, SLOW, _subtitles),
    )
}
"""Every source of the sync by name, the name of its row in ``sync_states``."""

FAST_SOURCES = ("radarr.queue", "sonarr.queue", "sabnzbd.downloads", "qbittorrent.downloads")
MEDIUM_SOURCES = ("seerr.requests", "radarr.history", "sonarr.history", "jellyfin.recent")
SLOW_SOURCES = (
    "radarr.titles",
    "radarr.clients",
    "sonarr.titles",
    "sonarr.clients",
    "seerr.requests.all",
    "jellyfin.library",
    "bazarr.subtitles",
)


class Syncer:
    """Runs the beats. One per application (``jobs/handlers/sync.py``)."""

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
        self._nudged_sources: set[str] = set()
        self._nudged_items: dict[ServiceKind, set[int]] = {}

    # ---------------------------------------------------------------------- beats

    async def fast(self) -> BeatResult:
        result = BeatResult()
        touched: set[int] = set()
        for name in FAST_SOURCES:
            await self._source(result, touched, SOURCES[name])
        result.titles_changed = await self._refresh(touched)
        result.active = await self._active()
        return result

    async def medium(self) -> BeatResult:
        result = BeatResult()
        touched: set[int] = set()
        for name in MEDIUM_SOURCES:
            await self._source(result, touched, SOURCES[name])
        # Titles a webhook named while the job that was to look at them was already running.
        await self._items(result, touched)
        result.titles_changed = await self._refresh(touched)
        return result

    async def slow(self) -> BeatResult:
        result = BeatResult()
        touched: set[int] = set()
        for name in SLOW_SOURCES:
            await self._source(result, touched, SOURCES[name])
        # Everything, not only what was touched: rows also go when a connection is deleted.
        result.titles_changed = await self._refresh(None)
        return result

    # ------------------------------------------------------------------ out of turn

    def nudge(
        self, sources: Iterable[str] = (), items: Mapping[ServiceKind, Iterable[int]] | None = None
    ) -> None:
        """Have ``now`` look at these sources, and at these films (Radarr) or series (Sonarr)
        by their ID in the service. For webhooks and the button "sync now"."""
        unknown = set(sources) - set(SOURCES)
        if unknown:
            raise ValueError(f"unknown sources: {', '.join(sorted(unknown))}")
        self._nudged_sources.update(sources)
        for kind, ids in (items or {}).items():
            if kind not in (_RADARR, _SONARR):
                raise ValueError(f"{kind.value} has no titles to look at one by one")
            self._nudged_items.setdefault(kind, set()).update(ids)

    @property
    def nudged(self) -> bool:
        return bool(self._nudged_sources or self._nudged_items)

    async def now(self) -> BeatResult:
        """Look at what ``nudge`` named, whether its turn has come or not."""
        result = BeatResult()
        touched: set[int] = set()
        await self._items(result, touched)
        sources, self._nudged_sources = self._nudged_sources, set()
        for source in SOURCES.values():  # in the order of the table: titles before the queue
            if source.name in sources:
                await self._source(result, touched, source, force=True)
        result.titles_changed = await self._refresh(touched)
        result.active = await self._active()
        return result

    async def read(self, name: str) -> BeatResult:
        """Run one source now and derive the titles from it. Unlike ``nudge`` and ``now`` no
        other caller can take the turn away: the source is read when this returns."""
        result = BeatResult()
        touched: set[int] = set()
        await self._source(result, touched, SOURCES[name], force=True)
        result.titles_changed = await self._refresh(touched)
        return result

    async def _items(self, result: BeatResult, touched: set[int]) -> None:
        items, self._nudged_items = self._nudged_items, {}
        for kind, ids in items.items():
            config = await self._config(kind)
            if config is None or not ids:
                continue
            async with self._lock:
                now = self._clock()
                async with self._session_factory() as session:
                    titles_state = await session.get(SyncState, f"{kind.value}.titles")
                # Before the first full read of the service, a title is not news either.
                _cursor, baseline = state_snapshot(titles_state, config.id)
                run = Run(self._session_factory, config, now, baseline)
                name = f"{kind.value}.items"
                try:
                    async with self._adapters.build(config) as adapter:
                        outcome = await managers.sync_items(
                            cast(ManagerSource, adapter), _manager(kind), run, ids
                        )
                except Exception as error:
                    message = redact(f"{type(error).__name__}: {error}")
                    logger.info("Sync %s failed: %s", name, message)
                    result.sources[name] = {"error": message}
                    continue
            touched |= run.touched
            result.sources[name] = outcome

    # -------------------------------------------------------------------- sources

    async def _config(self, kind: ServiceKind) -> ConnectionConfig | None:
        try:
            return await self._adapters.config(kind)
        except UnreadableCredentialsError:
            return None  # the connections page says so

    async def _source(
        self, result: BeatResult, touched: set[int], source: Source, *, force: bool = False
    ) -> None:
        name = source.name
        config = await self._config(source.kind)
        if config is None:
            return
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
                    outcome = await source.work(self, adapter, run)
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
                log("Sync %s failed, next try in %ds: %s", name, pause.total_seconds(), message)
                result.sources[name] = {"error": message}
                return
            async with self._session_factory() as session:
                state = await session.get(SyncState, name) or SyncState(
                    source=name, failures=0, cursor={}
                )
                session.add(state)
                note_success(state, run, source.every, self._clock())
                await session.commit()
            touched |= run.touched
            result.sources[name] = outcome

    async def categories(self, client: ConnectionConfig) -> list[str] | None:
        """The categories of a download client that belong to films and series: the option of
        the connection, else what Radarr and Sonarr entered for it. ``None``: nobody says."""
        found = [str(name) for name in client.options.get("categories") or []]
        if not found:
            async with self._session_factory() as session:
                for manager in ("radarr.clients", "sonarr.clients"):
                    state = await session.get(SyncState, manager)
                    if state is None:
                        continue
                    by_client = (state.cursor or {}).get("categories", {})
                    found += [
                        name for name in by_client.get(client.kind.value, []) if name not in found
                    ]
        return found or None

    async def connection_id(self, kind: ServiceKind) -> int | None:
        config = await self._config(kind)
        return config.id if config is not None else None

    # ---------------------------------------------------------------------- after

    async def _refresh(self, touched: set[int] | None) -> int:
        if touched is not None and not touched:
            return 0
        bazarr = await self._config(ServiceKind.BAZARR)
        async with self._lock, self._session_factory() as session:
            changed = await refresh_titles(
                session, touched, now=self._clock(), subtitles_known=bazarr is not None
            )
            await session.commit()
        return changed

    async def _active(self) -> bool:
        """Whether something loads right now, so the fast beat should come back soon."""
        async with self._session_factory() as session:
            downloads_active = await session.scalar(
                select(func.count())
                .select_from(DownloadItem)
                .where(DownloadItem.state.in_(ACTIVE_DOWNLOAD_STATES))
            )
            queue_active = await session.scalar(
                select(func.count())
                .select_from(QueueItem)
                .where(
                    QueueItem.status.in_(ACTIVE_QUEUE_STATES),
                    or_(
                        QueueItem.tracked_state.is_(None), QueueItem.tracked_state == "downloading"
                    ),
                )
            )
        return bool(downloads_active or queue_active)
