"""Looking up, adding, changing and removing titles in Radarr and Sonarr."""

import inspect
from collections.abc import AsyncIterator

import pytest

from filmarr.integrations.base import IntegrationResponseError, ServiceKind
from filmarr.integrations.managers import radarr as radarr_module
from filmarr.integrations.managers import sonarr as sonarr_module
from filmarr.integrations.managers.base import (
    MovieStatus,
    SeriesMonitor,
    SeriesStatus,
    SeriesType,
)
from filmarr.integrations.managers.radarr import Radarr
from filmarr.integrations.managers.sonarr import Sonarr
from tests.integrations.managers.support import FakeArr, connection, fixture, utc

MOVIES = "/data/media/movies"
SHOWS = "/data/media/tv/"


@pytest.fixture
def radarr_api() -> FakeArr:
    return FakeArr(ServiceKind.RADARR)


@pytest.fixture
async def radarr(radarr_api: FakeArr) -> AsyncIterator[Radarr]:
    config = connection(ServiceKind.RADARR)
    async with radarr_module.build(config, transport=radarr_api.transport) as adapter:
        yield adapter


@pytest.fixture
def sonarr_api() -> FakeArr:
    return FakeArr(ServiceKind.SONARR)


@pytest.fixture
async def sonarr(sonarr_api: FakeArr) -> AsyncIterator[Sonarr]:
    config = connection(ServiceKind.SONARR)
    async with sonarr_module.build(config, transport=sonarr_api.transport) as adapter:
        yield adapter


# ---------------------------------------------------------------------------------- films


async def test_looking_up_a_film(radarr_api: FakeArr, radarr: Radarr) -> None:
    radarr_api.serve("GET", "/movie/lookup", "movie_lookup")

    new, known = await radarr.lookup("tmdb:900010")

    assert radarr_api.query() == {"term": "tmdb:900010"}
    # Radarr asks its metadata server, which can take a moment.
    assert radarr_api.read_timeout() == 120.0
    assert (new.id, new.tmdb_id, new.imdb_id) == (None, 900010, "tt9000100")
    assert (new.title, new.year, new.status) == ("Mitternachtszug", 2027, MovieStatus.ANNOUNCED)
    assert (new.monitored, new.has_file, new.path, new.added_at) == (False, False, None, None)
    assert (new.quality_profile_id, new.in_cinemas) == (None, utc(2027, 1, 21))
    assert new.poster_url == "https://image.tmdb.org/t/p/original/poster-900010.jpg"
    # A hit with a number is in the library already.
    assert (known.id, known.title) == (14, "Nordlicht")


async def test_adding_a_film(radarr_api: FakeArr, radarr: Radarr) -> None:
    radarr_api.on("POST", "/movie", fixture(ServiceKind.RADARR, "movie_added"), status=201)

    movie = await radarr.add_movie(
        900010, quality_profile_id=4, root_folder_path=MOVIES, search=True, tags=[1]
    )

    assert radarr_api.body() == {
        "tmdbId": 900010,
        "qualityProfileId": 4,
        "rootFolderPath": MOVIES,
        "monitored": True,
        "minimumAvailability": "released",
        "tags": [1],
        "addOptions": {"monitor": "movieOnly", "searchForMovie": True},
    }
    assert (movie.id, movie.title, movie.monitored) == (17, "Mitternachtszug", True)
    assert (movie.path, movie.tags) == ("/data/media/movies/Mitternachtszug (2027)", (1,))

    await radarr.add_movie(
        900010,
        quality_profile_id=4,
        root_folder_path=MOVIES,
        monitored=False,
        minimum_availability=MovieStatus.IN_CINEMAS,
    )
    body = radarr_api.body()
    assert (body["monitored"], body["minimumAvailability"], body["tags"]) == (
        False,
        "inCinemas",
        [],
    )
    # Nothing is searched unless it is asked for.
    assert body["addOptions"] == {"monitor": "none", "searchForMovie": False}


async def test_a_film_that_is_there_already_is_refused_in_the_words_of_radarr(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    refused = [
        {
            "propertyName": "TmdbId",
            "errorMessage": "This movie has already been added",
            "attemptedValue": 900001,
            "severity": "error",
            "errorCode": "MovieExistsValidator",
        }
    ]
    radarr_api.on("POST", "/movie", refused, status=400)

    with pytest.raises(IntegrationResponseError) as error:
        await radarr.add_movie(900001, quality_profile_id=4, root_folder_path=MOVIES)

    assert error.value.status_code == 400
    assert str(error.value) == "Radarr 4K: This movie has already been added (HTTP 400)"


async def test_monitoring_films(radarr_api: FakeArr, radarr: Radarr) -> None:
    radarr_api.on("PUT", "/movie/editor", [], status=202)

    await radarr.set_monitored([14, 15], monitored=False)

    assert radarr_api.last.method == "PUT"
    assert radarr_api.body() == {"movieIds": [14, 15], "monitored": False}
    with pytest.raises(ValueError, match="at least one film"):
        await radarr.set_monitored([], monitored=True)
    assert len(radarr_api.requests) == 1


async def test_removing_a_film_says_what_happens_to_the_files(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    radarr_api.on("DELETE", "/movie/14")

    await radarr.delete_movie(14, delete_files=False)
    assert (radarr_api.last.method, radarr_api.last.url.path) == (
        "DELETE",
        "/radarr/api/v3/movie/14",
    )
    assert radarr_api.query() == {"deleteFiles": "false", "addImportExclusion": "false"}

    await radarr.delete_movie(14, delete_files=True, add_exclusion=True)
    assert radarr_api.query() == {"deleteFiles": "true", "addImportExclusion": "true"}


def test_deleting_files_is_never_a_default() -> None:
    for method in (Radarr.delete_movie, Sonarr.delete_series):
        switch = inspect.signature(method).parameters["delete_files"]

        assert switch.kind is inspect.Parameter.KEYWORD_ONLY
        assert switch.default is inspect.Parameter.empty


# --------------------------------------------------------------------------------- series


async def test_looking_up_a_series(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    sonarr_api.serve("GET", "/series/lookup", "series_lookup")

    other, new, known = await sonarr.lookup("Nachtschicht")

    assert sonarr_api.query() == {"term": "Nachtschicht"}
    assert sonarr_api.read_timeout() == 120.0
    assert (other.title, other.tvdb_id, other.tmdb_id, other.imdb_id) == (
        "Nachtschicht (US)",
        420011,
        None,
        None,
    )
    assert (new.id, new.tvdb_id, new.tmdb_id, new.title) == (None, 420010, 230010, "Nachtschicht")
    assert (new.status, new.series_type, new.year) == (
        SeriesStatus.UPCOMING,
        SeriesType.STANDARD,
        2027,
    )
    assert (new.added_at, new.path) == (None, None)
    assert new.poster_url == "https://artworks.thetvdb.com/banners/posters/420010-1.jpg"
    assert [season.season_number for season in new.seasons] == [1]
    assert (known.id, known.title) == (5, "Polarnacht")


async def test_adding_a_series(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    sonarr_api.serve("GET", "/series/lookup", "series_lookup")
    sonarr_api.on("POST", "/series", fixture(ServiceKind.SONARR, "series_added"), status=201)

    series = await sonarr.add_series(
        420010,
        quality_profile_id=4,
        root_folder_path=SHOWS,
        monitor=SeriesMonitor.FUTURE,
        search=True,
        tags=[1],
    )

    # Sonarr wants a title, so the adapter looks the series up first.
    lookup, _ = sonarr_api.requests
    assert lookup.url.params["term"] == "tvdb:420010"
    assert sonarr_api.body() == {
        "tvdbId": 420010,
        "title": "Nachtschicht",
        "qualityProfileId": 4,
        "rootFolderPath": SHOWS,
        "monitored": True,
        "seasonFolder": True,
        "seriesType": "standard",
        "tags": [1],
        "addOptions": {
            "monitor": "future",
            "searchForMissingEpisodes": True,
            "searchForCutoffUnmetEpisodes": False,
        },
    }
    assert (series.id, series.title, series.tvdb_id) == (7, "Nachtschicht", 420010)
    assert (series.monitored, series.path) == (True, "/data/media/tv/Nachtschicht")

    await sonarr.add_series(
        420010,
        quality_profile_id=4,
        root_folder_path=SHOWS,
        monitored=False,
        monitor=SeriesMonitor.NONE,
        series_type=SeriesType.ANIME,
        season_folder=False,
    )
    body = sonarr_api.body()
    assert (body["monitored"], body["seriesType"], body["seasonFolder"]) == (False, "anime", False)
    assert body["addOptions"]["monitor"] == "none"
    assert body["addOptions"]["searchForMissingEpisodes"] is False


async def test_a_series_nobody_knows_is_not_added(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    sonarr_api.serve("GET", "/series/lookup", "series_lookup")

    with pytest.raises(IntegrationResponseError) as error:
        await sonarr.add_series(420099, quality_profile_id=4, root_folder_path=SHOWS)

    assert error.value.status_code == 404
    assert str(error.value) == "Sonarr: no series with the TVDB number 420099 found"
    assert [request.method for request in sonarr_api.requests] == ["GET"]


async def test_monitoring_series(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    sonarr_api.on("PUT", "/series/editor", [], status=202)

    await sonarr.set_monitored([5], monitored=True)

    assert sonarr_api.body() == {"seriesIds": [5], "monitored": True}
    with pytest.raises(ValueError, match="at least one series"):
        await sonarr.set_monitored([], monitored=True)
    assert len(sonarr_api.requests) == 1


async def test_monitoring_one_season(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    original = fixture(ServiceKind.SONARR, "series_single")
    sonarr_api.serve("GET", "/series/5", "series_single")
    sonarr_api.on("PUT", "/series/5", original, status=202)

    await sonarr.set_season_monitored(5, 1, monitored=False)

    sent = sonarr_api.body()
    assert [request.method for request in sonarr_api.requests] == ["GET", "PUT"]
    assert [(season["seasonNumber"], season["monitored"]) for season in sent["seasons"]] == [
        (0, False),
        (1, False),
        (2, True),
    ]
    # Everything else goes back the way it came, as Sonarr's own interface does it.
    assert sent["seasons"][1] == {**original["seasons"][1], "monitored": False}
    assert sent["seasons"][2] == original["seasons"][2]
    assert {key: sent[key] for key in sent if key != "seasons"} == {
        key: original[key] for key in original if key != "seasons"
    }


async def test_a_season_the_series_does_not_have(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    sonarr_api.serve("GET", "/series/5", "series_single")
    sonarr_api.on("GET", "/series/6", [])

    with pytest.raises(IntegrationResponseError) as error:
        await sonarr.set_season_monitored(5, 9, monitored=True)
    with pytest.raises(IntegrationResponseError, match=r"unexpected answer \(series\)"):
        await sonarr.set_season_monitored(6, 1, monitored=True)

    assert (error.value.status_code, str(error.value)) == (
        404,
        "Sonarr: the series has no season 9",
    )
    assert [request.method for request in sonarr_api.requests] == ["GET", "GET"]


async def test_removing_a_series_says_what_happens_to_the_files(
    sonarr_api: FakeArr, sonarr: Sonarr
) -> None:
    sonarr_api.on("DELETE", "/series/5")

    await sonarr.delete_series(5, delete_files=False)
    assert (sonarr_api.last.method, sonarr_api.last.url.path) == ("DELETE", "/api/v3/series/5")
    assert sonarr_api.query() == {"deleteFiles": "false", "addImportListExclusion": "false"}

    await sonarr.delete_series(5, delete_files=True, add_exclusion=True)
    assert sonarr_api.query() == {"deleteFiles": "true", "addImportListExclusion": "true"}


async def test_the_files_of_a_series_come_with_their_season(
    sonarr_api: FakeArr, sonarr: Sonarr
) -> None:
    sonarr_api.serve("GET", "/episodefile", "episodefile")

    files = await sonarr.episode_files(5)

    assert sonarr_api.query() == {"seriesId": "5"}
    assert [(file.id, file.season_number, file.series_id) for file in files] == [
        (201, 1, 5),
        (202, 1, 5),
        (301, 2, 5),
    ]
    assert files[1].size_bytes == 4 * 1024**3
    assert files[1].relative_path == "Season 01/Polarnacht - S01E02-E03 - Schnee WEBDL-1080p.mkv"
    assert files[0].quality is not None and files[0].quality.name == "WEBDL-1080p"


async def test_deleting_episode_files_names_each_file(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    sonarr_api.on("DELETE", "/episodefile/bulk")

    await sonarr.delete_episode_files([201, 202])

    assert (sonarr_api.last.method, sonarr_api.last.url.path) == (
        "DELETE",
        "/api/v3/episodefile/bulk",
    )
    assert sonarr_api.body() == {"episodeFileIds": [201, 202]}
    with pytest.raises(ValueError, match="at least one file"):
        await sonarr.delete_episode_files([])
    assert len(sonarr_api.requests) == 1
