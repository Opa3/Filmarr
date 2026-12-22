"""The watcher against the demo world: a few weeks of playbacks, two running ones."""

from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.db.models.playback import MediaAccount, PlaybackEnd, WatchStateRow
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import Title
from filmarr.demo.watching import ALEX, ANNA
from tests.playback.support import demo_watch


async def test_the_first_run_fills_the_history(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    demo = await demo_watch(session_factory, tmp_path)

    result = await demo.watcher.tick()

    assert result.running == 2
    rows = await demo.playbacks()
    running = [row for row in rows if row.ended_at is None]
    assert {
        (row.user_name, row.series_name, row.season_number, row.episode_number) for row in running
    } == {
        ("Alex", "Dark", 3, 5),
        ("Anna", "Severance", 2, 4),
    }
    assert all(row.device and row.progress for row in running)
    by_source = {tuple(row.sources) for row in rows}
    assert ("history",) in by_source, "older than the activity log: from the last state"
    assert any("activity" in sources for sources in by_source)
    # Every playback of a film or episode the sync knows hangs at its title.
    async with session_factory() as session:
        titles = {title.id: title.name for title in await session.scalars(select(Title))}
        accounts = (await session.scalars(select(MediaAccount))).all()
        states = await session.scalar(select(func.count()).select_from(WatchStateRow))
    named = {titles.get(row.title_id or 0) for row in rows}
    assert {"Dark", "Severance", "Inception", "Arrival", "Blade Runner 2049"} <= named
    assert [row.name for row in rows if row.title_id is None] == ["Sommerfest 2019"]
    assert {account.name for account in accounts} == {"Alex", "Anna", "Ben", "Kinder"}
    assert states
    # Each playback once, though the activity log, the last state and the sessions overlap.
    keys = [(row.user_id, row.item_id, row.started_at) for row in rows]
    assert len(keys) == len(set(keys))
    dark = [row for row in rows if row.user_id == ALEX.id and row.series_name == "Dark"]
    assert len(dark) == 10 + 8 + 5


async def test_running_playbacks_end_and_nothing_comes_twice(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    demo = await demo_watch(session_factory, tmp_path)
    await demo.watcher.tick()
    first = len(await demo.playbacks())

    # Anna's episode ends 45 minutes in, Alex' 50 minutes in.
    for minutes in (15, 15, 14.75, 15.25):
        await demo.later(minutes=minutes)
        await demo.watcher.tick(force=True)

    rows = await demo.playbacks()
    assert len(rows) == first, "the activity log names the same playbacks again"
    assert all(row.ended_at is not None for row in rows)
    anna = next(
        row
        for row in rows
        if row.user_id == ANNA.id and row.episode_number == 4 and row.season_number == 2
    )
    assert anna.end is PlaybackEnd.STOPPED, "the activity log made the end exact"
    assert anna.completed is True, "seen at 99 % before it vanished"
    assert set(anna.sources) == {"sessions", "activity"}
    assert anna.start_known
    async with session_factory() as session:
        states = {state.source: state for state in await session.scalars(select(SyncState))}
    assert states["playback.sessions"].failures == 0
    assert states["playback.activity"].failures == 0


async def test_the_last_state_tells_how_far_a_logged_playback_got(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    demo = await demo_watch(session_factory, tmp_path)

    await demo.watcher.tick()

    inception = {row.user_name: row for row in await demo.playbacks() if row.name == "Inception"}
    # The activity log knows start and stop only; Jellyfin keeps where Anna stopped.
    anna, ben = inception["Anna"], inception["Ben"]
    assert anna.sources == ["activity"]
    assert anna.position_seconds == 31 * 60
    assert anna.progress is not None
    assert 0.2 < anna.progress < 0.25
    assert anna.completed is False
    assert ben.progress == 1.0
    assert ben.completed is True


async def test_every_ended_playback_knows_how_far_it_got(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    demo = await demo_watch(session_factory, tmp_path)

    await demo.watcher.tick()

    ended = [row for row in await demo.playbacks() if row.ended_at is not None]
    assert ended
    assert [row.name for row in ended if row.progress is None or row.completed is None] == []
