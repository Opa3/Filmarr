"""What only Jellyfin has, in "Nicht mehr angeschaut" and in the suggestions to clean up."""

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.cleanup.suggestions import GB, Checked, Rule, Rules, find_suggestions
from filmarr.core.playback.unwatched import UnwatchedQuery, find_unwatched
from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import LibraryItem, Title, TitleInstance, TitleKind
from filmarr.integrations.base import ServiceKind
from tests.playback.support import DemoWatch, demo_watch
from tests.sync.support import START

LONG_THERE = START - timedelta(days=800)


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> DemoWatch:
    world = await demo_watch(session_factory, tmp_path)
    await world.watcher.tick()
    return world


async def _in_jellyfin(
    demo: DemoWatch, name: str, kind: TitleKind = TitleKind.MOVIE, **values: object
) -> None:
    async with demo.sync.session_factory() as session:
        jellyfin = (
            await session.scalars(
                select(Connection.id).where(Connection.kind == ServiceKind.JELLYFIN)
            )
        ).one()
        title = (await session.scalars(select(Title).where(Title.name == name))).first()
        if title is None:
            title = Title(kind=kind, tmdb_id=999_000, name=name, sort_name=name.lower())
            session.add(title)
            await session.flush()
        row: dict[str, object] = {"added_at": LONG_THERE, "first_seen_at": START} | values
        session.add(
            LibraryItem(
                title_id=title.id,
                connection_id=jellyfin,
                item_id=f"only-{name}",
                kind=kind,
                name=name,
                **row,
            )
        )
        await session.commit()


async def test_a_film_only_jellyfin_has_is_listed_and_suggested(demo: DemoWatch) -> None:
    await _in_jellyfin(demo, "Brüno", size_bytes=8 * GB)

    async with demo.sync.session_factory() as session:
        rows = await find_unwatched(session, UnwatchedQuery(kind=TitleKind.MOVIE, limit=100))
        page = await find_suggestions(session, Rules(), now=START, kind=TitleKind.MOVIE)

    bruno = next(row for row in rows.items if row.title.name == "Brüno")
    assert bruno.only_in_jellyfin
    assert (bruno.size_bytes, bruno.added_at, bruno.watched) == (8 * GB, LONG_THERE, False)
    assert not any(row.only_in_jellyfin for row in rows.items if row.title.name != "Brüno")
    found = next(item for item in page.items if item.entry.title.name == "Brüno")
    assert found.rule is Rule.NEVER


async def test_a_series_only_jellyfin_has_counts_its_seasons(demo: DemoWatch) -> None:
    await _in_jellyfin(
        demo,
        "Die Sendung",
        TitleKind.SERIES,
        episode_count=12,
        seasons={"1": 12},
        size_bytes=30 * GB,
        season_sizes={"1": 30 * GB},
    )

    async with demo.sync.session_factory() as session:
        whole = await find_unwatched(session, UnwatchedQuery(limit=100))
        seasons = await find_unwatched(session, UnwatchedQuery(per_season=True, limit=100))

    series = next(row for row in whole.items if row.title.name == "Die Sendung")
    assert (series.episodes, series.size_bytes, series.only_in_jellyfin) == (12, 30 * GB, True)
    season = next(row for row in seasons.items if row.title.name == "Die Sendung")
    assert (season.season_number, season.episodes, season.size_bytes) == (1, 12, 30 * GB)


async def test_a_film_has_been_there_as_long_as_jellyfin_says(demo: DemoWatch) -> None:
    """Radarr names the day it got the film, which can be long after the film came."""
    await _in_jellyfin(demo, "Arrival")

    async with demo.sync.session_factory() as session:
        rows = await find_unwatched(session, UnwatchedQuery(kind=TitleKind.MOVIE, limit=100))

    arrival = next(row for row in rows.items if row.title.name == "Arrival")
    assert arrival.added_at == LONG_THERE
    assert not arrival.only_in_jellyfin


async def test_a_film_downloaded_long_after_it_was_wished_for_is_new(demo: DemoWatch) -> None:
    recently = START - timedelta(days=1)
    async with demo.sync.session_factory() as session:
        arrival = (await session.scalars(select(Title).where(Title.name == "Arrival"))).one()
        await session.execute(
            update(TitleInstance)
            .where(TitleInstance.title_id == arrival.id)
            .values(added_at=LONG_THERE, file_added_at=recently)
        )
        await session.execute(
            update(LibraryItem).where(LibraryItem.title_id == arrival.id).values(added_at=recently)
        )
        await session.commit()
        rows = await find_unwatched(session, UnwatchedQuery(kind=TitleKind.MOVIE, limit=100))

    assert next(row for row in rows.items if row.title.name == "Arrival").added_at == recently


async def test_an_empty_page_knows_why(demo: DemoWatch) -> None:
    async with demo.sync.session_factory() as session:
        page = await find_suggestions(
            session,
            Rules(watched_months=12, large_bytes=500 * GB),
            now=START,
            kind=TitleKind.MOVIE,
        )

    assert page.items == []
    assert page.checked == Checked(titles=3, watched_lately=3, too_new=0)


async def test_what_jellyfin_does_not_show_is_unknown_not_unwatched(demo: DemoWatch) -> None:
    async with demo.sync.session_factory() as session:
        shogun = (await session.scalars(select(Title).where(Title.name == "Shōgun"))).one()
        await session.execute(
            update(TitleInstance)
            .where(TitleInstance.title_id == shogun.id)
            .values(added_at=LONG_THERE, file_added_at=LONG_THERE)
        )
        await session.commit()
        before = await find_suggestions(session, Rules(), now=START)

        await session.execute(delete(LibraryItem).where(LibraryItem.title_id == shogun.id))
        await session.commit()
        listed = await find_unwatched(session, UnwatchedQuery(limit=100))
        never = await find_unwatched(session, UnwatchedQuery(never=True, limit=100))
        after = await find_suggestions(session, Rules(), now=START)

    assert "Shōgun" in [item.entry.title.name for item in before.items]
    row = next(row for row in listed.items if row.title.name == "Shōgun")
    assert (row.watched, row.in_jellyfin, row.unknown) == (False, False, True)
    assert "Shōgun" not in [row.title.name for row in never.items]
    assert "Shōgun" not in [item.entry.title.name for item in after.items]
    assert (before.checked.unknown, after.checked.unknown) == (0, 1)
