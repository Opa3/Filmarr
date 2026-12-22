""" "Nicht mehr angeschaut" over the demo world: who watched what last, sizes, filters."""

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.playback.unwatched import (
    UnwatchedPage,
    UnwatchedQuery,
    UnwatchedSort,
    find_unwatched,
    requesters,
)
from filmarr.db.models.titles import TitleKind
from filmarr.demo.watching import ALEX, ANNA
from tests.playback.support import DemoWatch, demo_watch
from tests.sync.support import START

GB = 1024**3


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> DemoWatch:
    world = await demo_watch(session_factory, tmp_path)
    await world.watcher.tick()
    return world


async def _find(demo: DemoWatch, **query: object) -> UnwatchedPage:
    async with demo.sync.session_factory() as session:
        return await find_unwatched(session, UnwatchedQuery(**query))  # type: ignore[arg-type]


def _names(page: UnwatchedPage) -> list[str]:
    return [
        row.title.name if row.season_number is None else f"{row.title.name} {row.season_number}"
        for row in page.items
    ]


async def test_everything_with_files_the_biggest_first(demo: DemoWatch) -> None:
    page = await _find(demo, limit=100)

    assert _names(page)[:3] == ["Dark", "Slow Horses", "Blade Runner 2049"]
    assert page.total == len(page.items)
    assert page.total_size_bytes == sum(row.size_bytes or 0 for row in page.items)
    sizes = [row.size_bytes or 0 for row in page.items]
    assert sizes == sorted(sizes, reverse=True)
    by_name = {row.title.name: row for row in page.items}
    assert by_name["Shōgun"].watched is False
    assert by_name["Shōgun"].last_watched_at is None
    assert by_name["Slow Horses"].last_watched_by == "Anna"
    assert by_name["Dark"].last_watched_by == "Alex"
    assert by_name["Arrival"].requested_by == ("Anna",)


async def test_not_watched_for_two_months(demo: DemoWatch) -> None:
    page = await _find(demo, not_since=START - timedelta(days=60), limit=100)

    assert set(_names(page)) == {
        "Slow Horses",
        "Blade Runner 2049",
        "Babylon Berlin",
        "Shōgun",
        "Arrival",
    }
    assert page.total_size_bytes == sum(row.size_bytes or 0 for row in page.items)


async def test_never_watched(demo: DemoWatch) -> None:
    whole = await _find(demo, never=True)
    seasons = await _find(demo, never=True, per_season=True, kind=TitleKind.SERIES, limit=100)

    assert _names(whole) == ["Shōgun"]
    assert set(_names(seasons)) == {
        "Shōgun 1",
        "Babylon Berlin 2",
        "Slow Horses 2",
        "Slow Horses 3",
        "Slow Horses 4",
    }
    assert all(row.size_bytes and row.episodes for row in seasons.items)


async def test_by_one_person(demo: DemoWatch) -> None:
    """Not watched by Alex: what only others watched counts as not watched."""
    page = await _find(demo, by=ALEX.id, never=True, limit=100)
    anna = await _find(demo, by=ANNA.id, not_since=START - timedelta(days=30), limit=100)

    assert "Severance" in _names(page)
    assert "Dark" not in _names(page)
    assert "Severance" not in _names(anna)
    assert "Slow Horses" in _names(anna)


async def test_films_added_long_ago_and_big(demo: DemoWatch) -> None:
    films = await _find(demo, kind=TitleKind.MOVIE, limit=100)
    big = await _find(demo, kind=TitleKind.MOVIE, min_size=20 * GB)
    old = await _find(demo, added_before=START - timedelta(days=40), limit=100)
    asked = await _find(demo, requested_by="anna")

    assert set(_names(films)) == {"Blade Runner 2049", "Inception", "Arrival"}
    assert _names(big) == ["Blade Runner 2049"]
    assert {row.title.kind for row in old.items} == {TitleKind.SERIES}
    assert _names(asked) == ["Arrival"]


async def test_sorted_by_last_watched_and_by_added(demo: DemoWatch) -> None:
    watched = await _find(demo, sort=UnwatchedSort.WATCHED, descending=False, limit=100)
    added = await _find(demo, sort=UnwatchedSort.ADDED, descending=True, limit=3)
    paged = await _find(demo, sort=UnwatchedSort.WATCHED, descending=False, limit=2, offset=1)

    names = _names(watched)
    assert names[0] == "Shōgun", "never watched comes first"
    assert names.index("Slow Horses") < names.index("Blade Runner 2049") < names.index("Arrival")
    assert {row.title.kind for row in added.items} == {TitleKind.MOVIE}
    assert _names(paged) == names[1:3]
    assert paged.total == watched.total


async def test_everyone_who_asked_for_something(
    demo: DemoWatch,
) -> None:
    async with demo.sync.session_factory() as session:
        names = await requesters(session)

    assert names == sorted(names, key=str.casefold)
    assert {"Anna", "Ben", "Alex"} <= set(names)
