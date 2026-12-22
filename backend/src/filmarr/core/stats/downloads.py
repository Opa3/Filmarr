"""What was loaded, per day, week or month, split by Usenet and Torrent.

The queues and the download clients only show what is there now. For periods the numbers come
from Filmarr's history (``events``), which the sync writes from the histories of Radarr and
Sonarr:

- ``release.grabbed``: a release was sent to a download client; one per title and download, a
  season pack once. ``data.protocol`` says Usenet or Torrent, ``data.size_bytes`` the size of the
  release.
- ``title.imported``: a download was imported (one per title and download).
- ``download.failed``: a download failed.

The history begins when Filmarr's sync first ran: what Radarr and Sonarr loaded before is not
in it (``since`` says from when the numbers count).
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.stats.periods import Period, span
from filmarr.core.titles.events import DOWNLOAD_FAILED, RELEASE_GRABBED, TITLE_IMPORTED
from filmarr.db.models.events import Event

COUNTED = (RELEASE_GRABBED, TITLE_IMPORTED, DOWNLOAD_FAILED)


class Protocol(StrEnum):
    USENET = "usenet"
    TORRENT = "torrent"
    UNKNOWN = "unknown"
    """Radarr or Sonarr named none."""


@dataclass
class Tally:
    count: int = 0
    size_bytes: int = 0

    def add(self, size_bytes: int) -> None:
        self.count += 1
        self.size_bytes += size_bytes


@dataclass
class Bucket:
    """One day, week (Monday to Sunday) or month."""

    start: date
    grabbed: dict[Protocol, Tally] = field(
        default_factory=lambda: {protocol: Tally() for protocol in Protocol}
    )
    imported: int = 0
    failed: int = 0


@dataclass(frozen=True)
class Downloads:
    period: Period
    start: datetime
    """Beginning of the first bucket (midnight in the time zone asked for)."""
    end: datetime
    buckets: list[Bucket]
    grabbed: dict[Protocol, Tally]
    """All buckets together."""
    imported: int
    failed: int
    since: datetime | None
    """The oldest of these events in Filmarr's history at all: the numbers count from there."""


def _protocol(data: dict[str, Any]) -> Protocol:
    try:
        return Protocol(data.get("protocol") or Protocol.UNKNOWN)
    except ValueError:
        return Protocol.UNKNOWN


def _size(data: dict[str, Any]) -> int:
    size = data.get("size_bytes")
    return size if isinstance(size, int) and size > 0 else 0


async def download_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> Downloads:
    """Grabbed, imported and failed downloads of the last ``SPANS[period]`` days, weeks or
    months up to ``now``, by the calendar of ``zone``."""
    counted = span(period, zone, now)
    buckets = {bucket_start: Bucket(start=bucket_start) for bucket_start in counted.starts}
    rows = await session.execute(
        select(Event.event_type, Event.occurred_at, Event.data).where(
            Event.event_type.in_(COUNTED),
            Event.occurred_at >= counted.start.astimezone(UTC),
            Event.occurred_at < counted.end.astimezone(UTC),
        )
    )
    for event_type, occurred_at, data in rows:
        bucket_start = counted.bucket_of(occurred_at)
        if bucket_start is None:
            continue
        bucket = buckets[bucket_start]
        details = data if isinstance(data, dict) else {}
        if event_type == RELEASE_GRABBED:
            bucket.grabbed[_protocol(details)].add(_size(details))
        elif event_type == TITLE_IMPORTED:
            bucket.imported += 1
        else:
            bucket.failed += 1
    grabbed = {protocol: Tally() for protocol in Protocol}
    for bucket in buckets.values():
        for protocol, tally in bucket.grabbed.items():
            grabbed[protocol].count += tally.count
            grabbed[protocol].size_bytes += tally.size_bytes
    since = await session.scalar(
        select(func.min(Event.occurred_at)).where(Event.event_type.in_(COUNTED))
    )
    return Downloads(
        period=period,
        start=counted.start,
        end=counted.end,
        buckets=list(buckets.values()),
        grabbed=grabbed,
        imported=sum(bucket.imported for bucket in buckets.values()),
        failed=sum(bucket.failed for bucket in buckets.values()),
        since=since,
    )
