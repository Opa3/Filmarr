"""Downloads per day, week and month from the history (``core/stats/downloads.py``)."""

from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import record
from filmarr.core.stats.downloads import Protocol, Tally, download_numbers
from filmarr.core.stats.periods import Period
from filmarr.core.titles.events import (
    DOWNLOAD_FAILED,
    RELEASE_GRABBED,
    REQUEST_CREATED,
    TITLE_IMPORTED,
)

GB = 1024**3
BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
"""A Thursday."""


def _at(day: int, hour: int = 12, minute: int = 0, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


async def _history(session: AsyncSession, *entries: tuple[str, datetime, dict[str, Any]]) -> None:
    for event_type, occurred_at, data in entries:
        record(session, event_type, "test", data=data, occurred_at=occurred_at)
    await session.commit()


def _grabbed(protocol: str | None, size: int | None) -> dict[str, Any]:
    return {"protocol": protocol, "size_bytes": size, "download_id": "x"}


async def test_weeks_split_usenet_and_torrent_with_imports_and_failures(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        await _history(
            session,
            (RELEASE_GRABBED, _at(8), _grabbed("usenet", 14 * GB)),
            (RELEASE_GRABBED, _at(9), _grabbed("torrent", 58 * GB)),
            (RELEASE_GRABBED, _at(10, 9), _grabbed("usenet", 4 * GB)),
            (RELEASE_GRABBED, _at(10, 10), _grabbed(None, None)),
            (TITLE_IMPORTED, _at(9, 13), {}),
            (DOWNLOAD_FAILED, _at(10, 8), {}),
            # Sunday 23:30 UTC is Monday in Berlin: the week of 7 December.
            (RELEASE_GRABBED, _at(6, 23, 30), _grabbed("torrent", 7 * GB)),
            # Last week, and older than the twelve weeks.
            (RELEASE_GRABBED, _at(2), _grabbed("usenet", 2 * GB)),
            (RELEASE_GRABBED, _at(1, month=9), _grabbed("usenet", 1 * GB)),
            # Not a download.
            (REQUEST_CREATED, _at(9), {}),
        )
        numbers = await download_numbers(session, period=Period.WEEKS, zone=BERLIN, now=NOW)

    assert numbers.start == datetime(2026, 9, 21, tzinfo=BERLIN)
    assert numbers.end == datetime(2026, 12, 14, tzinfo=BERLIN)
    assert len(numbers.buckets) == 12
    assert numbers.buckets[0].start == date(2026, 9, 21)
    this_week = numbers.buckets[-1]
    assert this_week.start == date(2026, 12, 7)
    assert this_week.grabbed == {
        Protocol.USENET: Tally(count=2, size_bytes=18 * GB),
        Protocol.TORRENT: Tally(count=2, size_bytes=65 * GB),
        Protocol.UNKNOWN: Tally(count=1, size_bytes=0),
    }
    assert this_week.imported == 1
    assert this_week.failed == 1
    assert numbers.buckets[-2].grabbed[Protocol.USENET] == Tally(count=1, size_bytes=2 * GB)
    assert all(
        sum(t.count for t in bucket.grabbed.values()) == 0 for bucket in numbers.buckets[:-2]
    )
    assert numbers.grabbed[Protocol.USENET] == Tally(count=3, size_bytes=20 * GB)
    assert numbers.imported == 1
    assert numbers.failed == 1
    assert numbers.since == _at(1, month=9)


async def test_days_and_months_cover_thirty_days_and_twelve_months(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        await _history(
            session,
            (RELEASE_GRABBED, _at(10, 9), _grabbed("usenet", GB)),
            (RELEASE_GRABBED, _at(11, 9, month=11), _grabbed("torrent", GB)),
            (RELEASE_GRABBED, _at(10, 9, month=11), _grabbed("torrent", GB)),
            (RELEASE_GRABBED, datetime(2025, 12, 31, 12, tzinfo=UTC), _grabbed("usenet", GB)),
            (RELEASE_GRABBED, datetime(2026, 1, 1, 12, tzinfo=UTC), _grabbed("usenet", GB)),
        )
        days = await download_numbers(session, period=Period.DAYS, zone=BERLIN, now=NOW)
        months = await download_numbers(session, period=Period.MONTHS, zone=BERLIN, now=NOW)

    assert len(days.buckets) == 30
    assert days.buckets[0].start == date(2026, 11, 11)
    assert days.buckets[-1].start == date(2026, 12, 10)
    assert days.grabbed[Protocol.TORRENT].count == 1
    assert days.buckets[0].grabbed[Protocol.TORRENT].count == 1
    assert days.buckets[-1].grabbed[Protocol.USENET].count == 1

    assert [bucket.start for bucket in months.buckets][:2] == [date(2026, 1, 1), date(2026, 2, 1)]
    assert months.buckets[-1].start == date(2026, 12, 1)
    assert months.buckets[0].grabbed[Protocol.USENET].count == 1
    assert months.buckets[-2].grabbed[Protocol.TORRENT].count == 2
    assert months.grabbed[Protocol.USENET].count == 2


async def test_without_history_every_bucket_is_empty(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        numbers = await download_numbers(
            session, period=Period.WEEKS, zone=ZoneInfo("UTC"), now=NOW
        )

    assert len(numbers.buckets) == 12
    assert numbers.since is None
    assert all(tally == Tally() for tally in numbers.grabbed.values())
    assert numbers.imported == numbers.failed == 0
