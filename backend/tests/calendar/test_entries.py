"""The entries of the calendar: one per release of a film, one per moment of a series, and
where each stands, read over the demo world."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.calendar.entries import (
    CalendarEntry,
    EntryState,
    ReleaseKind,
    calendar_entries,
    change_stamp,
)
from filmarr.core.calendar.read import CalendarReader
from filmarr.integrations.managers.base import Episode, Movie, Series
from tests.calendar.support import WorldManagers
from tests.sync.support import START, SyncWorld, sync_world

FROM = datetime(2026, 11, 15, tzinfo=UTC)
TO = datetime(2027, 1, 31, tzinfo=UTC)


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    world = await sync_world(session_factory, tmp_path)
    await world.all_beats()
    return world


async def _entries(demo: SyncWorld) -> list[CalendarEntry]:
    managers = WorldManagers(demo.world)
    reader = CalendarReader(clock=demo.clock)
    movies = await reader.movies(managers, FROM, TO)
    episodes = await reader.episodes(managers, FROM, TO)
    async with demo.session_factory() as session:
        return await calendar_entries(
            session,
            movies=movies.items,
            episodes=episodes.items,
            start=FROM,
            end=TO,
            now=demo.clock(),
        )


def _films(entries: list[CalendarEntry]) -> dict[tuple[str, ReleaseKind | None], CalendarEntry]:
    return {(entry.name, entry.release): entry for entry in entries if entry.release is not None}


def _shows(entries: list[CalendarEntry], name: str) -> list[CalendarEntry]:
    return [entry for entry in entries if entry.name == name]


async def test_every_release_of_a_film_is_an_entry_with_its_state(demo: SyncWorld) -> None:
    films = _films(await _entries(demo))

    assert {key: entry.state for key, entry in films.items()} == {
        ("The Zone of Interest", ReleaseKind.DIGITAL): EntryState.LOADING,
        ("Past Lives", ReleaseKind.DIGITAL): EntryState.MISSING,
        ("Oppenheimer", ReleaseKind.PHYSICAL): EntryState.LOADING,
        ("Perfect Days", ReleaseKind.DIGITAL): EntryState.LOADING,
        ("Dune: Part Two", ReleaseKind.DIGITAL): EntryState.LOADING,
        ("The Batman Part II", ReleaseKind.CINEMA): EntryState.UPCOMING,
        ("Past Lives", ReleaseKind.PHYSICAL): EntryState.UPCOMING,
    }
    dune = films["Dune: Part Two", ReleaseKind.DIGITAL]
    assert dune.day == date(2026, 12, 7)
    assert dune.at == datetime(2026, 12, 7, tzinfo=UTC)
    assert dune.title_id is not None
    assert dune.progress == pytest.approx(0.42)
    assert films["The Zone of Interest", ReleaseKind.DIGITAL].problem == "import_blocked"
    assert films["Perfect Days", ReleaseKind.DIGITAL].problem == "stalled"
    assert films["Past Lives", ReleaseKind.DIGITAL].progress is None


async def test_a_film_that_arrives_turns_from_loading_to_there(demo: SyncWorld) -> None:
    demo.clock.advance(minutes=10)
    await demo.make_all_due()
    await demo.all_beats()

    films = _films(await _entries(demo))

    oppenheimer = films["Oppenheimer", ReleaseKind.PHYSICAL]
    assert oppenheimer.state is EntryState.THERE
    assert oppenheimer.jellyfin_url is not None
    assert films["Past Lives", ReleaseKind.DIGITAL].state is EntryState.LOADING
    # Added to Radarr on approval: in cinemas, nothing to load yet.
    assert films["Poor Things", ReleaseKind.CINEMA].state is EntryState.CINEMA
    assert films["Poor Things", ReleaseKind.DIGITAL].state is EntryState.UPCOMING


async def test_episodes_show_whether_they_load_are_there_or_come(demo: SyncWorld) -> None:
    entries = await _entries(demo)

    severance = _shows(entries, "Severance")
    assert [(entry.season, [e.number for e in entry.episodes]) for entry in severance] == [
        (2, [7]),
        (2, [8]),
        (2, [9]),
        (2, [10]),
    ]
    assert {entry.state for entry in severance} == {EntryState.LOADING}
    assert severance[-1].at == START - timedelta(days=3)
    assert severance[-1].day is None

    slow_horses = _shows(entries, "Slow Horses")
    assert [entry.episodes[0].number for entry in slow_horses] == [1, 2, 3, 4, 5, 6]
    assert {entry.state for entry in slow_horses} == {EntryState.UPCOMING}
    assert slow_horses[0].at == START + timedelta(days=5)
    assert slow_horses[0].title_id is not None

    babylon = _shows(entries, "Babylon Berlin")
    assert {entry.state for entry in babylon} == {EntryState.THERE}
    # Sonarr knows it only by TVDB: matched to the title all the same.
    assert {entry.title_id for entry in babylon} != {None}
    assert _shows(entries, "Dark") == []


async def test_the_entries_come_in_the_order_of_their_day(demo: SyncWorld) -> None:
    entries = await _entries(demo)

    assert [entry.at for entry in entries] == sorted(entry.at for entry in entries)
    assert len({entry.key for entry in entries}) == len(entries)


async def test_episodes_airing_at_once_are_one_entry(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    drop = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
    show = Series(id=40, tvdb_id=999, title="Ein Netflix-Wurf", year=2026)
    episodes = [
        Episode(
            id=number,
            series_id=40,
            season_number=1,
            episode_number=number,
            title=f"Teil {number}",
            air_date_utc=drop,
            has_file=number == 1,
            series=show,
        )
        for number in (3, 1, 2)
    ]

    async with session_factory() as session:
        before = await calendar_entries(
            session,
            episodes=episodes,
            start=drop - timedelta(days=1),
            end=drop + timedelta(days=1),
            now=drop - timedelta(hours=1),
        )
        after = await calendar_entries(
            session,
            episodes=episodes,
            start=drop - timedelta(days=1),
            end=drop + timedelta(days=1),
            now=drop + timedelta(hours=1),
        )

    [entry] = before
    assert [episode.number for episode in entry.episodes] == [1, 2, 3]
    assert [episode.state for episode in entry.episodes] == [
        EntryState.THERE,
        EntryState.UPCOMING,
        EntryState.UPCOMING,
    ]
    assert entry.state is EntryState.UPCOMING
    assert entry.there == 1
    assert entry.title_id is None
    assert after[0].state is EntryState.MISSING


async def test_the_stamp_grows_with_titles_that_arrive(demo: SyncWorld) -> None:
    async with demo.session_factory() as session:
        before = await change_stamp(session)
    demo.clock.advance(minutes=8)
    await demo.make_all_due()
    await demo.all_beats()
    async with demo.session_factory() as session:
        after = await change_stamp(session)

    assert after > before


async def test_a_film_that_is_out_to_stream_is_not_still_in_cinemas(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    now = datetime(2026, 12, 14, tzinfo=UTC)
    movie = Movie(
        id=1,
        tmdb_id=1,
        title="Out Since A Month",
        in_cinemas=now - timedelta(days=70),
        digital_release=now - timedelta(days=30),
    )
    async with session_factory() as session:
        entries = await calendar_entries(
            session, movies=[movie], episodes=[], start=FROM, end=TO, now=now
        )
        old = await calendar_entries(
            session,
            movies=[movie],
            episodes=[],
            start=now - timedelta(days=90),
            end=now,
            now=now,
        )

    states = {entry.release: entry.state for entry in [*old, *entries]}
    assert states[ReleaseKind.CINEMA] is EntryState.MISSING
    assert states[ReleaseKind.DIGITAL] is EntryState.MISSING
