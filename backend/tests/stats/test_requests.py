"""Requests per person and how long until they were in Jellyfin (``core/stats/requests.py``)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import record
from filmarr.core.stats.periods import Period
from filmarr.core.stats.requests import request_numbers
from filmarr.core.titles.events import TITLE_AVAILABLE
from filmarr.db.models.connections import Connection
from filmarr.db.models.people import AccountKind, Person, PersonAccount
from filmarr.db.models.titles import Title, TitleKind, TitleRequest, TitleStatus
from filmarr.integrations.base import ServiceKind

BERLIN = ZoneInfo("Europe/Berlin")
UTC_ZONE = ZoneInfo("UTC")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


class _Seerr:
    def __init__(self, session: AsyncSession, connection: Connection) -> None:
        self.session = session
        self.connection = connection
        self.number = 0

    async def request(
        self,
        name: str,
        *,
        by: str | None,
        at: datetime,
        by_id: int | None = None,
        status: str = "approved",
        media_status: str | None = "processing",
        kind: TitleKind = TitleKind.MOVIE,
        seasons: list[int] | None = None,
    ) -> Title:
        self.number += 1
        title = Title(kind=kind, name=name, sort_name=name.lower(), status=TitleStatus.APPROVED)
        self.session.add(title)
        await self.session.flush()
        self.session.add(
            TitleRequest(
                title_id=title.id,
                connection_id=self.connection.id,
                service_id=self.number,
                status=status,
                media_status=media_status,
                seasons=seasons or [],
                requested_by_id=by_id,
                requested_by_name=by,
                requested_at=at,
                changed_at=at,
            )
        )
        return title

    def arrived(self, title: Title, at: datetime, **data: Any) -> None:
        record(
            self.session,
            TITLE_AVAILABLE,
            "in Jellyfin",
            title_id=title.id,
            data=data,
            occurred_at=at,
        )


async def test_requests_per_person_with_the_time_until_they_were_there(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        connection = Connection(
            kind=ServiceKind.SEERR, name="Seerr", base_url="http://seerr", webhook_secret="unused"
        )
        session.add(connection)
        await session.flush()
        seerr = _Seerr(session, connection)

        asked = NOW - 3 * DAY
        quick = await seerr.request("Arrival", by="Anna", at=asked)
        seerr.arrived(quick, asked + 30 * timedelta(minutes=1))
        slow = await seerr.request("Dune", by="Anna", at=asked - 5 * DAY)
        seerr.arrived(slow, asked - 5 * DAY + 4 * DAY + 2 * HOUR)
        # A series: the arrival of season 2 does not answer the request for season 3.
        series = await seerr.request("Dark", by="Ben", at=asked, kind=TitleKind.SERIES, seasons=[3])
        seerr.arrived(series, asked - DAY, new_seasons=[3])
        seerr.arrived(series, asked + HOUR, new_seasons=[2])
        seerr.arrived(series, asked + 8 * HOUR, new_seasons=[3])
        # Before Filmarr ran: available by Seerr's word, no duration.
        await seerr.request(
            "Heat", by="Ben", at=asked, status="completed", media_status="available"
        )
        await seerr.request("Alien", by="Ben", at=asked, status="pending", media_status="pending")
        await seerr.request("Saw X", by="Ben", at=asked, status="declined", media_status=None)
        await seerr.request("Up", by=None, at=asked)
        # A second Seerr account of Ben's (FP-22): counts for the person.
        ben = Person(name="Ben")
        session.add(ben)
        await session.flush()
        session.add(PersonAccount(person_id=ben.id, kind=AccountKind.SEERR, key="42"))
        await seerr.request("Coco", by="benni", by_id=42, at=asked, status="pending")
        # Older than the twelve weeks.
        await seerr.request("Cars", by="Anna", at=NOW - 100 * DAY)
        await session.commit()

        numbers = await request_numbers(session, period=Period.WEEKS, zone=BERLIN, now=NOW)

    assert numbers.requests == 8
    assert numbers.available == 4
    assert numbers.pending == 2
    assert numbers.underway == 1
    assert numbers.declined == 1
    assert numbers.measured == 3
    durations = sorted([30 * 60, 8 * 3600, 4 * 86400 + 2 * 3600])
    assert numbers.median_seconds == durations[1]
    assert numbers.slowest is not None
    assert numbers.slowest.name == "Dune"
    assert numbers.slowest.seconds == durations[-1]
    assert numbers.spread == [1, 0, 1, 0, 1, 0]
    assert [(p.name, p.requests, p.available, p.declined) for p in numbers.people] == [
        ("Ben", 5, 2, 1),
        ("Anna", 2, 2, 0),
        (None, 1, 0, 0),
    ]
    assert numbers.people[0].median_seconds == 8 * 3600
    assert numbers.people[1].median_seconds == (30 * 60 + 4 * 86400 + 2 * 3600) // 2
    assert numbers.people[2].median_seconds is None
    assert numbers.since == asked - DAY


async def test_nothing_requested(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        numbers = await request_numbers(session, period=Period.DAYS, zone=UTC_ZONE, now=NOW)

    assert numbers.requests == 0
    assert numbers.median_seconds is None
    assert numbers.slowest is None
    assert numbers.spread == [0] * 6
    assert numbers.people == []
    assert numbers.since is None
    assert numbers.start == datetime(2026, 11, 11, tzinfo=UTC_ZONE)
