"""The watcher against Jellyfin played by ``FakeJellyfin``: the webhook plugin, the sessions
and the activity log report the same playbacks, and each stands there once."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.playback.watcher import ACTIVITY, SESSIONS, STATES
from filmarr.db.models.playback import MediaAccount, Playback, PlaybackEnd, WatchStateRow
from filmarr.db.models.sync import SyncState
from filmarr.integrations.mediaserver import jellyfin
from filmarr.integrations.mediaserver.base import MediaServerEvent
from tests.integrations.mediaserver.fake_jellyfin import (
    EPISODE_SEVERANCE_S01E02,
    MOVIE_DAS_BOOT,
    MOVIE_DUNE_2,
    MOVIE_OPPENHEIMER,
    SERIES_SEVERANCE,
    USER_JONAS,
    USER_MARA,
    load,
)
from tests.playback.support import FakeWorld, fake_world
from tests.sync.support import Clock

NOW = datetime(2026, 12, 9, 20, 15, 30, tzinfo=UTC)
"""Half a minute after the session in ``sessions.json`` checked in."""


@pytest.fixture
async def world(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> FakeWorld:
    return await fake_world(session_factory, tmp_path, Clock(NOW))


def _event(name: str, **changes: Any) -> MediaServerEvent:
    payload: dict[str, Any] = json.loads(
        (
            Path(__file__).parents[1] / "integrations" / "mediaserver" / "fixtures" / f"{name}.json"
        ).read_text()
    )
    adapter = jellyfin.build(world_config())
    event = adapter.parse_webhook(payload | changes)
    assert event is not None
    return event


def world_config() -> Any:
    from tests.integrations.mediaserver.test_jellyfin import config

    return config()


def _only_mara_on_dune(world: FakeWorld) -> None:
    world.fake.sessions = [
        session
        for session in world.fake.sessions
        if session["Id"] == "5e55000000000000000000000000a001"
    ]


def _just_dune(world: FakeWorld) -> None:
    """Nothing but Mara watching Dune now: no log, no states from before."""
    _only_mara_on_dune(world)
    world.fake.activity = []
    world.fake.user_data = {}


async def test_the_first_run_reads_sessions_log_and_last_states(world: FakeWorld) -> None:
    _only_mara_on_dune(world)

    result = await world.watcher.tick()

    assert set(result.sources) == {SESSIONS, ACTIVITY, STATES}
    rows = await world.playbacks()
    by_item = {(row.user_id, row.item_id): row for row in rows}
    # From the activity log: start and stop.
    oppenheimer = by_item[USER_MARA, MOVIE_OPPENHEIMER]
    assert (oppenheimer.started_at, oppenheimer.ended_at) == (
        datetime(2026, 12, 8, 22, 10, tzinfo=UTC),
        datetime(2026, 12, 8, 23, 20, tzinfo=UTC),
    )
    assert oppenheimer.end is PlaybackEnd.STOPPED
    assert oppenheimer.user_name == "mara", "the log has no names: they come from the accounts"
    assert oppenheimer.name == "Oppenheimer", "looked up at Jellyfin"
    jonas = by_item[USER_JONAS, EPISODE_SEVERANCE_S01E02]
    assert (jonas.series_item_id, jonas.season_number, jonas.episode_number) == (
        SERIES_SEVERANCE,
        1,
        2,
    )
    # From the last states, where nothing else knew: Mara's Das Boot in October.
    boot = [row for row in rows if row.item_id == MOVIE_DAS_BOOT]
    assert {(row.user_id, tuple(row.sources)) for row in boot} == {
        (USER_JONAS, ("activity",)),
        (USER_MARA, ("history",)),
    }
    history = next(row for row in boot if row.user_id == USER_MARA)
    assert (history.end, history.completed) == (PlaybackEnd.UNKNOWN, True)
    # Running now: Dune, started at 19:59:10 according to the log, seen in the sessions.
    dune = by_item[USER_MARA, MOVIE_DUNE_2]
    assert dune.ended_at is None
    assert dune.started_at == datetime(2026, 12, 9, 19, 59, 10, 440000, tzinfo=UTC)
    assert dune.start_known
    assert set(dune.sources) == {"sessions", "activity"}
    assert dune.device == "Wohnzimmer TV"
    assert dune.position_seconds == 4974
    async with world.session_factory() as session:
        accounts = {row.name for row in await session.scalars(select(MediaAccount))}
        states = (await session.scalars(select(WatchStateRow))).all()
    assert accounts == {"mara", "jonas", "ehemalig", "neu"}
    assert {(state.user_id, state.item_id) for state in states} >= {
        (USER_MARA, MOVIE_OPPENHEIMER),
        (USER_MARA, MOVIE_DUNE_2),
    }


async def test_webhook_sessions_and_log_make_one_playback(world: FakeWorld) -> None:
    _just_dune(world)
    # The stop of Mara's Dune, sent as its start.
    start = _event(
        "webhook_playback_stop",
        NotificationType="PlaybackStart",
        UtcTimestamp="2026-12-09T19:59:10.0000000Z",
        PlaybackPositionTicks=0,
    )
    started_at = start.occurred_at
    assert started_at is not None

    world.clock.now = started_at + timedelta(seconds=2)
    assert await world.watcher.take(world.connection_id, start, world.clock.now)
    world.clock.now = started_at + timedelta(seconds=20)
    await world.watcher.tick()
    (row,) = await world.playbacks()
    assert row.started_at == started_at
    assert row.ended_at is None

    # The stop arrives, the sessions no longer show it, the log names both later.
    stop = _event("webhook_playback_stop", UtcTimestamp="2026-12-09T22:50:00.0000000Z")
    assert await world.watcher.take(world.connection_id, stop, world.clock.now)
    world.fake.sessions = []
    world.fake.activity = [
        _line(1, "VideoPlayback", started_at),
        _line(2, "VideoPlaybackStopped", datetime(2026, 12, 9, 22, 50, 1, tzinfo=UTC)),
    ]
    world.clock.now = datetime(2026, 12, 9, 22, 51, tzinfo=UTC)
    await world.watcher.tick(force=True)

    (row,) = await world.playbacks()
    assert row.ended_at == datetime(2026, 12, 9, 22, 50, tzinfo=UTC)
    assert (row.end, row.completed) == (PlaybackEnd.STOPPED, True)
    assert row.sources == ["webhook", "sessions", "activity"]
    assert row.client == "Jellyfin Android TV"


async def test_without_the_plugin_the_sessions_open_and_close_a_playback(
    world: FakeWorld,
) -> None:
    _just_dune(world)
    await world.watcher.tick()
    (row,) = await world.playbacks()
    assert not row.start_known
    assert row.started_at == NOW

    world.fake.sessions = []
    world.clock.now = NOW + timedelta(seconds=30)
    await world.watcher.tick()

    (row,) = await world.playbacks()
    assert row.ended_at == NOW, "the last moment it was seen"
    assert row.end is PlaybackEnd.GONE
    assert row.completed is False, "50 % of the film"


async def test_a_playback_that_vanishes_for_one_look_goes_on(world: FakeWorld) -> None:
    _just_dune(world)
    sessions = world.fake.sessions
    await world.watcher.tick()
    world.fake.sessions = []
    world.clock.now = NOW + timedelta(seconds=30)
    await world.watcher.tick()
    world.fake.sessions = sessions
    world.clock.now = NOW + timedelta(seconds=60)
    await world.watcher.tick()

    (row,) = await world.playbacks()
    assert (row.ended_at, row.end) == (None, None)
    assert row.last_seen_at == NOW + timedelta(seconds=60)


async def test_the_same_film_again_the_next_evening_is_a_new_playback(world: FakeWorld) -> None:
    _just_dune(world)
    await world.watcher.tick()
    world.fake.sessions = []
    world.clock.now = NOW + timedelta(minutes=1)
    await world.watcher.tick()

    world.fake.sessions = load("sessions")[:1]
    world.clock.now = NOW + timedelta(days=1)
    await world.watcher.tick(force=True)

    first, second = await world.playbacks()
    assert first.ended_at is not None
    assert (second.started_at, second.ended_at) == (NOW + timedelta(days=1), None)


async def test_a_playback_nobody_confirms_is_closed_after_a_while(world: FakeWorld) -> None:
    _just_dune(world)
    await world.watcher.tick()
    world.services.down = True
    world.clock.now = NOW + timedelta(minutes=16)

    result = await world.watcher.tick(force=True)

    assert result.sources["stale"] == {"closed": 1}
    (row,) = await world.playbacks()
    assert (row.ended_at, row.end) == (NOW, PlaybackEnd.GONE)
    async with world.session_factory() as session:
        state = await session.get(SyncState, SESSIONS)
    assert state is not None and state.failures == 1


async def test_a_start_reported_late_moves_the_beginning(world: FakeWorld) -> None:
    _just_dune(world)
    await world.watcher.tick()
    world.fake.activity = [_line(9, "VideoPlayback", NOW - timedelta(minutes=16))]
    world.clock.now = NOW + timedelta(seconds=30)

    await world.watcher.tick(force=True)

    (row,) = await world.playbacks()
    assert row.started_at == NOW - timedelta(minutes=16)
    assert row.start_known


async def test_only_films_and_episodes_are_recorded(world: FakeWorld) -> None:
    await world.watcher.tick()

    rows = await world.playbacks()
    assert {row.item_kind for row in rows} <= {"movie", "episode"}
    assert all(row.item_id != "a0d10000000000000000000000000001" for row in rows)


async def test_old_playbacks_are_deleted_after_the_days_set(world: FakeWorld) -> None:
    await world.watcher.tick()
    before = await world.playbacks()

    deleted = await world.watcher.purge(30)
    nothing = await world.watcher.purge(0)

    after = await world.playbacks()
    assert deleted == len([row for row in before if row.started_at < NOW - timedelta(days=30)])
    assert deleted > 0
    assert nothing == 0
    assert all(row.started_at >= NOW - timedelta(days=30) for row in after)


async def test_a_title_known_later_is_linked_then(
    world: FakeWorld, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    from filmarr.db.models.titles import LibraryItem, Title, TitleKind

    _just_dune(world)
    await world.watcher.tick()
    async with session_factory() as session:
        title = Title(kind=TitleKind.MOVIE, tmdb_id=693134, name="Dune: Part Two")
        session.add(title)
        await session.flush()
        session.add(
            LibraryItem(
                connection_id=world.connection_id,
                title_id=title.id,
                item_id=MOVIE_DUNE_2,
                kind=TitleKind.MOVIE,
                name="Dune: Part Two",
            )
        )
        await session.commit()
        title_id = title.id
    world.clock.now = NOW + timedelta(seconds=30)

    await world.watcher.tick()

    (row,) = await world.playbacks()
    assert row.title_id == title_id
    async with session_factory() as session:
        linked = await session.scalar(
            select(Playback.title_id).where(Playback.item_id == MOVIE_DUNE_2)
        )
    assert linked == title_id


def _line(number: int, kind: str, at: datetime) -> dict[str, Any]:
    return {
        "Id": number,
        "Name": "",
        "Type": kind,
        "ItemId": MOVIE_DUNE_2,
        "Date": at.isoformat().replace("+00:00", "Z"),
        "UserId": USER_MARA,
        "Severity": "Information",
    }


async def test_what_jellyfin_keeps_tells_how_far_a_logged_playback_got(world: FakeWorld) -> None:
    """The log has only the stop (its start is older than the log); the last state of the
    account says Mara watched Dune to the end, two hours before the stop."""
    world.fake.sessions = []
    world.fake.activity = [
        _line(1, "VideoPlaybackStopped", datetime(2026, 12, 9, 21, 0, tzinfo=UTC))
    ]
    world.fake.user_data = {
        USER_MARA: {
            MOVIE_DUNE_2: {
                "PlayCount": 1,
                "LastPlayedDate": "2026-12-09T19:00:00.0000000Z",
                "Played": True,
            }
        }
    }

    await world.watcher.tick()

    [row] = await world.playbacks()
    assert row.item_id == MOVIE_DUNE_2
    assert row.start_known is False
    assert row.end is PlaybackEnd.STOPPED
    assert row.progress == 1.0
    assert row.completed is True
