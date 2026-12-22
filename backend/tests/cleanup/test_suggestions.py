"""Cleanup suggestions over the demo world: the three rules, seasons, passing over."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.cleanup.suggestions import (
    GB,
    NotSuggestedError,
    Rule,
    Rules,
    SuggestionPage,
    dismiss,
    find_suggestions,
    months_before,
    restore,
)
from filmarr.db.models.titles import Title, TitleInstance, TitleKind
from tests.playback.support import DemoWatch, demo_watch
from tests.sync.support import START

CALM = Rules()
"""The defaults."""
SHORT = Rules(watched_months=1, never_months=1)
"""Short enough for the few weeks the demo world has watched."""


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> DemoWatch:
    world = await demo_watch(session_factory, tmp_path)
    await world.watcher.tick()
    return world


async def _find(demo: DemoWatch, rules: Rules = CALM, **query: object) -> SuggestionPage:
    async with demo.sync.session_factory() as session:
        return await find_suggestions(session, rules, now=START, **query)  # type: ignore[arg-type]


def _names(page: SuggestionPage) -> list[str]:
    return [
        item.entry.title.name
        if item.entry.season_number is None
        else f"{item.entry.title.name} {item.entry.season_number}"
        for item in page.items
    ]


async def _title_id(demo: DemoWatch, name: str) -> int:
    async with demo.sync.session_factory() as session:
        titles = await session.scalars(Title.__table__.select().where(Title.name == name))
        return int(next(iter(titles)))


async def test_calm_defaults_suggest_only_big_titles_nobody_watched_for_months(
    demo: DemoWatch,
) -> None:
    page = await _find(demo)

    assert _names(page) == ["Slow Horses", "Blade Runner 2049"]
    assert {item.rule for item in page.items} == {Rule.LARGE}
    assert page.total == 2
    assert page.total_size_bytes == (72 + 52) * GB
    assert page.dismissed == 0
    slow = page.items[0]
    assert slow.entry.last_watched_by == "Anna"
    assert slow.entry.episodes == 24


async def test_each_title_once_with_the_first_rule_it_meets(demo: DemoWatch) -> None:
    page = await _find(demo, SHORT, limit=100)
    rules = {name: item.rule for name, item in zip(_names(page), page.items, strict=True)}

    assert rules == {
        "Slow Horses": Rule.LONG_AGO,
        "Blade Runner 2049": Rule.LONG_AGO,
        "Babylon Berlin": Rule.LONG_AGO,
        "Shōgun": Rule.NEVER,
        "Arrival": Rule.LONG_AGO,
        "Dark 1": Rule.LONG_AGO,
    }
    sizes = [item.entry.size_bytes or 0 for item in page.items]
    assert sizes == sorted(sizes, reverse=True)


async def test_seasons_only_of_series_that_stay_and_only_watched_ones(demo: DemoWatch) -> None:
    """Alex watches Dark right now, so only its first season (five weeks ago) is suggested;
    Severance's first season ended four weeks ago. The unwatched seasons of Slow Horses and
    Babylon Berlin come with the whole series."""
    seasons = await _find(demo, SHORT, kind=TitleKind.SERIES, limit=100)
    without = await _find(demo, Rules(watched_months=1, never_months=1, seasons=False), limit=100)

    named = [_names(seasons)[at] for at, item in enumerate(seasons.items) if item.key[1]]
    assert named == ["Dark 1"]
    assert all(item.entry.watched for item in seasons.items if item.entry.season_number)
    assert all(item.entry.season_number is None for item in without.items)


async def test_new_arrivals_nobody_watched_yet_are_left_alone(demo: DemoWatch) -> None:
    """Shōgun came 60 days ago: never watched, but not suggested before six months, and not
    as big either (30 GB)."""
    page = await _find(demo, Rules(large_bytes=20 * GB, large_months=3), limit=100)

    assert "Shōgun" not in _names(page)
    assert "Blade Runner 2049" in _names(page)


async def test_filter_by_kind_and_rule(demo: DemoWatch) -> None:
    films = await _find(demo, SHORT, kind=TitleKind.MOVIE)
    never = await _find(demo, SHORT, rule=Rule.NEVER)

    assert _names(films) == ["Blade Runner 2049", "Arrival"]
    assert _names(never) == ["Shōgun"]


async def test_passed_over_stays_away_until_something_changes(demo: DemoWatch) -> None:
    blade = await _title_id(demo, "Blade Runner 2049")
    async with demo.sync.session_factory() as session:
        passed = await dismiss(
            session, Rules(), now=START, title_id=blade, season_number=None, actor="user:alex"
        )
    assert passed.dismissed_at == START

    shown = await _find(demo)
    hidden = await _find(demo, dismissed=True)
    assert _names(shown) == ["Slow Horses"]
    assert shown.dismissed == 1
    assert _names(hidden) == ["Blade Runner 2049"]
    assert hidden.items[0].dismissed_at == START

    # A bigger file (an upgrade) is a change: the suggestion is back.
    async with demo.sync.session_factory() as session:
        await session.execute(
            update(TitleInstance).where(TitleInstance.title_id == blade).values(size_bytes=60 * GB)
        )
        await session.commit()
    assert _names(await _find(demo)) == ["Slow Horses", "Blade Runner 2049"]


async def test_restore_suggests_it_again(demo: DemoWatch) -> None:
    blade = await _title_id(demo, "Blade Runner 2049")
    async with demo.sync.session_factory() as session:
        await dismiss(session, Rules(), now=START, title_id=blade, season_number=None, actor="a")
        await dismiss(session, Rules(), now=START, title_id=blade, season_number=None, actor="b")
        await restore(session, title_id=blade, season_number=None)
        await restore(session, title_id=blade, season_number=None)

    assert (await _find(demo)).dismissed == 0
    assert "Blade Runner 2049" in _names(await _find(demo))


async def test_a_season_is_passed_over_on_its_own(demo: DemoWatch) -> None:
    dark = await _title_id(demo, "Dark")
    async with demo.sync.session_factory() as session:
        await dismiss(session, SHORT, now=START, title_id=dark, season_number=1, actor="a")

    page = await _find(demo, SHORT, kind=TitleKind.SERIES, limit=100)
    assert "Dark 1" not in _names(page)
    assert "Dark" not in _names(page)
    assert page.dismissed == 1


async def test_only_suggestions_can_be_passed_over(demo: DemoWatch) -> None:
    dark = await _title_id(demo, "Dark")
    async with demo.sync.session_factory() as session:
        with pytest.raises(NotSuggestedError):
            await dismiss(session, Rules(), now=START, title_id=dark, season_number=None, actor="a")


@pytest.mark.parametrize(
    ("moment", "months", "expected"),
    [
        (datetime(2026, 12, 10, 12, tzinfo=UTC), 2, datetime(2026, 10, 10, 12, tzinfo=UTC)),
        (datetime(2026, 3, 31, tzinfo=UTC), 1, datetime(2026, 2, 28, tzinfo=UTC)),
        (datetime(2028, 3, 31, tzinfo=UTC), 1, datetime(2028, 2, 29, tzinfo=UTC)),
        (datetime(2026, 1, 15, tzinfo=UTC), 1, datetime(2025, 12, 15, tzinfo=UTC)),
        (datetime(2026, 1, 15, tzinfo=UTC), 25, datetime(2023, 12, 15, tzinfo=UTC)),
    ],
)
def test_months_are_calendar_months(moment: datetime, months: int, expected: datetime) -> None:
    assert months_before(moment, months) == expected
