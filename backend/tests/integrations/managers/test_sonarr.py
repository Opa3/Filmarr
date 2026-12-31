"""The Sonarr adapter against a Sonarr that lives in the test.

Only what Sonarr does differently from Radarr: series, seasons and episodes, one entry per
episode in queue and history, its own words and numbers. The shared part is covered in
``test_radarr.py``.
"""

from collections.abc import AsyncIterator
from datetime import date, timedelta

import pytest

from filmarr.integrations.base import ServiceKind, ServiceStatus
from filmarr.integrations.managers import sonarr as sonarr_module
from filmarr.integrations.managers.base import (
    CommandStatus,
    DownloadProtocol,
    HistoryEvent,
    QueueStatus,
    Rejection,
    Season,
    SeriesManager,
    SeriesStatus,
    SeriesType,
    TrackedDownloadState,
)
from filmarr.integrations.managers.sonarr import Sonarr
from filmarr.integrations.registry import build_adapter
from tests.integrations.managers.support import (
    API_KEYS,
    HASH_B,
    NZO_B,
    FakeArr,
    connection,
    fixture,
    utc,
)

KIND = ServiceKind.SONARR
STUCK = "Polarnacht.S02E02.German.1080p.WEB.h264-OTHER"


@pytest.fixture
def api() -> FakeArr:
    return FakeArr(KIND)


@pytest.fixture
async def sonarr(api: FakeArr) -> AsyncIterator[Sonarr]:
    async with sonarr_module.build(connection(KIND), transport=api.transport) as adapter:
        yield adapter


# ----------------------------------------------------------------------------- the contract


def test_sonarr_is_a_series_manager(sonarr: Sonarr) -> None:
    manager: SeriesManager = sonarr

    assert manager.kind is ServiceKind.SONARR
    assert manager.name == "Sonarr"


async def test_the_registry_builds_sonarr_and_it_answers(api: FakeArr) -> None:
    api.serve("GET", "/system/status", "system_status")

    async with build_adapter(connection(KIND), transport=api.transport) as adapter:
        assert isinstance(adapter, Sonarr)
        status = await adapter.status()

    assert status == ServiceStatus(ok=True, version="4.0.15.2941", instance_name="Sonarr")
    assert str(api.last.url) == "http://sonarr:8989/api/v3/system/status"
    assert api.last.headers["x-api-key"] == API_KEYS[KIND]


async def test_a_radarr_at_the_address_of_sonarr_is_noticed(api: FakeArr, sonarr: Sonarr) -> None:
    api.on("GET", "/system/status", fixture(ServiceKind.RADARR, "system_status"))

    status = await sonarr.status()

    assert status.ok is False
    assert status.message == "Sonarr: the address answers, but it is not Sonarr (it is Radarr)"


async def test_download_clients_with_the_categories_of_sonarr(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/downloadclient", "downloadclient")

    qbittorrent, sabnzbd, _ = await sonarr.download_clients()

    assert (qbittorrent.kind, qbittorrent.category, qbittorrent.post_import_category) == (
        ServiceKind.QBITTORRENT,
        "sonarr",
        "sonarr-done",
    )
    assert (sabnzbd.kind, sabnzbd.category) == (ServiceKind.SABNZBD, "tv")


# ----------------------------------------------------------------------- series and episodes


async def test_series_of_the_library(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/series", "series")

    polar, coast = await sonarr.all_series()

    assert api.read_timeout() == 120.0
    assert (polar.id, polar.tvdb_id, polar.tmdb_id, polar.imdb_id) == (
        5,
        420001,
        230001,
        "tt9000001",
    )
    assert (polar.title, polar.year, polar.monitored) == ("Polarnacht", 2025, True)
    assert (polar.title_slug, coast.title_slug) == ("polarnacht", "kuestenfunk")
    assert (polar.status, polar.series_type) == (SeriesStatus.CONTINUING, SeriesType.STANDARD)
    assert polar.seasons == (
        Season(season_number=0, monitored=False, total_episode_count=2),
        Season(
            season_number=1,
            monitored=True,
            episode_file_count=8,
            episode_count=8,
            total_episode_count=8,
            size_on_disk_bytes=17179869184,
            previous_airing=utc(2025, 11, 28, 19, 15),
        ),
        Season(
            season_number=2,
            monitored=True,
            episode_file_count=3,
            episode_count=5,
            total_episode_count=8,
            size_on_disk_bytes=6442450944,
            next_airing=utc(2026, 12, 12, 19, 15),
            previous_airing=utc(2026, 12, 5, 19, 15),
        ),
    )
    assert (polar.episode_file_count, polar.episode_count, polar.total_episode_count) == (
        11,
        13,
        18,
    )
    assert polar.size_on_disk_bytes == 23622320128
    assert (polar.next_airing, polar.previous_airing) == (
        utc(2026, 12, 12, 19, 15),
        utc(2026, 12, 5, 19, 15),
    )
    assert (polar.quality_profile_id, polar.tags) == (4, (1,))
    assert (polar.path, polar.root_folder_path) == ("/data/media/tv/Polarnacht", "/data/media/tv/")
    assert polar.added_at == utc(2026, 10, 1, 8)
    assert polar.poster_url == "https://artworks.thetvdb.com/banners/posters/420001-1.jpg"

    # Sonarr writes 0 where it does not know the TMDB number.
    assert (coast.title, coast.tmdb_id, coast.imdb_id) == ("Küstenfunk", None, None)
    assert (coast.status, coast.series_type, coast.monitored) == (
        SeriesStatus.ENDED,
        SeriesType.ANIME,
        False,
    )
    assert (coast.poster_url, coast.next_airing, coast.tags) == (None, None, ())
    assert [season.season_number for season in coast.seasons] == [1]


async def test_one_series_by_its_number_or_by_tvdb(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/series/5", "series_single")
    api.on("GET", "/series", [fixture(KIND, "series_single")])

    assert (await sonarr.series(5)).title == "Polarnacht"
    found = await sonarr.series_by_tvdb(420001)
    assert found is not None
    assert found.id == 5
    assert api.query() == {"tvdbId": "420001"}

    api.on("GET", "/series", [])
    assert await sonarr.series_by_tvdb(420009) is None


async def test_episodes_of_a_series_or_a_season(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/episode", "episode")

    first, later, unknown = await sonarr.episodes(5, season_number=2, include_files=True)

    assert api.query() == {"seriesId": "5", "seasonNumber": "2", "includeEpisodeFile": "true"}
    assert (first.id, first.series_id, first.tvdb_id) == (2001, 5, 9100201)
    assert (first.season_number, first.episode_number, first.absolute_episode_number) == (2, 1, 9)
    assert (first.title, first.has_file, first.monitored) == ("Eis", True, True)
    assert (first.air_date, first.air_date_utc) == (
        date(2026, 11, 14),
        utc(2026, 11, 14, 19, 15),
    )
    assert first.file is not None
    assert (first.file.id, first.file.resolution, first.file.size_bytes) == (
        301,
        "1920x1080",
        2147483648,
    )
    assert first.file.duration_seconds == 2698  # "44:58"
    assert first.file.quality is not None
    assert (first.file.quality.name, first.file.quality.source) == ("WEBDL-1080p", "web")
    assert first.series is None
    assert (later.episode_number, later.has_file, later.file) == (5, False, None)
    assert (unknown.air_date, unknown.air_date_utc) == (None, None)

    await sonarr.episodes(5)
    assert api.query() == {"seriesId": "5", "includeEpisodeFile": "false"}


# --------------------------------------------------------------------- queue and history


async def test_the_queue_lists_a_download_once_per_episode(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/queue", "queue")

    page = await sonarr.queue()
    third, fourth, stuck = page.items

    assert api.query() == {
        "page": "1",
        "pageSize": "200",
        "includeUnknownSeriesItems": "true",
        "includeEpisode": "true",
    }
    # One download with two episodes: two entries with the same download id.
    assert third.download_id == fourth.download_id == HASH_B
    assert (third.id, fourth.id) == (2101, 2102)
    assert (third.series_id, third.season_number, third.episode_id) == (5, 2, 2003)
    assert third.episode is not None
    assert fourth.episode is not None
    assert (third.episode.episode_number, third.episode.title) == (3, "Nebel")
    assert (fourth.episode.episode_number, fourth.episode_id) == (4, 2004)
    assert third.time_left == timedelta(days=1, hours=2, minutes=3, seconds=4)
    assert (third.progress, third.movie_id) == (0.75, None)
    assert third.estimated_completion == utc(2026, 12, 10, 22, 48, 4)

    assert (stuck.status, stuck.tracked_state) == (
        QueueStatus.COMPLETED,
        TrackedDownloadState.IMPORT_PENDING,
    )
    assert (stuck.download_id, stuck.protocol) == (NZO_B, DownloadProtocol.USENET)
    assert stuck.status_messages[0].title == STUCK
    assert stuck.status_messages[0].messages == (
        f"No files found are eligible for import in /data/usenet/tv/{STUCK}",
    )
    assert stuck.episode is not None
    assert stuck.episode.title == "Schnee"


async def test_the_history_with_the_words_and_numbers_of_sonarr(
    api: FakeArr, sonarr: Sonarr
) -> None:
    api.serve("GET", "/history", "history")

    page = await sonarr.history(events=[HistoryEvent.FILE_DELETED, HistoryEvent.FOLDER_IMPORTED])
    imported, deleted, grabbed, from_folder = page.items

    assert api.query() == {
        "page": "1",
        "pageSize": "50",
        "sortKey": "date",
        "sortDirection": "descending",
        "eventType": ["5", "2"],
        "includeEpisode": "true",
    }
    assert [record.event for record in page.items] == [
        HistoryEvent.IMPORTED,
        HistoryEvent.FILE_DELETED,
        HistoryEvent.GRABBED,
        HistoryEvent.FOLDER_IMPORTED,
    ]
    assert (imported.id, imported.series_id, imported.episode_id) == (704, 5, 2001)
    assert imported.episode is not None
    assert (imported.episode.season_number, imported.episode.episode_number) == (2, 1)
    assert (imported.download_id, imported.download_client) == ("SABnzbd_nzo_e1ok", "SABnzbd")
    assert imported.imported_path == (
        "/data/media/tv/Polarnacht/Season 02/Polarnacht - S02E01 - Eis WEBDL-1080p.mkv"
    )
    assert (deleted.reason, deleted.size_bytes) == ("Upgrade", 734003200)
    assert (grabbed.protocol, grabbed.indexer) == (
        DownloadProtocol.USENET,
        "Usenet Indexer (Prowlarr)",
    )
    assert (from_folder.date, from_folder.movie_id) == (utc(2026, 10, 1, 8, 5), None)
    assert "not-for-filmarr" not in page.model_dump_json()


async def test_the_history_of_a_series_and_since_a_moment(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/history/series", "history_series")
    api.serve("GET", "/history/since", "history_series")

    of_series = await sonarr.history_for_series(5, season_number=2, event=HistoryEvent.GRABBED)
    assert [record.id for record in of_series] == [704, 703, 702]
    assert api.query() == {
        "seriesId": "5",
        "seasonNumber": "2",
        "eventType": "1",
        "includeEpisode": "true",
    }

    await sonarr.history_for_series(5)
    assert api.query() == {"seriesId": "5", "includeEpisode": "true"}

    since = await sonarr.history_since(utc(2026, 11, 14), event=HistoryEvent.IMPORTED)
    assert since[0].episode is not None
    assert api.query() == {
        "date": "2026-11-14T00:00:00Z",
        "eventType": "3",
        "includeEpisode": "true",
    }


# -------------------------------------------------------------------- wanted and calendar


async def test_missing_episodes_and_episodes_below_the_cutoff(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/wanted/missing", "wanted_missing")
    api.serve("GET", "/wanted/cutoff", "wanted_cutoff")

    missing = await sonarr.missing()
    assert api.query() == {
        "page": "1",
        "pageSize": "50",
        "monitored": "true",
        "includeSeries": "true",
    }
    (snow,) = missing.items
    assert (snow.title, snow.has_file, missing.total) == ("Schnee", False, 1)
    # The series comes with the episode, so the caller knows what is missing.
    assert snow.series is not None
    assert (snow.series.title, snow.series.tvdb_id) == ("Polarnacht", 420001)

    below = await sonarr.cutoff_unmet(page=2, page_size=5)
    assert api.query() == {
        "page": "2",
        "pageSize": "5",
        "monitored": "true",
        "includeSeries": "true",
        "includeEpisodeFile": "true",
    }
    assert below.items[0].file is not None
    assert below.items[0].file.id == 301


async def test_the_calendar(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/calendar", "calendar")

    (storm,) = await sonarr.calendar(utc(2026, 12, 10), utc(2026, 12, 17), include_unmonitored=True)

    assert api.query() == {
        "start": "2026-12-10T00:00:00Z",
        "end": "2026-12-17T00:00:00Z",
        "unmonitored": "true",
        "includeSeries": "true",
    }
    assert (storm.title, storm.episode_number, storm.air_date_utc) == (
        "Sturm",
        5,
        utc(2026, 12, 12, 19, 15),
    )
    assert storm.series is not None
    assert storm.series.id == 5


# ------------------------------------------------------------------- search and releases


async def test_searches_for_a_series_a_season_and_episodes(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("POST", "/command", "command_search")

    command = await sonarr.search_episodes([2005])
    assert api.body() == {"name": "EpisodeSearch", "episodeIds": [2005]}
    assert (command.id, command.name, command.status) == (
        9101,
        "EpisodeSearch",
        CommandStatus.QUEUED,
    )

    await sonarr.search_series(5)
    assert api.body() == {"name": "SeriesSearch", "seriesId": 5}
    await sonarr.search_season(5, 2)
    assert api.body() == {"name": "SeasonSearch", "seriesId": 5, "seasonNumber": 2}
    await sonarr.search_missing()
    assert api.body() == {"name": "MissingEpisodeSearch", "monitored": True}
    await sonarr.search_cutoff_unmet()
    assert api.body() == {"name": "CutoffUnmetEpisodeSearch", "monitored": True}
    await sonarr.refresh_downloads()
    assert api.body() == {"name": "RefreshMonitoredDownloads"}

    asked = len(api.requests)
    with pytest.raises(ValueError, match="at least one episode"):
        await sonarr.search_episodes([])
    assert len(api.requests) == asked


async def test_the_hits_of_an_interactive_search(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/release", "release")

    hits = await sonarr.releases(episode_id=2005)
    pack, repack, unmapped = hits

    assert api.query() == {"episodeId": "2005"}
    assert (pack.full_season, pack.season_number, pack.episode_numbers) == (True, 2, ())
    assert (pack.series_id, pack.movie_id, pack.seeders) == (5, None, 17)
    assert (pack.rejected, pack.rejections) == (
        True,
        ("Full season pack: not all episodes have aired",),
    )
    assert pack.age == timedelta(minutes=1812)

    assert (repack.approved, repack.episode_numbers, repack.season_number) == (True, (5,), 2)
    assert repack.quality is not None
    assert (repack.quality.revision, repack.quality.is_repack) == (2, True)
    assert (repack.custom_formats, repack.custom_format_score) == (("Repack",), 5)

    # Newer builds give the reasons as objects, and a hit may belong to no series.
    assert (unmapped.series_id, unmapped.rejections) == (None, ("Unknown Series",))
    assert (unmapped.download_allowed, unmapped.season_number, unmapped.episode_numbers) == (
        False,
        2,
        (5,),
    )
    shown = "".join(hit.model_dump_json() for hit in hits)
    assert "not-for-filmarr" not in shown
    assert "magnet" not in shown


async def test_hits_for_a_whole_season_need_series_and_season(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/release", "release")

    await sonarr.releases(series_id=5, season_number=2)
    assert api.query() == {"seriesId": "5", "seasonNumber": "2"}

    asked = len(api.requests)
    with pytest.raises(ValueError, match="an episode, or a series together with a season"):
        await sonarr.releases(series_id=5)
    with pytest.raises(ValueError, match="an episode, or a series together with a season"):
        await sonarr.releases()
    assert len(api.requests) == asked


async def test_grabbing_a_hit_for_an_episode(api: FakeArr, sonarr: Sonarr) -> None:
    api.on("POST", "/release", {})

    await sonarr.grab("usenet-9a8b7c6d", 5, series_id=5, episode_id=2005)

    assert api.body() == {
        "guid": "usenet-9a8b7c6d",
        "indexerId": 5,
        "seriesId": 5,
        "episodeId": 2005,
    }


# -------------------------------------------------------------------------- manual import


async def test_a_manual_import_maps_files_to_episodes(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/manualimport", "manualimport")
    api.serve("POST", "/command", "command_import")

    known, stranger = await sonarr.import_candidates(NZO_B)

    assert api.query() == {"downloadId": NZO_B, "filterExistingFiles": "false"}
    assert known.series is not None
    assert (known.series.id, known.season_number) == (5, 2)
    assert [episode.id for episode in known.episodes] == [2002]
    assert (known.release_type, known.movie) == ("singleEpisode", None)
    assert known.rejections == (
        Rejection(reason="Episode file already imported at 12/01/2026 20:00:00", permanent=True),
    )
    assert (stranger.series, stranger.episodes, stranger.release_type) == (None, (), "unknown")

    command = await sonarr.manual_import(
        [known.choose(), stranger.choose(series_id=5, episode_ids=[2003])]
    )

    assert (command.id, command.name) == (9102, "ManualImport")
    web = {"id": 3, "name": "WEBDL-1080p", "source": "web", "resolution": 1080}
    hdtv = {"id": 4, "name": "HDTV-720p", "source": "television", "resolution": 720}
    revision = {"version": 1, "real": 0, "isRepack": False}
    assert api.body() == {
        "name": "ManualImport",
        "importMode": "auto",
        "files": [
            {
                "path": f"/data/usenet/tv/{STUCK}/polarnacht.s02e02.mkv",
                "folderName": STUCK,
                "seriesId": 5,
                "episodeIds": [2002],
                "releaseGroup": "OTHER",
                "quality": {"quality": web, "revision": revision},
                "languages": [{"id": 4, "name": "German"}],
                "indexerFlags": 0,
                "releaseType": "singleEpisode",
                "downloadId": NZO_B,
            },
            {
                "path": f"/data/usenet/tv/{STUCK}/unknown.mkv",
                "folderName": STUCK,
                "seriesId": 5,
                "episodeIds": [2003],
                "quality": {"quality": hdtv, "revision": revision},
                "languages": [],
                "indexerFlags": 0,
                "releaseType": "unknown",
                "downloadId": NZO_B,
            },
        ],
    }


async def test_a_manual_import_needs_series_and_episodes(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/manualimport", "manualimport")
    _, stranger = await sonarr.import_candidates(NZO_B)
    asked = len(api.requests)

    with pytest.raises(ValueError, match="no series or no episodes chosen"):
        await sonarr.manual_import([stranger.choose()])
    with pytest.raises(ValueError, match="no series or no episodes chosen"):
        await sonarr.manual_import([stranger.choose(series_id=5)])

    assert len(api.requests) == asked


async def test_the_blocklist_names_series_and_episodes(api: FakeArr, sonarr: Sonarr) -> None:
    api.serve("GET", "/blocklist", "blocklist")

    (entry,) = (await sonarr.blocklist()).items

    assert (entry.id, entry.series_id, entry.episode_ids, entry.movie_id) == (21, 5, (2002,), None)
    assert entry.message == "Download failed: missing articles"
    assert entry.date == utc(2026, 12, 9, 18)
