"""How full the disks of films and series are, day by day, and when they will be full. See
``docs/statistik.md``.

The job ``stats.sample`` writes one row per day (UTC) from what Radarr and Sonarr said last.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.stats.periods import Period, span
from filmarr.db.models.stats import DiskDay
from filmarr.db.models.titles import Title, TitleInstance, TitleStatus

TREND_DAYS = 30
"""The growth is that of the last this many days, so one old jump is forgotten in time."""
ENOUGH_DAYS = 3
STILL = 1_000_000
"""Growth below this many bytes a day is none."""


async def record_disks(
    session: AsyncSession, *, total_bytes: int, free_bytes: int, now: datetime
) -> None:
    """The row of today, with the newest reading."""
    day = now.astimezone(UTC).date()
    library = await session.scalar(
        select(func.coalesce(func.sum(TitleInstance.size_bytes), 0))
        .join(Title, Title.id == TitleInstance.title_id)
        .where(Title.status != TitleStatus.REMOVED)
    )
    row = await session.get(DiskDay, day) or DiskDay(day=day)
    row.total_bytes = total_bytes
    row.used_bytes = max(total_bytes - free_bytes, 0)
    row.library_bytes = library or 0
    session.add(row)


@dataclass(frozen=True)
class Latest:
    day: date
    total_bytes: int
    used_bytes: int
    library_bytes: int


@dataclass(frozen=True)
class Storage:
    period: Period
    start: datetime
    end: datetime
    buckets: list[tuple[date, int | None]]
    """Used bytes at the end of each day, week or month; ``None``: nothing read then."""
    latest: Latest | None
    growth_per_week: int | None
    """Bytes; below zero the disks empty. ``None``: less than three days of readings."""
    days_to_full: int | None
    """``None``: not growing, or not known."""
    since: date | None


def _slope(points: list[tuple[int, int]]) -> float:
    """Bytes per day of the straight line that fits the points best."""
    mean_day = sum(day for day, _ in points) / len(points)
    mean_used = sum(used for _, used in points) / len(points)
    spread = sum((day - mean_day) ** 2 for day, _ in points)
    return sum((day - mean_day) * (used - mean_used) for day, used in points) / spread


async def storage_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> Storage:
    counted = span(period, zone, now)
    rows = (await session.scalars(select(DiskDay).order_by(DiskDay.day))).all()
    used: dict[date, int | None] = dict.fromkeys(counted.starts)
    for row in rows:
        start = counted.bucket_of(datetime.combine(row.day, time(12), tzinfo=zone))
        if start is not None:
            used[start] = row.used_bytes
    latest = rows[-1] if rows else None
    growth = days_to_full = None
    if latest is not None:
        first = latest.day - timedelta(days=TREND_DAYS - 1)
        # Readings of another size of disks (one added or removed) say nothing about growth.
        points = [
            (row.day.toordinal(), row.used_bytes)
            for row in rows
            if row.day >= first and row.total_bytes == latest.total_bytes
        ]
        if len(points) >= ENOUGH_DAYS:
            slope = _slope(points)
            growth = round(slope * 7)
            if slope >= STILL:
                days_to_full = int((latest.total_bytes - latest.used_bytes) / slope)
    return Storage(
        period=period,
        start=counted.start,
        end=counted.end,
        buckets=list(used.items()),
        latest=Latest(latest.day, latest.total_bytes, latest.used_bytes, latest.library_bytes)
        if latest
        else None,
        growth_per_week=growth,
        days_to_full=days_to_full,
        since=rows[0].day if rows else None,
    )
