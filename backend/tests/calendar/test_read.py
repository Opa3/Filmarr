"""Radarr and Sonarr are asked for their calendars once in a while, not on every look."""

from datetime import UTC, datetime, timedelta

from filmarr.core.calendar.read import KEEP, KEEP_FAILURE, KEPT_RANGES, CalendarReader
from filmarr.demo import DemoWorld
from filmarr.integrations.base import ServiceKind
from tests.calendar.support import WorldManagers
from tests.sync.support import START, Clock

FROM = START - timedelta(days=20)
TO = START + timedelta(days=40)


def _setup() -> tuple[Clock, WorldManagers, CalendarReader]:
    clock = Clock()
    return clock, WorldManagers(DemoWorld.at(START, clock)), CalendarReader(clock=clock)


async def test_the_same_period_is_asked_once_until_the_answer_is_old() -> None:
    clock, managers, reader = _setup()

    first = await reader.movies(managers, FROM, TO)
    again = await reader.movies(managers, FROM, TO)
    assert again is first
    assert managers.asked[ServiceKind.RADARR] == 1
    assert first.connected
    assert first.error is None
    assert first.asked_at == START
    assert {movie.title for movie in first.items} >= {"Dune: Part Two", "Perfect Days"}

    clock.advance(seconds=KEEP.total_seconds() + 1)
    await reader.movies(managers, FROM, TO)
    assert managers.asked[ServiceKind.RADARR] == 2


async def test_another_period_or_a_newer_stamp_asks_again() -> None:
    _clock, managers, reader = _setup()

    await reader.episodes(managers, FROM, TO, stamp=3)
    await reader.episodes(managers, FROM, TO, stamp=3)
    await reader.episodes(managers, FROM, TO, stamp=2)
    assert managers.asked[ServiceKind.SONARR] == 1

    await reader.episodes(managers, FROM, TO, stamp=4)
    await reader.episodes(managers, FROM + timedelta(days=1), TO, stamp=4)
    assert managers.asked[ServiceKind.SONARR] == 3
    assert managers.asked[ServiceKind.RADARR] == 0


async def test_a_service_that_is_down_is_named_and_asked_again_after_a_minute() -> None:
    clock, managers, reader = _setup()
    managers.down.add(ServiceKind.SONARR)

    answer = await reader.episodes(managers, FROM, TO)
    assert answer.connected
    assert answer.items == ()
    assert answer.error == "sonarr: connection refused"

    await reader.episodes(managers, FROM, TO)
    assert managers.asked[ServiceKind.SONARR] == 1
    managers.down.clear()
    clock.advance(seconds=KEEP_FAILURE.total_seconds() + 1)
    answer = await reader.episodes(managers, FROM, TO)
    assert answer.error is None
    assert answer.items
    assert managers.asked[ServiceKind.SONARR] == 2


async def test_without_a_connection_the_answer_says_so() -> None:
    _clock, managers, reader = _setup()
    managers.off.add(ServiceKind.RADARR)

    answer = await reader.movies(managers, FROM, TO)

    assert not answer.connected
    assert answer.items == ()
    assert answer.error is None


async def test_only_so_many_periods_are_kept() -> None:
    _clock, managers, reader = _setup()

    first = datetime(2026, 1, 1, tzinfo=UTC)
    for day in range(KEPT_RANGES + 1):
        start = first + timedelta(days=day)
        await reader.movies(managers, start, start + timedelta(days=30))
    await reader.movies(managers, first, first + timedelta(days=30))

    assert managers.asked[ServiceKind.RADARR] == KEPT_RANGES + 2
