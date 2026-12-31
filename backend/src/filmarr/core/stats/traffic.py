"""What went through the download clients per day, and how the indexers do.

qBittorrent keeps only totals per torrent, so the job ``stats.sample`` looks every five minutes
and writes what was added since the last look to the day (UTC), by category and indexer. A
Usenet job is counted once, when SABnzbd is done with it. Only downloads in the categories of
Radarr and Sonarr count, and a torrent that was in one once counts on. Counting begins with the
first look; nothing is filled in from before. See ``docs/statistik.md``.
"""

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.stats.periods import Period, span
from filmarr.core.titles.events import RELEASE_GRABBED
from filmarr.db.models.events import Event
from filmarr.db.models.stats import TrafficDay, TrafficMark
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.download_clients.base import Download, DownloadState, download_key

IMPORTED = "title.imported"
FAILED = "download.failed"
FORGET = timedelta(days=90)
"""A download the client has not listed for this long is gone for good."""
_CHUNK = 500
_PROWLARR = re.compile(r"\s*\(Prowlarr\)$")


def indexer_name(value: object) -> str:
    """The indexer as a person names it: Radarr adds "(Prowlarr)" to those Prowlarr gave it."""
    return _PROWLARR.sub("", str(value or "").strip())[:255]


async def _indexers(session: AsyncSession, keys: Sequence[str]) -> dict[str, str]:
    """The indexer of each download, from the history."""
    found: dict[str, str] = {}
    wanted = func.json_extract(Event.data, "$.download_id")
    for start in range(0, len(keys), _CHUNK):
        rows = await session.execute(
            select(wanted, func.json_extract(Event.data, "$.indexer")).where(
                Event.event_type == RELEASE_GRABBED, wanted.in_(keys[start : start + _CHUNK])
            )
        )
        for key, name in rows:
            if indexer_name(name):
                found[key] = indexer_name(name)
    return found


@dataclass(frozen=True)
class _Added:
    day: date
    category: str
    indexer: str
    downloaded: int
    uploaded: int


def _grown(now: int, before: int) -> int:
    """What a counter gained. A counter that fell started again (the torrent was added anew)."""
    return now - before if now >= before else now


async def record_traffic(
    session: AsyncSession,
    client: ServiceKind,
    downloads: Iterable[Download],
    *,
    categories: Collection[str],
    skip: Collection[str],
    since: datetime | None,
    now: datetime,
) -> int:
    """Write what ``downloads`` (all of the client) added since the last look. ``since``: when
    counting began, ``None`` on the first look, which only takes note of where all stand.
    ``skip``: downloads that are no film and no series. Returns how many added something."""
    marks = {
        mark.download_id: mark
        for mark in await session.scalars(
            select(TrafficMark).where(TrafficMark.client == client.value)
        )
    }
    mine = {
        key: download
        for download in downloads
        if (key := download_key(download.download_id)) not in skip
        and (download.category in categories or (download.torrent is not None and key in marks))
    }
    unnamed = [key for key in mine if key not in marks or not marks[key].indexer]
    indexers = await _indexers(session, unnamed)
    added: list[_Added] = []
    for key, download in mine.items():
        day = now.astimezone(UTC).date()
        mark = marks.get(key)
        if download.torrent is not None:
            downloaded = download.torrent.downloaded_bytes or 0
            uploaded = download.torrent.uploaded_bytes or 0
            new = since is not None and (download.added_at or since) >= since
        else:
            finished = download.state in (DownloadState.COMPLETED, DownloadState.ERROR)
            if not finished or download.completed_at is None:
                continue
            day = download.completed_at.astimezone(UTC).date()
            downloaded = download.size_bytes or 0
            uploaded = 0
            new = since is not None and download.completed_at >= since
        if mark is None:
            mark = TrafficMark(client=client.value, download_id=key, indexer="")
            session.add(mark)
            down, up = (downloaded, uploaded) if new else (0, 0)
        elif download.torrent is not None:
            down = _grown(downloaded, mark.downloaded)
            up = _grown(uploaded, mark.uploaded)
        else:  # a job that failed and was tried again
            down, up = max(downloaded - mark.downloaded, 0), 0
        mark.indexer = mark.indexer or indexers.get(key, "")
        mark.downloaded = downloaded
        mark.uploaded = uploaded
        mark.seen_at = now
        if down or up:
            added.append(_Added(day, download.category[:255], mark.indexer, down, up))

    for entry in added:
        row = await session.scalar(
            select(TrafficDay).where(
                TrafficDay.day == entry.day,
                TrafficDay.client == client.value,
                TrafficDay.category == entry.category,
                TrafficDay.indexer == entry.indexer,
            )
        )
        if row is None:
            row = TrafficDay(
                day=entry.day,
                client=client.value,
                category=entry.category,
                indexer=entry.indexer,
                downloaded=0,
                uploaded=0,
            )
            session.add(row)
        row.downloaded += entry.downloaded
        row.uploaded += entry.uploaded
        await session.flush()
    await session.execute(delete(TrafficMark).where(TrafficMark.seen_at < now - FORGET))
    return len(added)


@dataclass
class Amount:
    downloaded: int = 0
    uploaded: int = 0

    def add(self, downloaded: int, uploaded: int) -> None:
        self.downloaded += downloaded
        self.uploaded += uploaded


@dataclass(frozen=True)
class Traffic:
    period: Period
    start: datetime
    end: datetime
    buckets: list[tuple[date, Amount]]
    total: Amount
    categories: list[tuple[str, Amount]]
    """Most data first."""
    indexers: list[tuple[str, Amount]]
    """Most data first; an empty name: not known."""


def _ranked(amounts: dict[str, Amount]) -> list[tuple[str, Amount]]:
    return sorted(
        amounts.items(),
        key=lambda entry: (-(entry[1].downloaded + entry[1].uploaded), entry[0].casefold()),
    )


async def traffic_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> Traffic:
    counted = span(period, zone, now)
    buckets = {start: Amount() for start in counted.starts}
    total = Amount()
    categories: dict[str, Amount] = defaultdict(Amount)
    indexers: dict[str, Amount] = defaultdict(Amount)
    rows = await session.scalars(select(TrafficDay).where(TrafficDay.day >= counted.starts[0]))
    for row in rows:
        start = counted.bucket_of(datetime.combine(row.day, time(12), tzinfo=zone))
        if start is None:
            continue
        for amount in (buckets[start], total, categories[row.category], indexers[row.indexer]):
            amount.add(row.downloaded, row.uploaded)
    return Traffic(
        period=period,
        start=counted.start,
        end=counted.end,
        buckets=list(buckets.items()),
        total=total,
        categories=_ranked(categories),
        indexers=_ranked(indexers),
    )


@dataclass(frozen=True)
class Indexer:
    name: str
    """Empty: the history does not say."""
    downloads: int
    """Sent to a client in the span, still running ones included."""
    succeeded: int
    failed: int
    median_seconds: int | None
    """From sending it to the client until it was imported."""
    uploaded: int
    """Uploaded in the span by its torrents."""


async def indexer_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> list[Indexer]:
    """How the downloads of each indexer went. A download that was neither imported nor failed
    (still running, or removed by hand) counts for neither."""
    counted = span(period, zone, now)
    start = counted.start.astimezone(UTC)
    rows = await session.execute(
        select(Event.event_type, Event.occurred_at, Event.data)
        .where(
            Event.event_type.in_((RELEASE_GRABBED, IMPORTED, FAILED)),
            Event.occurred_at >= start,
        )
        .order_by(Event.occurred_at, Event.id)
    )
    end = counted.end.astimezone(UTC)
    grabbed: dict[str, tuple[datetime, str]] = {}
    imported: dict[str, datetime] = {}
    failed: set[str] = set()
    for event_type, occurred_at, data in rows:
        key = (data or {}).get("download_id")
        if not key:
            continue
        if event_type == RELEASE_GRABBED:
            if occurred_at < end:
                grabbed.setdefault(key, (occurred_at, indexer_name(data.get("indexer"))))
        elif event_type == IMPORTED:
            imported.setdefault(key, occurred_at)
        else:
            failed.add(key)

    durations: dict[str, list[int]] = defaultdict(list)
    downloads: dict[str, int] = defaultdict(int)
    failures: dict[str, int] = defaultdict(int)
    for key, (at, name) in grabbed.items():
        downloads[name] += 1
        if key in imported:
            durations[name].append(max(0, int((imported[key] - at).total_seconds())))
        elif key in failed:
            failures[name] += 1
    sums = await session.execute(
        select(TrafficDay.indexer, func.sum(TrafficDay.uploaded))
        .where(TrafficDay.day >= counted.starts[0])
        .group_by(TrafficDay.indexer)
    )
    uploads = dict(sums.all())
    return sorted(
        (
            Indexer(
                name=name,
                downloads=count,
                succeeded=len(durations[name]),
                failed=failures[name],
                median_seconds=int(median(durations[name])) if durations[name] else None,
                uploaded=int(uploads.get(name) or 0),
            )
            for name, count in downloads.items()
        ),
        key=lambda entry: (-entry.downloads, entry.name.casefold()),
    )
