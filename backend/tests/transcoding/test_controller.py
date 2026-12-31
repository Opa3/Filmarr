"""The converting step by step, against fakes of the services."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import ConnectionDraft, create_connection
from filmarr.core.crypto import SecretCipher
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.transcoding import TranscodingSettings
from filmarr.core.transcoding import queries
from filmarr.core.transcoding.controller import Converter
from filmarr.db.models.events import Event
from filmarr.db.models.titles import LibraryItem, Title, TitleInstance, TitleKind
from filmarr.db.models.transcoding import TranscodeItem, TranscodeState
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.managers.base import (
    Episode,
    EpisodeFile,
    HistoryEvent,
    HistoryRecord,
    Series,
)
from filmarr.integrations.transcoder.base import FileProgress, FileState
from tests.transcoding.fakes import (
    GIB,
    HASH,
    FakeServices,
    converted,
    large_film,
    media_file,
    movie,
    summary,
    torrent,
)

PATH = "/data/movies/Dune/Dune.mkv"
NOON = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


@dataclass
class World:
    converter: Converter
    services: FakeServices
    settings: SettingsStore
    sessions: async_sessionmaker[AsyncSession]
    title_id: int
    now: datetime = NOON
    categories: list[str] | None = field(default_factory=lambda: ["radarr", "tv-sonarr"])

    async def change(self, **values: Any) -> None:
        await self.settings.update(TranscodingSettings, values)

    async def tick(self, minutes: float = 0) -> str | None:
        self.now += timedelta(minutes=minutes)
        return (await self.converter.tick()).waiting

    async def item(self, file_id: int = 10) -> TranscodeItem:
        async with self.sessions() as session:
            found = await session.scalar(
                select(TranscodeItem).where(TranscodeItem.file_id == file_id)
            )
            assert found is not None
            return found

    async def events(self) -> list[str]:
        async with self.sessions() as session:
            return [event.event_type for event in await session.scalars(select(Event))]

    async def request(self) -> None:
        await self.converter.discover_title(self.title_id)
        async with self.sessions() as session:
            items, _ = await queries.of_title(session, self.title_id)
            ids = [item.row.id for item in items]
            await queries.ask(session, ids, self.now, actor="user:alex")
            await session.commit()


@pytest.fixture
async def world(
    tmp_path: Path, session_factory: async_sessionmaker[AsyncSession]
) -> AsyncIterator[World]:
    cipher = SecretCipher.load_or_create(tmp_path / "secret.key")
    settings = SettingsStore(session_factory, cipher)
    await settings.load()
    await settings.update(TranscodingSettings, {"enabled": True})
    services = FakeServices()
    services.radarr_.films[1] = movie()
    services.radarr_.films[2] = movie(2, uhd=False, title="Small")
    async with session_factory() as session:
        for kind in (
            ServiceKind.RADARR,
            ServiceKind.SONARR,
            ServiceKind.TDARR,
            ServiceKind.QBITTORRENT,
            ServiceKind.JELLYFIN,
        ):
            row = await create_connection(
                session,
                cipher,
                ConnectionDraft(
                    kind=kind, base_url=f"http://{kind.value}", api_key=SecretStr("k" * 20)
                ),
            )
            await session.flush()
            services.ids[kind] = row.id
        title = Title(kind=TitleKind.MOVIE, tmdb_id=438631, name="Dune")
        session.add(title)
        await session.flush()
        session.add(
            TitleInstance(
                title_id=title.id, connection_id=services.ids[ServiceKind.RADARR], service_id=1
            )
        )
        session.add(
            LibraryItem(
                title_id=title.id,
                connection_id=services.ids[ServiceKind.JELLYFIN],
                item_id="jf-dune",
                kind=TitleKind.MOVIE,
                name="Dune",
            )
        )
        await session.commit()
        title_id = title.id

    holder: dict[str, World] = {}

    async def categories(_client: ConnectionConfig) -> list[str] | None:
        return holder["world"].categories

    converter = Converter(
        session_factory,
        services,
        settings,
        categories=categories,
        clock=lambda: holder["world"].now,
        zone=lambda: UTC,
    )
    holder["world"] = World(converter, services, settings, session_factory, title_id)
    yield holder["world"]


async def test_only_files_above_the_target_are_found_and_nothing_starts_by_itself(
    world: World,
) -> None:
    assert await world.tick() == "manual"

    async with world.sessions() as session:
        rows = list(await session.scalars(select(TranscodeItem)))
    assert [(row.name, row.state, row.width) for row in rows] == [
        ("Dune", TranscodeState.WAITING, 3840)
    ]
    assert world.services.tdarr_.queued == []


async def test_a_requested_film_is_converted_checked_replaced_and_taken_in(
    world: World,
) -> None:
    tdarr, radarr = world.services.tdarr_, world.services.radarr_
    await world.request()

    await world.tick()

    assert (await world.item()).state is TranscodeState.RUNNING
    assert tdarr.queued == [("library:/data/movies", PATH)]
    folders, options, cache = tdarr.prepared[0]
    assert (folders, options.target, options.video, cache) == (
        ["/data/movies", "/data/tv"],
        "1080",
        "h264",
        "/temp",
    )

    tdarr.files[PATH] = FileProgress(state=FileState.RUNNING, percent=42.0, eta="0:12:00")
    await world.tick()
    assert (await world.item()).progress == 42.0

    tdarr.files[PATH] = converted()
    await world.tick()

    item = await world.item()
    assert item.state is TranscodeState.REPLACING
    assert tdarr.accepted == [PATH]
    assert radarr.done("cap") == [(5, 1080)]
    assert radarr.done("profile") == [([1], 99)]
    assert item.before["monitored"] is True
    assert item.before["quality"]["name"] == "Remux-2160p"

    await world.tick()
    assert radarr.done("rescan") == [1]

    radarr.replace_file(1)
    await world.tick()

    item = await world.item()
    assert item.state is TranscodeState.DONE
    assert (item.size_bytes, item.size_after) == (60 * GIB, 8 * GIB)
    assert radarr.done("quality") == [(11, "Remux-2160p")]
    assert radarr.done("monitored") == [([1], True)]
    assert world.services.jellyfin_.refreshed == ["jf-dune"]
    assert "transcoding.done" in await world.events()

    # What Radarr says now does not bring the file back.
    await world.tick(90)
    assert (await world.item()).state is TranscodeState.DONE


@pytest.mark.parametrize(
    ("output", "state", "reason"),
    [
        ({"duration": 5000.0}, TranscodeState.FAILED, "duration"),
        ({"audio_tracks": 1}, TranscodeState.FAILED, "audio_lost"),
        ({"size": 70 * GIB}, TranscodeState.SKIPPED, "bigger"),
    ],
)
async def test_a_result_that_fails_the_check_never_replaces_the_original(
    world: World, output: dict[str, Any], state: TranscodeState, reason: str
) -> None:
    await world.request()
    await world.tick()
    world.services.tdarr_.files[PATH] = converted(**output)

    await world.tick()

    item = await world.item()
    assert (item.state, item.reason) == (state, reason)
    assert world.services.tdarr_.accepted == []
    assert world.services.tdarr_.discarded == [PATH]
    assert world.services.radarr_.done("cap") == []


async def test_watching_keeps_tdarr_waiting_and_stops_a_running_conversion(
    world: World,
) -> None:
    await world.request()
    world.services.jellyfin_.playing = [object()]

    assert await world.tick() == "streaming"
    assert world.services.tdarr_.queued == []

    world.services.jellyfin_.playing = []
    await world.tick()
    assert (await world.item()).state is TranscodeState.RUNNING

    world.services.jellyfin_.playing = [object()]
    assert await world.tick() == "streaming"

    item = await world.item()
    assert (item.state, item.reason, item.progress) == (TranscodeState.WAITING, "streaming", None)
    assert world.services.tdarr_.discarded == [PATH]


async def test_a_running_conversion_may_be_finished_while_someone_watches(
    world: World,
) -> None:
    await world.change(stop_while_watching=False)
    await world.request()
    await world.tick()
    world.services.jellyfin_.playing = [object()]

    await world.tick()

    assert (await world.item()).state is TranscodeState.RUNNING
    assert world.services.tdarr_.discarded == []


async def test_a_finished_file_is_kept_until_nobody_watches(world: World) -> None:
    tdarr = world.services.tdarr_
    await world.request()
    await world.tick()
    tdarr.files[PATH] = converted()
    world.services.jellyfin_.playing = [object()]

    await world.tick()

    item = await world.item()
    assert (item.state, item.reason) == (TranscodeState.RUNNING, "held")
    assert (tdarr.accepted, tdarr.discarded) == ([], [])

    world.services.jellyfin_.playing = []
    await world.tick()

    assert (await world.item()).state is TranscodeState.REPLACING
    assert tdarr.accepted == [PATH]


async def test_how_long_a_conversion_took_is_kept_without_the_wait_for_a_viewer(
    world: World,
) -> None:
    tdarr = world.services.tdarr_
    await world.request()
    await world.tick()
    tdarr.files[PATH] = converted()
    world.services.jellyfin_.playing = [object()]
    await world.tick(40)

    world.services.jellyfin_.playing = []
    await world.tick(120)

    item = await world.item()
    assert item.state is TranscodeState.REPLACING
    assert item.converted_at == NOON + timedelta(minutes=40)
    assert item.duration_seconds == 9000.0


async def test_a_film_upgraded_while_it_converts_keeps_the_new_file(world: World) -> None:
    tdarr, radarr = world.services.tdarr_, world.services.radarr_
    await world.request()
    await world.tick()
    film = radarr.films[1]
    assert film.file is not None
    upgrade = film.file.model_copy(update={"id": 77, "path": PATH.replace(".mkv", " Remux.mkv")})
    radarr.films[1] = film.model_copy(update={"file": upgrade})
    tdarr.files[PATH] = converted()

    await world.tick()

    assert (tdarr.accepted, tdarr.discarded) == ([], [PATH])
    assert radarr.done("cap") == []  # nothing is changed in Radarr
    async with world.sessions() as session:
        assert list(await session.scalars(select(TranscodeItem))) == []

    await world.tick()  # reads the files again

    assert (await world.item(77)).state is TranscodeState.WAITING


async def test_the_files_that_are_there_already_wait_for_the_night(world: World) -> None:
    await world.change(automatic_existing=True)

    assert await world.tick() == "window"
    assert world.services.tdarr_.queued == []

    await world.tick(15 * 60)  # 03:00
    assert (await world.item()).state is TranscodeState.RUNNING


async def test_new_downloads_start_at_any_hour(world: World) -> None:
    await world.change(automatic_new=True)
    await world.tick()
    assert world.services.tdarr_.queued == []  # the films there already are not new

    new = movie()
    assert new.file is not None
    added = new.file.model_copy(update={"id": 30, "added_at": world.now + timedelta(minutes=1)})
    world.services.radarr_.films[1] = new.model_copy(update={"file": added})
    await world.tick(20)

    assert (await world.item(30)).state is TranscodeState.RUNNING


async def test_a_torrent_seeds_first_and_is_deleted_after_the_conversion(world: World) -> None:
    services = world.services
    services.radarr_.imports = [
        HistoryRecord(
            id=1,
            event=HistoryEvent.IMPORTED,
            date=NOON,
            movie_id=1,
            file_id=10,
            download_id=HASH,
            dropped_path="/downloads/Dune.2160p/Dune.mkv",
        )
    ]
    services.qbit.torrents = [torrent(hours=10)]
    await world.change(automatic_existing=True, window=False, torrent_seed_hours=48)

    assert await world.tick() == "seeding"
    item = await world.item()
    assert item.state is TranscodeState.SEEDING
    assert item.seed_until == NOON + timedelta(hours=38)

    services.qbit.torrents = [torrent(hours=49)]
    await world.tick(39 * 60)
    assert (await world.item()).state is TranscodeState.RUNNING

    services.tdarr_.files[PATH] = converted()
    await world.tick()
    await world.tick()
    services.radarr_.replace_file(1, monitored=True)
    await world.tick(10)

    assert (await world.item()).state is TranscodeState.DONE
    assert services.qbit.removed == [(HASH, ["radarr"], True)]
    assert "transcoding.torrent_removed" in await world.events()


@pytest.mark.parametrize(
    ("other", "outcome"),
    [
        (torrent("Cross", "B" * 40, content="/downloads/Dune.2160p"), "shared"),
        (torrent("Other", "B" * 40), "removed"),
    ],
)
async def test_a_torrent_whose_files_another_one_uses_stays(
    world: World, other: Any, outcome: str
) -> None:
    services = world.services
    services.qbit.torrents = [torrent(), other]
    async with world.sessions() as session:
        session.add(
            TranscodeItem(
                connection_id=services.ids[ServiceKind.RADARR],
                kind=TitleKind.MOVIE,
                service_id=1,
                file_id=10,
                name="Dune",
                path=PATH,
                new_path=PATH,
                size_bytes=60 * GIB,
                size_after=8 * GIB,
                state=TranscodeState.DONE,
                download_id=HASH,
                before={},
            )
        )
        await session.commit()

    await world.tick()

    assert bool(services.qbit.removed) is (outcome == "removed")
    assert (await world.item()).before["torrent"] == outcome


async def test_an_episode_of_a_pack_waits_for_the_others(world: World) -> None:
    services = world.services
    async with world.sessions() as session:
        series = Title(kind=TitleKind.SERIES, tvdb_id=1, name="Show")
        session.add(series)
        await session.flush()
        session.add(
            TitleInstance(
                title_id=series.id, connection_id=services.ids[ServiceKind.SONARR], service_id=7
            )
        )
        await session.commit()
    services.sonarr_.shows[7] = Series(id=7, title="Show", episode_file_count=2)
    services.sonarr_.files[7] = [
        _episode_file(70, "/data/tv/Show/S01E01.mkv"),
        _episode_file(71, "/data/tv/Show/S01E02.mkv"),
    ]
    services.sonarr_.numbers[7] = [_episode(1, 1, 70), _episode(2, 2, 71)]
    services.sonarr_.imports = [
        HistoryRecord(
            id=n, event=HistoryEvent.IMPORTED, date=NOON, series_id=7, file_id=f, download_id=HASH
        )
        for n, f in ((1, 70), (2, 71))
    ]
    services.qbit.torrents = [torrent("Show.S01", category="tv-sonarr")]
    await world.change(automatic_existing=True, window=False, movies=False)

    await world.tick()

    first = await world.item(70)
    assert (first.state, first.label) == (TranscodeState.RUNNING, "S01E01")
    path = "/data/tv/Show/S01E01.mkv"
    services.tdarr_.files[path] = converted(path=path)
    await world.tick()
    await world.tick()
    await world.tick(15)

    assert (await world.item(70)).state is TranscodeState.DONE
    assert services.qbit.removed == []  # the second episode still needs it


def _episode_file(file_id: int, path: str) -> EpisodeFile:
    return EpisodeFile(**dict(media_file(file_id, path)), series_id=7, season_number=1)


def _episode(episode_id: int, number: int, file_id: int) -> Episode:
    # The fake finds the file of an episode through ``tvdb_id``.
    return Episode(
        id=episode_id,
        series_id=7,
        season_number=1,
        episode_number=number,
        monitored=True,
        tvdb_id=file_id,
    )


async def test_an_excluded_film_is_never_converted(world: World) -> None:
    await world.change(automatic_existing=True, window=False)
    async with world.sessions() as session:
        await queries.exclude(session, world.title_id, NOON)
        await session.commit()

    assert await world.tick() == "nothing"
    assert world.services.tdarr_.queued == []


async def test_excluding_stops_a_running_conversion(world: World) -> None:
    await world.request()
    await world.tick()
    async with world.sessions() as session:
        await queries.exclude(session, world.title_id, NOON)
        await session.commit()

    await world.tick()

    assert world.services.tdarr_.discarded == [PATH]
    assert (await world.item()).state is TranscodeState.WAITING


async def test_a_path_tdarr_cannot_see_fails_with_the_path(world: World) -> None:
    await world.change(path_map="/data=/media")
    await world.request()
    await world.tick()
    assert world.services.tdarr_.queued == [
        ("library:/media/movies", "/media/movies/Dune/Dune.mkv")
    ]
    world.services.tdarr_.files.clear()

    await world.tick(5)

    item = await world.item()
    assert (item.state, item.reason) == (TranscodeState.FAILED, "not_found")
    assert item.detail == "/media/movies/Dune/Dune.mkv"
    assert "transcoding.failed" in await world.events()


@pytest.mark.parametrize(
    ("field_", "reason"), [("auto_accept", "auto_accept"), ("paused", "tdarr_paused")]
)
async def test_nothing_is_queued_while_tdarr_cannot_be_trusted(
    world: World, field_: str, reason: str
) -> None:
    setattr(world.services.tdarr_, field_, True)
    await world.request()

    assert await world.tick() == reason
    assert world.services.tdarr_.queued == []


async def test_switching_off_stops_the_running_conversion(world: World) -> None:
    await world.request()
    await world.tick()

    await world.change(enabled=False)
    await world.tick()

    assert world.services.tdarr_.discarded == [PATH]
    assert (await world.item()).state is TranscodeState.WAITING


async def _rows(world: World) -> list[TranscodeItem]:
    async with world.sessions() as session:
        return list(await session.scalars(select(TranscodeItem).order_by(TranscodeItem.file_id)))


async def test_a_large_file_at_the_target_counts_only_when_switched_on(world: World) -> None:
    world.services.radarr_.films[2] = large_film(2, title="Small")  # 12 GB an hour
    await world.tick()
    assert [row.name for row in await _rows(world)] == ["Dune"]

    await world.change(large_files=True)
    await world.tick()
    assert [row.name for row in await _rows(world)] == ["Dune", "Small"]

    await world.change(large_gb_per_hour=13)
    await world.tick()
    assert [row.name for row in await _rows(world)] == ["Dune"]


async def test_large_episodes_count_too(world: World) -> None:
    services = world.services
    services.sonarr_.shows[7] = Series(id=7, title="Show", episode_file_count=2)
    large = media_file(70, "/data/tv/Show/S01E01.mkv", size=6 * GIB, uhd=False, seconds=2700)
    usual = media_file(71, "/data/tv/Show/S01E02.mkv", size=2 * GIB, uhd=False, seconds=2700)
    services.sonarr_.files[7] = [
        EpisodeFile(**dict(file), series_id=7, season_number=1) for file in (large, usual)
    ]
    services.sonarr_.numbers[7] = [_episode(1, 1, 70), _episode(2, 2, 71)]
    await world.change(large_files=True)

    await world.tick()

    assert [(row.file_id, row.label) for row in await _rows(world)] == [
        (10, ""),
        (70, "S01E01"),
    ]


@pytest.mark.parametrize(("switched_on", "told"), [(False, "0"), (True, "8")])
async def test_tdarr_is_told_the_limit(world: World, switched_on: bool, told: str) -> None:
    await world.change(large_files=switched_on, large_gb_per_hour=8)
    await world.request()

    await world.tick()

    _, options, _ = world.services.tdarr_.prepared[0]
    assert options.large_gb_per_hour == told


async def test_a_converted_large_file_is_not_taken_up_again(world: World) -> None:
    tdarr, radarr = world.services.tdarr_, world.services.radarr_
    radarr.films = {1: large_film()}
    await world.change(large_files=True)
    await world.request()
    await world.tick()
    # High quality with the audio kept: the new file still takes more than 5 GB an hour.
    values: dict[str, Any] = {"duration": 7200.0, "color_transfer": "bt709"}
    tdarr.files[PATH] = FileProgress(
        state=FileState.READY,
        original=summary(1920, 1080, 24 * GIB, **values),
        output=summary(1920, 1080, 11 * GIB, video_codec="h264", **values),
        encoder="h264_qsv",
    )
    await world.tick()
    await world.tick()
    radarr.replace_file(1, size=11 * GIB)  # Radarr gives the new file a new number
    await world.tick()

    await world.converter.discover_now()

    assert [(row.file_id, row.state) for row in await _rows(world)] == [(10, TranscodeState.DONE)]

    # A new download in its place is another file.
    radarr.replace_file(1, size=30 * GIB)
    await world.converter.discover_now()

    assert [(row.file_id, row.state) for row in await _rows(world)] == [
        (10, TranscodeState.DONE),
        (12, TranscodeState.WAITING),
    ]
