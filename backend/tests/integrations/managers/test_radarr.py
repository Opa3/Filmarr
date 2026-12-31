"""The Radarr adapter against a Radarr that lives in the test.

What Radarr shares with Sonarr (``arr.py``) is tested here as well: the instance, queue,
history, commands, releases, manual import, blocklist, and how errors are told.
``test_sonarr.py`` only looks at what Sonarr does differently.
"""

import inspect
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationRateLimitError,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.managers import radarr as radarr_module
from filmarr.integrations.managers.base import (
    CommandResult,
    CommandStatus,
    DiskSpace,
    DownloadProtocol,
    HealthLevel,
    HistoryEvent,
    ImportMode,
    Language,
    ManagerDownloadClient,
    MovieManager,
    MovieStatus,
    QualityProfile,
    QueueStatus,
    Rejection,
    RootFolder,
    StatusMessage,
    Tag,
    TrackedDownloadState,
    TrackedDownloadStatus,
)
from filmarr.integrations.managers.radarr import Radarr
from filmarr.integrations.registry import adapter_available, build_adapter
from tests.integrations.managers.support import (
    API_KEYS,
    HASH_A,
    HASH_UNKNOWN,
    NZO_A,
    FakeArr,
    Handler,
    connection,
    fixture,
    utc,
)

KIND = ServiceKind.RADARR
KEY = API_KEYS[KIND]
STUCK = "Die.letzte.Faehre.2025.German.1080p.BluRay.x264-OTHER"
NOT_AN_UPGRADE = (
    "Not an upgrade for existing movie file(s). Existing quality: Bluray-1080p. "
    "New Quality Bluray-1080p."
)


@pytest.fixture
def api() -> FakeArr:
    return FakeArr(KIND)


@pytest.fixture
async def radarr(api: FakeArr) -> AsyncIterator[Radarr]:
    async with radarr_module.build(connection(KIND), transport=api.transport) as adapter:
        yield adapter


# ----------------------------------------------------------------------------- the contract


def test_radarr_is_a_movie_manager(radarr: Radarr) -> None:
    manager: MovieManager = radarr

    assert manager.kind is ServiceKind.RADARR
    assert manager.name == "Radarr 4K"


async def test_the_registry_builds_radarr_and_it_answers(api: FakeArr) -> None:
    api.serve("GET", "/system/status", "system_status")

    assert adapter_available(KIND)
    async with build_adapter(connection(KIND), transport=api.transport) as adapter:
        assert isinstance(adapter, Radarr)
        status = await adapter.status()

    assert status == ServiceStatus(ok=True, version="5.26.2.10099", instance_name="Radarr 4K")
    # The URL base of the connection stays in front of the API path.
    assert str(api.last.url) == "http://radarr:7878/radarr/api/v3/system/status"
    assert api.last.headers["x-api-key"] == KEY
    assert api.read_timeout() == 30.0


# ------------------------------------------------------------------------------- the status


def raising(error: type[httpx.TransportError]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("the test says no", request=request)

    return handler


def login_page(request: httpx.Request) -> httpx.Response:
    return httpx.Response(302, headers={"location": "/radarr/login?returnUrl=/radarr/api/v3"})


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (raising(httpx.ConnectError), "Radarr 4K: not reachable"),
        (raising(httpx.ReadTimeout), "Radarr 4K: request timed out"),
        (lambda request: httpx.Response(503), "Radarr 4K: server error (HTTP 503)"),
        (
            lambda request: httpx.Response(200, text="<html>Welcome to nginx</html>"),
            "Radarr 4K: response is not valid JSON",
        ),
        (
            login_page,
            "Radarr 4K: the address redirects (HTTP 302), check the address and the URL base",
        ),
        (
            lambda request: httpx.Response(200, json=fixture(ServiceKind.SONARR, "system_status")),
            "Radarr 4K: the address answers, but it is not Radarr (it is Sonarr)",
        ),
        (
            lambda request: httpx.Response(200, json={"version": "1.0"}),
            "Radarr 4K: the address answers, but it is not Radarr",
        ),
        (
            lambda request: httpx.Response(200, json=["not", "an", "object"]),
            "Radarr 4K: the address answers, but it is not Radarr",
        ),
    ],
)
async def test_the_status_says_what_is_wrong_and_never_raises(
    api: FakeArr, radarr: Radarr, answer: Handler, message: str
) -> None:
    api.on("GET", "/system/status", answer)

    status = await radarr.status()

    assert status.ok is False
    assert status.message == message
    assert status.instance_name is None


async def test_a_wrong_key_is_told_without_showing_it(api: FakeArr) -> None:
    api.serve("GET", "/system/status", "system_status")
    wrong = connection(KIND, api_key=SecretStr("wrong-radarr-key-9876543210"))

    async with radarr_module.build(wrong, transport=api.transport) as adapter:
        status = await adapter.status()
        with pytest.raises(IntegrationAuthError) as error:
            await adapter.queue()

    assert status == ServiceStatus(
        ok=False, message="Radarr 4K: access denied (HTTP 401)", auth_failed=True
    )
    assert str(error.value) == "Radarr 4K: access denied (HTTP 401)"
    assert "wrong-radarr-key" not in repr(adapter.config)


# ----------------------------------------------------------------------------- the instance


async def test_health_messages(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/health", "health")

    indexers, folder = await radarr.health()

    assert (indexers.source, indexers.level) == ("IndexerStatusCheck", HealthLevel.WARNING)
    assert indexers.message == "Indexers unavailable due to failures: Usenet Indexer (Prowlarr)"
    assert indexers.wiki_url is not None
    assert indexers.wiki_url.endswith("#indexers-are-unavailable-due-to-failures")
    assert (folder.source, folder.level) == ("RootFolderCheck", HealthLevel.ERROR)
    assert folder.message == "Missing root folder: /data/media/movies-old"


async def test_disk_space_root_folders_profiles_and_tags(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/diskspace", "diskspace")
    api.serve("GET", "/rootfolder", "rootfolder")
    api.serve("GET", "/qualityprofile", "qualityprofile")
    api.serve("GET", "/tag", "tag")

    assert await radarr.disk_space() == [
        DiskSpace(path="/data", free_bytes=1099511627776, total_bytes=4398046511104),
        DiskSpace(path="/config", label="config", free_bytes=21474836480, total_bytes=53687091200),
    ]
    assert await radarr.root_folders() == [
        RootFolder(id=1, path="/data/media/movies", accessible=True, free_bytes=1099511627776),
        RootFolder(id=2, path="/data/media/movies-old", accessible=False),
    ]
    # The cutoff is the number of a quality or of a group of qualities.
    assert await radarr.quality_profiles() == [
        QualityProfile(id=4, name="HD-1080p", upgrade_allowed=True, cutoff="Bluray-1080p"),
        QualityProfile(id=6, name="Ultra-HD", upgrade_allowed=False, cutoff="WEB 2160p"),
    ]
    assert await radarr.tags() == [Tag(id=1, label="seerr"), Tag(id=2, label="kids")]


async def test_download_clients_without_their_credentials(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/downloadclient", "downloadclient")

    clients = await radarr.download_clients()
    qbittorrent, sabnzbd, other = clients

    assert qbittorrent == ManagerDownloadClient(
        id=1,
        name="qBittorrent",
        implementation="QBittorrent",
        kind=ServiceKind.QBITTORRENT,
        protocol=DownloadProtocol.TORRENT,
        enabled=True,
        priority=1,
        host="qbittorrent",
        port=8080,
        use_ssl=False,
        url_base=None,
        address="http://qbittorrent:8080",
        category="radarr",
        post_import_category="radarr-done",
        remove_completed=True,
        remove_failed=True,
    )
    assert (sabnzbd.kind, sabnzbd.protocol) == (ServiceKind.SABNZBD, DownloadProtocol.USENET)
    assert (sabnzbd.address, sabnzbd.url_base) == ("https://sabnzbd:8085/sab", "sab")
    assert (sabnzbd.category, sabnzbd.post_import_category) == ("movies", None)
    assert (sabnzbd.remove_completed, sabnzbd.remove_failed) == (True, False)
    assert (other.name, other.kind, other.enabled) == ("Transmission (alt)", None, False)
    assert (other.implementation, other.priority) == ("Transmission", 2)
    shown = "".join(client.model_dump_json() for client in clients)
    assert "not-for-filmarr" not in shown
    assert "admin" not in shown


# ---------------------------------------------------------------------------------- films


async def test_films_of_the_library(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/movie", "movie")

    nordlicht, ferry, flood = await radarr.movies()

    assert api.read_timeout() == 120.0
    assert (nordlicht.id, nordlicht.tmdb_id, nordlicht.imdb_id) == (14, 900001, "tt9000014")
    assert (nordlicht.title, nordlicht.original_title, nordlicht.year) == (
        "Nordlicht",
        "Nordlicht",
        2024,
    )
    assert nordlicht.monitored
    assert (nordlicht.status, nordlicht.minimum_availability, nordlicht.is_available) == (
        MovieStatus.RELEASED,
        MovieStatus.RELEASED,
        True,
    )
    assert nordlicht.in_cinemas == utc(2024, 2, 27)
    assert nordlicht.digital_release == utc(2024, 4, 16)
    assert nordlicht.physical_release == utc(2024, 5, 14)
    assert (nordlicht.has_file, nordlicht.size_on_disk_bytes) == (True, 8589934592)
    assert (nordlicht.quality_profile_id, nordlicht.tags) == (4, (1,))
    assert nordlicht.path == "/data/media/movies/Nordlicht (2024)"
    assert nordlicht.root_folder_path == "/data/media/movies"
    assert nordlicht.added_at == utc(2026, 11, 2, 18, 21, 7)
    assert nordlicht.poster_url == "https://image.tmdb.org/t/p/original/poster-900001.jpg"

    file = nordlicht.file
    assert file is not None
    assert (file.id, file.size_bytes, file.resolution) == (31, 8589934592, "1920x804")
    assert file.duration_seconds == 7083  # "1:58:03"
    assert file.relative_path == "Nordlicht (2024) WEBDL-1080p.mkv"
    assert file.quality is not None
    assert (file.quality.name, file.quality.source, file.quality.resolution) == (
        "WEBDL-1080p",
        "webdl",
        1080,
    )
    assert [language.name for language in file.languages] == ["German", "English"]
    assert (file.release_group, file.custom_format_score) == ("GROUP", 100)
    assert file.quality_cutoff_not_met
    assert file.added_at == utc(2026, 12, 9, 19, 2, 11)

    assert (ferry.title, ferry.has_file, ferry.file) == ("Die letzte Fähre", False, None)
    assert ferry.physical_release is None
    assert (flood.status, flood.is_available, flood.imdb_id) == (
        MovieStatus.ANNOUNCED,
        False,
        None,
    )
    assert (flood.in_cinemas, flood.digital_release, flood.tags) == (utc(2027, 3, 11), None, ())


async def test_one_film_by_its_number_or_by_tmdb(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/movie/14", "movie_single")
    api.on("GET", "/movie", [fixture(KIND, "movie_single")])

    assert (await radarr.movie(14)).title == "Nordlicht"
    found = await radarr.movie_by_tmdb(900001)
    assert found is not None
    assert found.id == 14
    assert api.query() == {"tmdbId": "900001"}

    api.on("GET", "/movie", [])
    assert await radarr.movie_by_tmdb(900009) is None


async def test_an_unknown_film_is_an_error_with_the_words_of_radarr(
    api: FakeArr, radarr: Radarr
) -> None:
    with pytest.raises(IntegrationResponseError) as error:
        await radarr.movie(99)

    assert error.value.status_code == 404
    assert str(error.value) == "Radarr 4K: NotFound (HTTP 404)"


# ---------------------------------------------------------------------------------- queue


async def test_the_queue(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/queue", "queue")

    page = await radarr.queue()
    running, blocked, delayed, unknown = page.items

    assert api.query() == {"page": "1", "pageSize": "200", "includeUnknownMovieItems": "true"}
    assert (page.page, page.page_size, page.total, page.has_more) == (1, 200, 4, False)

    assert (running.id, running.download_id, running.movie_id) == (1001, HASH_A, 14)
    assert running.title == "Nordlicht.2024.German.DL.1080p.WEB.H264-GROUP"
    assert (running.status, running.tracked_state, running.tracked_status) == (
        QueueStatus.DOWNLOADING,
        TrackedDownloadState.DOWNLOADING,
        TrackedDownloadStatus.OK,
    )
    assert (running.status_messages, running.error_message) == ((), None)
    assert (running.protocol, running.download_client, running.indexer) == (
        DownloadProtocol.TORRENT,
        "qBittorrent",
        "Movie Tracker (Prowlarr)",
    )
    assert running.quality is not None
    assert (running.quality.name, running.quality.modifier) == ("WEBDL-1080p", None)
    assert running.languages == (Language(id=4, name="German"), Language(id=1, name="English"))
    assert (running.custom_formats, running.custom_format_score) == (("German DL",), 100)
    assert (running.size_bytes, running.size_left_bytes) == (8589934592, 2147483648)
    assert running.progress == 0.75
    assert running.time_left == timedelta(minutes=14, seconds=30)
    assert running.estimated_completion == utc(2026, 12, 9, 21, 45)
    assert running.added_at == utc(2026, 12, 9, 20, 30)
    assert running.output_path == (
        "/data/torrents/radarr/Nordlicht.2024.German.DL.1080p.WEB.H264-GROUP"
    )
    assert (running.series_id, running.episode_id, running.episode) == (None, None, None)

    # A film that Seerr asked for has not arrived: here is why.
    assert (blocked.status, blocked.tracked_state, blocked.tracked_status) == (
        QueueStatus.COMPLETED,
        TrackedDownloadState.IMPORT_BLOCKED,
        TrackedDownloadStatus.WARNING,
    )
    assert (blocked.download_id, blocked.protocol) == (NZO_A, DownloadProtocol.USENET)
    assert blocked.status_messages == (
        StatusMessage(
            title=STUCK,
            messages=(
                "Movie title mismatch, automatic import is not possible. Manual Import required.",
            ),
        ),
        StatusMessage(title="One or more files could not be imported", messages=(NOT_AN_UPGRADE,)),
    )
    assert (blocked.progress, blocked.time_left) == (1.0, timedelta(0))

    # Held back by a delay profile: not handed to a download client yet.
    assert (delayed.id, delayed.status) == (1694511111, QueueStatus.DELAY)
    assert (delayed.download_id, delayed.download_client) == (None, None)
    assert (delayed.tracked_state, delayed.tracked_status, delayed.time_left) == (None, None, None)
    assert delayed.progress == 0.0

    assert (unknown.movie_id, unknown.download_id) == (None, HASH_UNKNOWN)
    assert unknown.tracked_state is TrackedDownloadState.IMPORT_PENDING
    assert unknown.quality is not None
    assert (unknown.quality.name, unknown.quality.resolution) == ("Unknown", None)
    assert unknown.status_messages[0].messages == (
        "Unknown Movie. Unable to identify correct movie using release name.",
    )


async def test_the_queue_page_by_page_and_without_strangers(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/queue", "queue")

    await radarr.queue(page=3, page_size=20, include_unknown=False)

    assert api.query() == {"page": "3", "pageSize": "20", "includeUnknownMovieItems": "false"}


async def test_removing_from_the_queue_sends_every_switch(api: FakeArr, radarr: Radarr) -> None:
    api.on("DELETE", "/queue/1002")

    await radarr.remove_from_queue(
        1002, remove_from_client=False, blocklist=True, skip_redownload=True
    )

    assert (api.last.method, api.last.url.path) == ("DELETE", "/radarr/api/v3/queue/1002")
    # Left out, Radarr would delete the download in the client.
    assert api.query() == {
        "removeFromClient": "false",
        "blocklist": "true",
        "skipRedownload": "true",
        "changeCategory": "false",
    }

    await radarr.remove_from_queue(
        1002, remove_from_client=True, blocklist=False, skip_redownload=False, change_category=True
    )
    assert api.query() == {
        "removeFromClient": "true",
        "blocklist": "false",
        "skipRedownload": "false",
        "changeCategory": "true",
    }


def test_removing_from_the_queue_has_no_destructive_default() -> None:
    parameters = inspect.signature(Radarr.remove_from_queue).parameters

    for name in ("remove_from_client", "blocklist", "skip_redownload"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        assert parameters[name].default is inspect.Parameter.empty


async def test_removing_an_entry_that_is_gone(api: FakeArr, radarr: Radarr) -> None:
    with pytest.raises(IntegrationResponseError) as error:
        await radarr.remove_from_queue(
            4711, remove_from_client=False, blocklist=False, skip_redownload=False
        )

    assert error.value.status_code == 404


# -------------------------------------------------------------------------------- history


async def test_the_history(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/history", "history")

    page = await radarr.history()
    failed, imported, deleted, grabbed = page.items

    assert api.query() == {
        "page": "1",
        "pageSize": "50",
        "sortKey": "date",
        "sortDirection": "descending",
    }
    assert (failed.id, failed.event, failed.movie_id) == (504, HistoryEvent.FAILED, 15)
    assert (failed.date, failed.download_id) == (utc(2026, 12, 9, 20, 10), "SABnzbd_nzo_failed01")
    assert failed.message == "Unpacking failed, write error or disk is full?"
    assert (failed.download_client, failed.indexer) == ("SABnzbd", "Usenet Indexer (Prowlarr)")
    assert failed.size_bytes == 6442450944
    assert failed.source_title == "Die.letzte.Faehre.2025.German.1080p.WEB.h264-BAD"

    assert (imported.event, imported.download_id) == (HistoryEvent.IMPORTED, HASH_A)
    assert imported.date == utc(2026, 12, 9, 19, 2, 11, 456789)
    assert imported.imported_path == (
        "/data/media/movies/Nordlicht (2024)/Nordlicht (2024) WEBDL-1080p.mkv"
    )
    assert imported.dropped_path is not None
    assert imported.dropped_path.endswith("/nordlicht.mkv")
    assert (imported.release_group, imported.custom_format_score) == ("GROUP", 100)
    assert imported.quality_cutoff_not_met

    assert (deleted.event, deleted.reason, deleted.download_id) == (
        HistoryEvent.FILE_DELETED,
        "Upgrade",
        None,
    )
    assert deleted.quality is not None
    assert deleted.quality.name == "HDTV-720p"

    assert (grabbed.event, grabbed.protocol) == (HistoryEvent.GRABBED, DownloadProtocol.TORRENT)
    assert (grabbed.indexer, grabbed.download_client) == ("Movie Tracker (Prowlarr)", "qBittorrent")
    # The link the release was fetched with carries the key of the indexer manager.
    shown = page.model_dump_json()
    assert "not-for-filmarr" not in shown
    assert "apikey" not in shown


async def test_the_history_filtered_by_events_and_download(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/history", "history")

    await radarr.history(
        page=2,
        page_size=10,
        events=[HistoryEvent.GRABBED, HistoryEvent.FILE_DELETED, HistoryEvent.FOLDER_IMPORTED],
        download_id=HASH_A,
    )

    # Radarr takes the numbers of its own events, and Sonarr has other numbers.
    assert api.query() == {
        "page": "2",
        "pageSize": "10",
        "sortKey": "date",
        "sortDirection": "descending",
        "eventType": ["1", "6", "7"],
        "downloadId": HASH_A,
    }


async def test_the_history_since_a_moment_and_of_one_film(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/history/since", "history_since")
    api.serve("GET", "/history/movie", "history_since")
    berlin = datetime.fromisoformat("2026-12-09T20:00:00+01:00")

    since = await radarr.history_since(berlin, event=HistoryEvent.FAILED)
    assert [record.id for record in since] == [504, 503]
    assert api.query() == {"date": "2026-12-09T19:00:00Z", "eventType": "4"}

    await radarr.history_since(berlin)
    assert api.query() == {"date": "2026-12-09T19:00:00Z"}

    of_film = await radarr.history_for_movie(14, event=HistoryEvent.IMPORTED)
    assert [record.event for record in of_film] == [HistoryEvent.FAILED, HistoryEvent.IMPORTED]
    assert api.query() == {"movieId": "14", "eventType": "3"}


async def test_history_events_radarr_does_not_know(api: FakeArr, radarr: Radarr) -> None:
    api.on(
        "GET",
        "/history/movie",
        [{"id": 1, "date": "2026-12-09T20:10:00Z", "eventType": "somethingNew", "data": None}],
    )

    (record,) = await radarr.history_for_movie(14)

    assert record.event is HistoryEvent.UNKNOWN
    with pytest.raises(ValueError, match="Radarr has no history event unknown"):
        await radarr.history(events=[HistoryEvent.UNKNOWN])
    with pytest.raises(ValueError, match="time zone"):
        await radarr.history_since(datetime(2026, 12, 9, 20, 0))


async def test_a_download_is_marked_as_failed_and_its_file_deleted(
    api: FakeArr, radarr: Radarr
) -> None:
    api.on("GET", "/history/movie", fixture(ServiceKind.RADARR, "history")["records"])
    api.on("POST", "/history/failed/501")
    api.on("DELETE", "/moviefile/31")

    history = await radarr.history_for_movie(14)
    files = {record.id: record.file_id for record in history}
    # Only an import names the file it became.
    assert files == {504: None, 503: 31, 502: None, 501: None}

    await radarr.mark_failed(501)
    assert (api.last.method, api.last.url.path) == ("POST", f"{api.root}/history/failed/501")
    await radarr.delete_movie_file(31)
    assert (api.last.method, api.last.url.path) == ("DELETE", f"{api.root}/moviefile/31")


# -------------------------------------------------------------------- wanted and calendar


async def test_missing_films_and_films_below_the_cutoff(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/wanted/missing", "wanted_missing")
    api.serve("GET", "/wanted/cutoff", "wanted_cutoff")

    missing = await radarr.missing()
    assert api.query() == {"page": "1", "pageSize": "50", "monitored": "true"}
    assert [movie.title for movie in missing.items] == ["Die letzte Fähre", "Sturmflut"]
    assert (missing.total, missing.has_more) == (57, True)

    below = await radarr.cutoff_unmet(page=2, page_size=5)
    assert api.last.url.path.endswith("/wanted/cutoff")
    assert api.query() == {"page": "2", "pageSize": "5", "monitored": "true"}
    assert [movie.title for movie in below.items] == ["Nordlicht"]
    assert below.items[0].file is not None
    assert below.items[0].file.quality_cutoff_not_met


async def test_the_calendar(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/calendar", "calendar")

    (flood,) = await radarr.calendar(utc(2027, 3, 1), utc(2027, 4, 1))

    assert api.query() == {
        "start": "2027-03-01T00:00:00Z",
        "end": "2027-04-01T00:00:00Z",
        "unmonitored": "false",
    }
    assert (flood.title, flood.in_cinemas) == ("Sturmflut", utc(2027, 3, 11))

    await radarr.calendar(utc(2027, 3, 1), utc(2027, 4, 1), include_unmonitored=True)
    assert api.query()["unmonitored"] == "true"


# ------------------------------------------------------------------- search and commands


async def test_a_search_is_started_as_a_command(api: FakeArr, radarr: Radarr) -> None:
    api.serve("POST", "/command", "command_search")

    command = await radarr.search_movies([14])

    assert api.body() == {"name": "MoviesSearch", "movieIds": [14]}
    assert (command.id, command.name) == (9001, "MoviesSearch")
    assert (command.status, command.result, command.finished) == (
        CommandStatus.QUEUED,
        CommandResult.UNKNOWN,
        False,
    )
    assert command.queued_at == utc(2026, 12, 9, 21)
    assert (command.started_at, command.duration, command.message) == (None, None, None)

    await radarr.search_missing()
    assert api.body() == {"name": "MissingMoviesSearch"}
    await radarr.search_cutoff_unmet()
    assert api.body() == {"name": "CutoffUnmetMoviesSearch"}
    await radarr.refresh_downloads()
    assert api.body() == {"name": "RefreshMonitoredDownloads"}


async def test_a_search_needs_a_film(api: FakeArr, radarr: Radarr) -> None:
    with pytest.raises(ValueError, match="at least one film"):
        await radarr.search_movies([])

    assert api.requests == []


async def test_how_a_command_went(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/command/9001", "command_done")

    command = await radarr.command(9001)

    assert (command.status, command.result, command.finished) == (
        CommandStatus.COMPLETED,
        CommandResult.SUCCESSFUL,
        True,
    )
    assert (command.started_at, command.ended_at) == (
        utc(2026, 12, 9, 21, 0, 1),
        utc(2026, 12, 9, 21, 0, 42),
    )
    assert command.duration == timedelta(seconds=41.1234567)
    assert command.message == "Completed"


# ------------------------------------------------------------------------------- releases


async def test_the_hits_of_an_interactive_search(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/release", "release")

    hits = await radarr.releases(14)
    approved, rejected, unmapped = hits

    assert api.query() == {"movieId": "14"}
    # Radarr waits for every indexer before it answers.
    assert api.read_timeout() == 120.0

    assert (approved.guid, approved.indexer_id) == ("https://tracker.example.test/torrent/4711", 3)
    assert approved.indexer == "Movie Tracker (Prowlarr)"
    assert approved.title == "Nordlicht.2024.German.DL.1080p.WEB.H264-GROUP"
    assert (approved.size_bytes, approved.age) == (8589934592, timedelta(minutes=210.5))
    assert approved.published_at == utc(2026, 12, 9, 15, 10)
    assert (approved.protocol, approved.seeders, approved.leechers) == (
        DownloadProtocol.TORRENT,
        42,
        3,
    )
    assert approved.quality is not None
    assert approved.quality.name == "WEBDL-1080p"
    assert [language.name for language in approved.languages] == ["German", "English"]
    assert (approved.custom_formats, approved.custom_format_score) == (("German DL",), 100)
    assert (approved.approved, approved.rejected, approved.rejections) == (True, False, ())
    assert (approved.download_allowed, approved.movie_id, approved.release_group) == (
        True,
        14,
        "GROUP",
    )
    assert (approved.season_number, approved.episode_numbers, approved.full_season) == (
        None,
        (),
        False,
    )

    assert (rejected.approved, rejected.rejected, rejected.temporarily_rejected) == (
        False,
        True,
        False,
    )
    assert rejected.rejections == (
        "Remux-2160p is not wanted in profile",
        "Wanted language German not found",
    )
    assert rejected.quality is not None
    assert (rejected.quality.modifier, rejected.quality.resolution) == ("remux", 2160)
    assert (rejected.protocol, rejected.seeders) == (DownloadProtocol.USENET, None)
    assert rejected.download_allowed

    assert (unmapped.movie_id, unmapped.temporarily_rejected) == (None, True)
    assert (unmapped.rejections, unmapped.download_allowed) == (("Unknown Movie",), False)

    # Download links and magnet links carry passkeys.
    shown = "".join(hit.model_dump_json() for hit in hits)
    assert "not-for-filmarr" not in shown
    assert "magnet" not in shown


async def test_grabbing_a_hit_also_a_rejected_one(api: FakeArr, radarr: Radarr) -> None:
    api.on("POST", "/release", {"guid": "usenet-6f1e2d3c", "indexerId": 5})

    await radarr.grab("usenet-6f1e2d3c", 5)
    assert api.body() == {"guid": "usenet-6f1e2d3c", "indexerId": 5}
    assert api.read_timeout() == 120.0

    await radarr.grab("usenet-6f1e2d3c", 5, download_client_id=2, movie_id=14)
    assert api.body() == {
        "guid": "usenet-6f1e2d3c",
        "indexerId": 5,
        "downloadClientId": 2,
        "movieId": 14,
    }


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (404, "Couldn't find requested release in cache, try searching again"),
        (409, "Getting release from indexer failed"),
    ],
)
async def test_a_grab_that_radarr_refuses_says_why(
    api: FakeArr, radarr: Radarr, status: int, said: str
) -> None:
    api.on("POST", "/release", {"message": said}, status=status)

    with pytest.raises(IntegrationResponseError) as error:
        await radarr.grab("usenet-6f1e2d3c", 5)

    assert error.value.status_code == status
    assert str(error.value) == f"Radarr 4K: {said} (HTTP {status})"


# -------------------------------------------------------------------------- manual import


async def test_what_a_download_holds_for_a_manual_import(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/manualimport", "manualimport")

    film, sample = await radarr.import_candidates(NZO_A)

    assert api.query() == {"downloadId": NZO_A, "filterExistingFiles": "false"}
    assert (film.id, film.name, film.relative_path) == (77, "dlf-1080p", "dlf-1080p.mkv")
    assert film.path == f"/data/usenet/movies/{STUCK}/dlf-1080p.mkv"
    assert (film.folder_name, film.size_bytes, film.download_id) == (STUCK, 12884901888, NZO_A)
    assert film.quality is not None
    assert film.quality.name == "Bluray-1080p"
    assert (film.languages, film.release_group) == ((Language(id=4, name="German"),), "OTHER")
    assert film.rejections == (Rejection(reason=NOT_AN_UPGRADE, permanent=True),)
    assert film.movie is not None
    assert (film.movie.id, film.movie.title) == (15, "Die letzte Fähre")
    assert (film.series, film.episodes, film.season_number) == (None, (), None)

    assert sample.movie is None
    assert sample.rejections == (
        Rejection(reason="Sample", permanent=True),
        Rejection(reason="Waiting for the file to be unpacked", permanent=False),
    )


async def test_a_manual_import_with_the_chosen_mapping(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/manualimport", "manualimport")
    api.serve("POST", "/command", "command_import")
    film, sample = await radarr.import_candidates(NZO_A)

    command = await radarr.manual_import(
        [film.choose(), sample.choose(movie_id=15)], mode=ImportMode.MOVE
    )

    assert (command.id, command.name) == (9002, "ManualImport")
    assert api.body() == {
        "name": "ManualImport",
        "importMode": "move",
        "files": [
            {
                "path": f"/data/usenet/movies/{STUCK}/dlf-1080p.mkv",
                "folderName": STUCK,
                "movieId": 15,
                "releaseGroup": "OTHER",
                "quality": {
                    "quality": {
                        "id": 7,
                        "name": "Bluray-1080p",
                        "source": "bluray",
                        "resolution": 1080,
                    },
                    "revision": {"version": 1, "real": 0, "isRepack": False},
                },
                "languages": [{"id": 4, "name": "German"}],
                "indexerFlags": 0,
                "downloadId": NZO_A,
            },
            {
                "path": f"/data/usenet/movies/{STUCK}/sample.mkv",
                "folderName": STUCK,
                "movieId": 15,
                "quality": {
                    "quality": {"id": 0, "name": "Unknown", "source": "unknown"},
                    "revision": {"version": 1, "real": 0, "isRepack": False},
                },
                "languages": [],
                "indexerFlags": 0,
                "downloadId": NZO_A,
            },
        ],
    }

    await radarr.manual_import([film.choose()])
    assert api.body()["importMode"] == "auto"


async def test_a_manual_import_needs_files_and_a_film(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/manualimport", "manualimport")
    _, sample = await radarr.import_candidates(NZO_A)
    asked = len(api.requests)

    with pytest.raises(ValueError, match="at least one file"):
        await radarr.manual_import([])
    with pytest.raises(ValueError, match="no film chosen"):
        await radarr.manual_import([sample.choose()])

    assert len(api.requests) == asked


# ------------------------------------------------------------------------------ blocklist


async def test_the_blocklist(api: FakeArr, radarr: Radarr) -> None:
    api.serve("GET", "/blocklist", "blocklist")
    api.on("DELETE", "/blocklist/bulk")

    page = await radarr.blocklist()
    (entry,) = page.items

    assert api.query() == {
        "page": "1",
        "pageSize": "50",
        "sortKey": "date",
        "sortDirection": "descending",
    }
    assert (entry.id, entry.movie_id, entry.protocol) == (12, 15, DownloadProtocol.USENET)
    assert entry.source_title == "Die.letzte.Faehre.2025.German.1080p.WEB.h264-BAD"
    assert entry.date == utc(2026, 12, 9, 20, 10, 1)
    assert (entry.indexer, entry.message) == (
        "Usenet Indexer (Prowlarr)",
        "Unpacking failed, write error or disk is full?",
    )
    assert (entry.series_id, entry.episode_ids) == (None, ())

    await radarr.remove_from_blocklist([12, 13])
    assert (api.last.method, api.body()) == ("DELETE", {"ids": [12, 13]})

    asked = len(api.requests)
    await radarr.remove_from_blocklist([])
    assert len(api.requests) == asked


# --------------------------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("status", "expected", "message"),
    [
        (500, IntegrationUnavailableError, "Radarr 4K: server error (HTTP 500)"),
        (429, IntegrationRateLimitError, None),
        (403, IntegrationAuthError, "Radarr 4K: access denied (HTTP 403)"),
        (400, IntegrationResponseError, "Radarr 4K: unexpected HTTP 400"),
    ],
)
async def test_errors_of_the_service_are_translated(
    api: FakeArr,
    radarr: Radarr,
    status: int,
    expected: type[IntegrationError],
    message: str | None,
) -> None:
    api.on("GET", "/queue", status=status)

    with pytest.raises(expected) as error:
        await radarr.queue()

    assert error.value.status_code == status
    if message is not None:
        assert str(error.value) == message


@pytest.mark.parametrize(
    ("path", "answer", "what"),
    [
        ("/queue", [], "queue"),
        ("/queue", {"records": "none"}, "queue"),
        ("/queue", {"records": [{"title": "no number"}]}, "queue"),
        ("/queue", {"records": ["not an object"]}, "queue"),
        ("/history", {"records": [{"id": 1, "eventType": "grabbed"}]}, "history"),
        ("/blocklist", {"page": 1}, "blocklist"),
    ],
)
async def test_an_answer_of_the_wrong_shape_is_an_error(
    api: FakeArr, radarr: Radarr, path: str, answer: object, what: str
) -> None:
    api.on("GET", path, answer)
    calls: dict[str, Callable[[], Awaitable[object]]] = {
        "/queue": radarr.queue,
        "/history": radarr.history,
        "/blocklist": radarr.blocklist,
    }

    with pytest.raises(IntegrationResponseError) as error:
        await calls[path]()

    assert str(error.value) == f"Radarr 4K: unexpected answer ({what})"


async def test_lists_and_commands_of_the_wrong_shape(api: FakeArr, radarr: Radarr) -> None:
    api.on("GET", "/movie", {"records": []})
    api.on("GET", "/movie/14", [])
    api.on("GET", "/release", [{"title": "no guid"}])
    api.on("POST", "/command", {"id": 1, "name": "MoviesSearch"})
    api.on("GET", "/health", lambda request: httpx.Response(200, text="<html>"))

    with pytest.raises(IntegrationResponseError, match=r"unexpected answer \(movies\)"):
        await radarr.movies()
    with pytest.raises(IntegrationResponseError, match=r"unexpected answer \(movie\)"):
        await radarr.movie(14)
    with pytest.raises(IntegrationResponseError, match=r"unexpected answer \(releases\)"):
        await radarr.releases(14)
    with pytest.raises(IntegrationResponseError, match=r"unexpected answer \(command\)"):
        await radarr.search_movies([14])
    with pytest.raises(IntegrationResponseError, match="response is not valid JSON"):
        await radarr.health()


async def test_rejected_input_comes_back_in_the_words_of_radarr(
    api: FakeArr, radarr: Radarr
) -> None:
    rejected = [
        {"propertyName": "MovieIds", "errorMessage": "'Movie Ids' must not be empty."},
        {"propertyName": "Name", "errorMessage": "Unknown command"},
    ]
    api.on("POST", "/command", rejected, status=400)

    with pytest.raises(IntegrationResponseError) as error:
        await radarr.search_missing()

    assert error.value.status_code == 400
    assert str(error.value) == (
        "Radarr 4K: 'Movie Ids' must not be empty.; Unknown command (HTTP 400)"
    )


async def test_a_refusal_never_shows_the_key(api: FakeArr) -> None:
    api.on(
        "POST", "/release", {"message": f"Bad request: /api/v3/release?apikey={KEY}"}, status=400
    )

    # The registry announces the key to the log filter, which also masks error texts.
    async with build_adapter(connection(KIND), transport=api.transport) as adapter:
        assert isinstance(adapter, Radarr)
        with pytest.raises(IntegrationResponseError) as error:
            await adapter.grab("usenet-6f1e2d3c", 5)

    assert KEY not in str(error.value)
    assert str(error.value).startswith("Radarr 4K: Bad request: /api/v3/release?apikey=")
    assert KEY not in repr(adapter.config)
