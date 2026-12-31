"""The job ``stats.sample``: one look at the download clients and at the disks, for what no
service keeps itself (``traffic.py``, ``storage.py``)."""

import logging
from collections.abc import Awaitable, Callable, Collection
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.stats.storage import record_disks
from filmarr.core.stats.traffic import record_traffic
from filmarr.core.sync.run import Run, is_due, note_failure, note_success, state_snapshot
from filmarr.core.system.readings import Readings, library_space
from filmarr.db.models.sync import SyncState
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from filmarr.integrations.download_clients.base import Download
from filmarr.logging import redact

logger = logging.getLogger(__name__)

CLIENTS = (ServiceKind.QBITTORRENT, ServiceKind.SABNZBD)
EVERY = timedelta(minutes=4)
"""Below the job's five minutes, so no look is skipped."""


class ClientSource(Protocol):
    """Where the clients come from (``filmarr.connections.Connections`` in the application)."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[Any]: ...


class DownloadSource(Protocol):
    async def downloads(self, *, categories: Collection[str] | None = None) -> list[Download]: ...


Categories = Callable[[ConnectionConfig], Awaitable[list[str] | None]]
"""The categories of Radarr and Sonarr in a client (``Syncer.categories``)."""


def source_name(kind: ServiceKind) -> str:
    return f"stats.traffic.{kind.value}"


async def sample_traffic(
    session_factory: async_sessionmaker[AsyncSession],
    adapters: ClientSource,
    categories: Categories,
    *,
    now: datetime,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for kind in CLIENTS:
        try:
            config = await adapters.config(kind)
        except UnreadableCredentialsError:
            continue  # the connections page says so
        if config is None:
            continue
        # The clients are shared: without categories nothing is known to be ours.
        ours = await categories(config)
        if not ours:
            continue
        name = source_name(kind)
        async with session_factory() as session:
            state = await session.get(SyncState, name)
            if not is_due(state, config.id, now):
                continue
            cursor, baseline = state_snapshot(state, config.id)
        run = Run(session_factory, config, now, baseline, cursor)
        since = datetime.fromisoformat(cursor["since"]) if "since" in cursor else None
        try:
            async with adapters.build(config) as adapter:
                client: DownloadSource = adapter
                downloads = await client.downloads()
        except IntegrationError as error:
            async with session_factory() as session:
                state = await session.get(SyncState, name) or SyncState(
                    source=name, failures=0, cursor={}
                )
                session.add(state)
                note_failure(state, config.id, now, redact(str(error)))
                await session.commit()
            result[name] = {"error": redact(str(error))}
            continue
        async with session_factory() as session:
            added = await record_traffic(
                session,
                kind,
                downloads,
                categories=ours,
                skip=await _audiobooks(session, kind, config.id),
                since=since,
                now=now,
            )
            state = await session.get(SyncState, name) or SyncState(
                source=name, failures=0, cursor={}
            )
            session.add(state)
            run.cursor = {"since": (since or now).isoformat()}
            note_success(state, run, EVERY, now)
            await session.commit()
        result[name] = {"added": added}
    return result


async def _audiobooks(session: AsyncSession, kind: ServiceKind, connection_id: int) -> set[str]:
    """The torrents the sync found to hold only audio or books (``core/sync/downloads.py``)."""
    state = await session.get(SyncState, f"{kind.value}.downloads")
    if state is None or state.connection_id != connection_id:
        return set()
    files = (state.cursor or {}).get("files") or {}
    return set(files.get("audio") or ())


async def sample_disks(
    session_factory: async_sessionmaker[AsyncSession], readings: Readings | None, *, now: datetime
) -> bool:
    """``False``: Radarr and Sonarr did not say how large their disks are."""
    space = library_space(readings, (ServiceKind.RADARR, ServiceKind.SONARR))
    if space is None:
        return False
    total, free = space
    async with session_factory() as session:
        await record_disks(session, total_bytes=total, free_bytes=free, now=now)
        await session.commit()
    return True
