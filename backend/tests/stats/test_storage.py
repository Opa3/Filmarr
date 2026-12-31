"""How full the disks were and when they are full (``core/stats/storage.py``)."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.stats.periods import Period
from filmarr.core.stats.sampling import sample_disks
from filmarr.core.stats.storage import storage_numbers
from filmarr.core.system.readings import Readings, ServiceReading
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import RootFolder

ZONE = ZoneInfo("UTC")
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
GB = 1024**3


def _readings(free: int, total: int = 1000 * GB) -> Readings:
    folder = RootFolder(id=1, path="/media", accessible=True, free_bytes=free, total_bytes=total)
    return Readings(
        at=NOW,
        services=(ServiceReading(ServiceKind.RADARR, None, root_folders=(folder,)),),
        absent=frozenset({ServiceKind.SONARR}),
    )


async def test_growth_and_when_the_disks_are_full(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def numbers(now: datetime = NOW) -> tuple[int | None, int | None]:
        async with session_factory() as session:
            found = await storage_numbers(session, period=Period.DAYS, zone=ZONE, now=now)
        return found.growth_per_week, found.days_to_full

    assert await numbers() == (None, None)
    assert not await sample_disks(session_factory, None, now=NOW)

    # A bigger disk before: those days say nothing about the growth of this one.
    await sample_disks(
        session_factory, _readings(10 * GB, total=500 * GB), now=NOW - 5 * timedelta(days=1)
    )
    for ago, free in [(2, 300), (1, 250)]:
        await sample_disks(session_factory, _readings(free * GB), now=NOW - ago * timedelta(days=1))
    assert await numbers() == (None, None), "two days are too few"

    # The newest reading of a day counts.
    await sample_disks(session_factory, _readings(1 * GB), now=NOW - timedelta(hours=2))
    assert await sample_disks(session_factory, _readings(200 * GB), now=NOW)
    assert await numbers() == (350 * GB, 4)

    async with session_factory() as session:
        found = await storage_numbers(session, period=Period.DAYS, zone=ZONE, now=NOW)
    assert found.latest is not None
    assert (found.latest.used_bytes, found.latest.total_bytes) == (800 * GB, 1000 * GB)
    assert found.since == date(2026, 12, 15)
    assert found.buckets[-1] == (date(2026, 12, 20), 800 * GB)
    assert found.buckets[-4][1] is None


async def test_disks_that_empty_are_never_full(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    for ago, free in [(2, 100), (1, 200), (0, 300)]:
        await sample_disks(session_factory, _readings(free * GB), now=NOW - ago * timedelta(days=1))

    async with session_factory() as session:
        found = await storage_numbers(session, period=Period.WEEKS, zone=ZONE, now=NOW)

    assert (found.growth_per_week, found.days_to_full) == (-700 * GB, None)
