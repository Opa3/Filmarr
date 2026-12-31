"""What went through the download clients per day, and the indexers (``core/stats/traffic.py``,
``sampling.py``)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import record
from filmarr.core.stats.periods import Period
from filmarr.core.stats.sampling import sample_traffic, source_name
from filmarr.core.stats.traffic import (
    indexer_numbers,
    record_traffic,
    traffic_numbers,
)
from filmarr.core.titles.events import RELEASE_GRABBED, TITLE_IMPORTED
from filmarr.db.models.connections import Connection
from filmarr.db.models.stats import TrafficDay
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.base import ConnectionConfig, IntegrationUnavailableError, ServiceKind
from filmarr.integrations.download_clients.base import (
    Download,
    DownloadProtocol,
    DownloadState,
    TorrentDetails,
)

UTC_ZONE = ZoneInfo("UTC")
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
QBIT = ServiceKind.QBITTORRENT
SAB = ServiceKind.SABNZBD
GB = 1024**3


def torrent(
    name: str, down: int, up: int, *, category: str = "radarr", added: datetime = NOW
) -> Download:
    return Download(
        download_id=name.upper(),
        protocol=DownloadProtocol.TORRENT,
        name=name,
        category=category,
        state=DownloadState.SEEDING,
        client_state="uploading",
        progress=1.0,
        added_at=added,
        torrent=TorrentDetails(downloaded_bytes=down, uploaded_bytes=up),
    )


def job(name: str, size: int, done: datetime | None, state: DownloadState) -> Download:
    return Download(
        download_id=name,
        protocol=DownloadProtocol.USENET,
        name=name,
        category="tv",
        state=state,
        client_state=state.value,
        progress=1.0,
        size_bytes=size,
        completed_at=done,
    )


async def _look(
    session: AsyncSession,
    kind: ServiceKind,
    downloads: list[Download],
    *,
    since: datetime | None,
    now: datetime,
    skip: frozenset[str] = frozenset(),
) -> None:
    await record_traffic(
        session,
        kind,
        downloads,
        categories=["radarr", "tv"],
        skip=skip,
        since=since,
        now=now,
    )
    await session.commit()


async def _days(session: AsyncSession) -> list[tuple[str, str, str, int, int]]:
    rows = await session.scalars(select(TrafficDay).order_by(TrafficDay.id))
    return [(str(r.day), r.category, r.indexer, r.downloaded, r.uploaded) for r in rows]


async def test_torrents_count_what_they_gain_after_the_first_look(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    later = NOW + timedelta(days=1)
    async with session_factory() as session:
        film = Title(kind=TitleKind.MOVIE, name="Heat", status=TitleStatus.AVAILABLE)
        session.add(film)
        await session.flush()
        record(
            session,
            RELEASE_GRABBED,
            "grabbed",
            title_id=film.id,
            data={"download_id": "new", "indexer": "Tracker (Prowlarr)"},
            occurred_at=NOW,
        )
        await session.commit()

        old = torrent("old", 10 * GB, 5 * GB, added=NOW - timedelta(days=9))
        foreign = torrent("linux", GB, GB, category="iso")
        await _look(session, QBIT, [old, foreign], since=None, now=NOW)
        assert await _days(session) == [], "the first look only takes note"

        await _look(
            session,
            QBIT,
            [
                torrent("old", 10 * GB, 7 * GB, added=NOW - timedelta(days=9)),
                torrent("new", 3 * GB, GB, added=later),
                torrent("linux", 9 * GB, 9 * GB, category="iso"),
                torrent("book", 2 * GB, 2 * GB, added=later),
            ],
            since=NOW,
            now=later,
            skip=frozenset({"book"}),
        )
        assert await _days(session) == [
            ("2026-12-10", "radarr", "", 0, 2 * GB),
            ("2026-12-10", "radarr", "Tracker", 3 * GB, GB),
        ]

        # Moved to another category after the import: it counts on. Added anew: from zero.
        await _look(
            session,
            QBIT,
            [
                torrent("old", GB, GB, category="radarr-done"),
                torrent("new", 3 * GB, 4 * GB, category="radarr-done", added=later),
            ],
            since=NOW,
            now=later + timedelta(minutes=5),
        )
        assert (await _days(session))[2:] == [
            ("2026-12-10", "radarr-done", "", GB, GB),
            ("2026-12-10", "radarr-done", "Tracker", 0, 3 * GB),
        ]


async def test_a_usenet_job_counts_once_on_the_day_it_was_done(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    yesterday = NOW - timedelta(days=1)
    async with session_factory() as session:
        before = job("old", 5 * GB, yesterday, DownloadState.COMPLETED)
        await _look(session, SAB, [before], since=None, now=NOW)
        done = job("new", 2 * GB, NOW + timedelta(hours=1), DownloadState.COMPLETED)
        running = job("running", 9 * GB, None, DownloadState.DOWNLOADING)
        for minutes in (65, 70):
            await _look(
                session,
                SAB,
                [before, done, running],
                since=NOW,
                now=NOW + timedelta(minutes=minutes),
            )
        assert await _days(session) == [("2026-12-09", "tv", "", 2 * GB, 0)]

        numbers = await traffic_numbers(
            session, period=Period.DAYS, zone=UTC_ZONE, now=NOW + timedelta(hours=2)
        )
        assert (numbers.total.downloaded, numbers.total.uploaded) == (2 * GB, 0)
        assert numbers.buckets[-1][1].downloaded == 2 * GB
        assert [(name, a.downloaded) for name, a in numbers.categories] == [("tv", 2 * GB)]


class _Client:
    def __init__(self) -> None:
        self.torrents: list[Download] = []
        self.down = False

    async def downloads(self, *, categories: Any = None) -> list[Download]:
        if self.down:
            raise IntegrationUnavailableError("qBittorrent: connection refused")
        return self.torrents


class _Source:
    def __init__(self, config: ConnectionConfig, client: _Client) -> None:
        self.config_ = config
        self.client = client

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        return self.config_ if kind is QBIT else None

    @asynccontextmanager
    async def build(self, config: ConnectionConfig) -> AsyncIterator[_Client]:
        yield self.client


async def test_the_job_begins_counting_and_keeps_since_over_failures(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        row = Connection(kind=QBIT, name="Q", base_url="http://q", webhook_secret="unused")
        session.add(row)
        await session.commit()
        config = ConnectionConfig(id=row.id, kind=QBIT, name="Q", base_url="http://q")
    client = _Client()
    source = _Source(config, client)

    async def categories(_: ConnectionConfig) -> list[str] | None:
        return ["radarr"]

    async def nothing(_: ConnectionConfig) -> list[str] | None:
        return None

    async def look(minutes: int, found: Any = categories) -> dict[str, Any]:
        return await sample_traffic(
            session_factory, source, found, now=NOW + timedelta(minutes=minutes)
        )

    async def state() -> SyncState | None:
        async with session_factory() as session:
            return await session.get(SyncState, source_name(QBIT))

    # Nobody says which categories are ours: nothing is, and nothing begins.
    assert await look(0, nothing) == {}
    assert await state() is None

    client.torrents = [torrent("a", GB, 0)]
    await look(0)
    began = (await state()).cursor["since"]  # type: ignore[union-attr]
    assert began == NOW.isoformat()

    client.down = True
    assert "error" in (await look(5))[source_name(QBIT)]
    client.down = False
    client.torrents = [torrent("a", GB, GB)]
    await look(10)

    assert (await state()).cursor["since"] == began  # type: ignore[union-attr]
    async with session_factory() as session:
        assert [days[4] for days in await _days(session)] == [GB]


async def test_indexers_by_success_and_median_time(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        film = Title(kind=TitleKind.MOVIE, name="Heat", status=TitleStatus.AVAILABLE)
        session.add(film)
        await session.flush()

        def event(kind: str, download: str, minutes: int, indexer: str | None = None) -> None:
            data = {"download_id": download}
            if indexer is not None:
                data["indexer"] = indexer
            record(
                session,
                kind,
                kind,
                title_id=film.id,
                data=data,
                occurred_at=NOW - timedelta(hours=5) + timedelta(minutes=minutes),
            )

        for download, indexer in [("a", "One"), ("b", "One"), ("c", "One"), ("d", "Two")]:
            event(RELEASE_GRABBED, download, 0, indexer)
        event(TITLE_IMPORTED, "a", 10)
        event(TITLE_IMPORTED, "b", 30)
        event("download.failed", "c", 5)
        session.add(
            TrafficDay(
                day=NOW.date(),
                client="qbittorrent",
                category="radarr",
                indexer="One",
                downloaded=0,
                uploaded=7,
            )
        )
        await session.commit()

        one, two = await indexer_numbers(session, period=Period.DAYS, zone=UTC_ZONE, now=NOW)

    assert (one.name, one.downloads, one.succeeded, one.failed) == ("One", 3, 2, 1)
    assert (one.median_seconds, one.uploaded) == (20 * 60, 7)
    # Still running: it counts for neither.
    assert (two.name, two.downloads, two.succeeded, two.failed, two.median_seconds) == (
        "Two",
        1,
        0,
        0,
        None,
    )
