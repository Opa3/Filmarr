"""Watched time, sent data, conversion and room per person (``core/stats/people.py``), and how
the sessions count them (``core/playback/record.py``)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.stats.people import people_numbers, watched_seconds
from filmarr.core.stats.periods import Period
from filmarr.db.models.connections import Connection
from filmarr.db.models.playback import Playback, PlaybackEnd, WatchStateRow
from filmarr.db.models.titles import (
    LibraryItem,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
)
from filmarr.integrations.base import ServiceKind
from tests.playback.support import fake_world
from tests.sync.support import Clock

BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 9, 20, 15, 30, tzinfo=UTC)
GB = 1024**3


def _playing(session: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return session | changes


async def test_the_sessions_count_time_data_and_conversion(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    world = await fake_world(session_factory, tmp_path, Clock(NOW))
    base = next(s for s in world.fake.sessions if s["Id"].endswith("a001"))
    converting = _playing(
        base,
        RemoteEndPoint="9.9.9.9",
        TranscodingInfo={
            "IsVideoDirect": False,
            "IsAudioDirect": True,
            "Bitrate": 8_000_000,
            "TranscodeReasons": ["VideoCodecNotSupported"],
        },
    )
    world.fake.sessions = [converting]
    world.fake.activity = []
    world.fake.user_data = {}

    async def look(paused: bool = False) -> Playback:
        converting["PlayState"] = converting["PlayState"] | {"IsPaused": paused}
        await world.watcher.tick()
        world.clock.advance(seconds=30)
        (row,) = await world.playbacks()
        return row

    first = await look()
    assert first.watched_seconds is None, "one look says nothing about a duration"

    second = await look()
    assert second.watched_seconds == 30
    assert second.sent_bytes == 30 * 1_000_000
    assert second.remote is True
    assert second.transcode_reasons == ["VideoCodecNotSupported"]

    # Paused at this look: the time up to it ran, the time after it does not.
    paused = await look(paused=True)
    assert paused.watched_seconds == 60
    still = await look(paused=True)
    assert still.watched_seconds == 60
    again = await look()
    assert again.watched_seconds == 60

    # Filmarr did not look for a long time: at most 90 seconds are added.
    world.clock.advance(minutes=2)
    late = await look()
    assert late.watched_seconds == 150


async def test_a_direct_play_sends_the_file_and_stays_at_home(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    world = await fake_world(session_factory, tmp_path, Clock(NOW))
    base = next(s for s in world.fake.sessions if s["Id"].endswith("a001"))
    item = base["NowPlayingItem"] | {
        "MediaStreams": [
            {"Type": "Video", "BitRate": 7_200_000},
            {"Type": "Audio", "BitRate": 640_000},
            {"Type": "Audio", "BitRate": 160_000},
            {"Type": "Subtitle"},
        ]
    }
    world.fake.sessions = [_playing(base, NowPlayingItem=item, RemoteEndPoint="192.168.1.20")]
    world.fake.activity = []
    world.fake.user_data = {}

    await world.watcher.tick()
    world.clock.advance(seconds=30)
    await world.watcher.tick()

    (row,) = await world.playbacks()
    assert row.sent_bytes == 30 * 1_000_000
    assert row.remote is False
    assert row.transcode_reasons is None


def _row(**values: Any) -> Playback:
    start = values.pop("started_at", NOW - timedelta(days=1))
    defaults: dict[str, Any] = {
        "user_id": "u1",
        "item_id": "i1",
        "item_kind": "movie",
        "started_at": start,
        "last_seen_at": start,
        "sources": [],
    }
    return Playback(**(defaults | values))


def test_watched_time_is_the_counted_one_else_start_to_stop() -> None:
    start = NOW - timedelta(hours=5)
    stopped = {"started_at": start, "end": PlaybackEnd.STOPPED, "runtime_seconds": 3600}

    assert watched_seconds(_row(**stopped, ended_at=start + timedelta(minutes=20))) == 1200
    # Paused over night: never more than the film is long.
    assert watched_seconds(_row(**stopped, ended_at=start + timedelta(hours=4))) == 3600
    assert watched_seconds(_row(**stopped, ended_at=start, watched_seconds=77)) == 77
    # Known only from what Jellyfin keeps per account: no start, no duration.
    history = _row(started_at=start, ended_at=start, end=PlaybackEnd.UNKNOWN, runtime_seconds=60)
    assert watched_seconds(history) == 0
    assert watched_seconds(_row()) == 0


async def test_viewers_devices_and_the_room_of_what_was_asked_for(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    hour = timedelta(hours=1)
    async with session_factory() as session:
        jellyfin = Connection(
            kind=ServiceKind.JELLYFIN, name="J", base_url="http://j", webhook_secret="unused"
        )
        session.add(jellyfin)
        film = Title(kind=TitleKind.MOVIE, name="Heat", status=TitleStatus.AVAILABLE)
        unseen = Title(kind=TitleKind.MOVIE, name="Alien", status=TitleStatus.AVAILABLE)
        series = Title(kind=TitleKind.SERIES, name="Dark", status=TitleStatus.AVAILABLE)
        session.add_all([film, unseen, series])
        await session.flush()
        # Jellyfin has all three, so "never watched" can be said of them.
        for number, title in enumerate([film, unseen, series]):
            session.add(
                LibraryItem(
                    title_id=title.id,
                    connection_id=jellyfin.id,
                    item_id=f"item-{number}",
                    kind=title.kind,
                    name=title.name,
                    episode_count=16 if title.kind is TitleKind.SERIES else 0,
                )
            )
        stock: list[tuple[Title, int, list[dict[str, int]]]] = [
            (film, 10 * GB, []),
            (unseen, 4 * GB, []),
            (
                series,
                30 * GB,
                [
                    {"season": 1, "files": 8, "size": 10 * GB},
                    {"season": 2, "files": 8, "size": 20 * GB},
                ],
            ),
        ]
        for number, (title, size, seasons) in enumerate(stock):
            session.add(
                TitleInstance(
                    title_id=title.id,
                    connection_id=jellyfin.id,
                    service_id=number,
                    has_file=True,
                    size_bytes=size,
                    seasons=seasons,
                )
            )
        for number, (title, who, asked) in enumerate(
            [
                (film, "anna", []),
                (unseen, "anna", []),
                (series, "anna", [1]),
                (series, "ben", []),
                (film, "ben", []),
            ]
        ):
            session.add(
                TitleRequest(
                    title_id=title.id,
                    connection_id=jellyfin.id,
                    service_id=number,
                    status="completed",
                    seasons=asked,
                    requested_by_name=who,
                    requested_at=NOW - 5 * timedelta(days=1),
                    changed_at=NOW,
                )
            )
        common = {"connection_id": jellyfin.id, "end": PlaybackEnd.STOPPED}
        session.add_all(
            [
                _row(
                    **common,
                    user_name="anna",
                    title_id=film.id,
                    watched_seconds=3600,
                    method="DirectPlay",
                    sent_bytes=2 * GB,
                    remote=False,
                    device="TV",
                    client="Android TV",
                ),
                _row(
                    **common,
                    user_name="anna",
                    title_id=series.id,
                    item_id="e1",
                    item_kind="episode",
                    season_number=1,
                    watched_seconds=7200,
                    method="Transcode",
                    transcode_reasons=["VideoCodecNotSupported"],
                    sent_bytes=GB,
                    remote=True,
                    device="Laptop",
                    client="Web",
                ),
                _row(
                    **common,
                    user_id="u2",
                    user_name="ben",
                    title_id=film.id,
                    watched_seconds=None,
                    started_at=NOW - 3 * hour,
                    ended_at=NOW - 2 * hour,
                ),
            ]
        )
        # Season 2 was watched before Filmarr listened.
        session.add(
            WatchStateRow(
                connection_id=jellyfin.id,
                title_id=series.id,
                user_id="u2",
                item_id="e2",
                item_kind="episode",
                season_number=2,
                played=True,
            )
        )
        await session.commit()

        numbers = await people_numbers(session, period=Period.DAYS, zone=BERLIN, now=NOW)

    anna, ben = numbers.viewers
    assert (anna.name, anna.movie_seconds, anna.episode_seconds, anna.plays) == (
        "anna",
        3600,
        7200,
        2,
    )
    assert (anna.bytes, anna.remote_bytes) == (3 * GB, GB)
    assert (anna.methods.direct, anna.methods.audio, anna.methods.video) == (3600, 0, 7200)
    assert anna.reasons == {"VideoCodecNotSupported": 7200}
    assert (ben.name, ben.seconds, ben.bytes) == ("ben", 3600, 0)
    assert [(d.name, d.device, d.methods.video) for d in numbers.devices] == [
        ("anna", "Laptop", 7200)
    ]
    assert numbers.methods.video == 7200
    assert (numbers.bytes, numbers.remote_bytes) == (3 * GB, GB)

    anna_room, ben_room = sorted(numbers.room, key=lambda room: room.name or "")
    # Heat, Alien and season 1 of Dark; only Alien was never watched.
    assert (anna_room.titles, anna_room.size_bytes) == (3, 24 * GB)
    assert (anna_room.unwatched_titles, anna_room.unwatched_bytes) == (1, 4 * GB)
    # The whole series and Heat.
    assert (ben_room.titles, ben_room.size_bytes) == (2, 40 * GB)
    assert (ben_room.unwatched_titles, ben_room.unwatched_bytes) == (0, 0)
