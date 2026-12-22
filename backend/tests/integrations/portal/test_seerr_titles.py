"""Seerr: searching for films and series and reading their details."""

from datetime import date, timedelta

import pytest

from filmarr.integrations.base import IntegrationUnavailableError
from filmarr.integrations.portal.base import MediaStatus, RequestStatus, TitleKind
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused

POSTERS = "https://image.tmdb.org/t/p/w600_and_h900_bestv2"


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/search", fixture("search"), params={"query", "page", "language"})
    fake.on("GET", "/movie/438631", fixture("movie"), params={"language"})
    fake.on("GET", "/movie/841", fixture("movie_unknown_to_seerr"), params={"language"})
    fake.on("GET", "/tv/95396", fixture("tv"), params={"language"})
    return fake


# -------------------------------------------------------------------------------- search


async def test_search_finds_films_and_series_and_leaves_the_rest_out(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        page = await portal.search("dune")

    # Seerr also found a person and a collection; they still count in its total.
    assert [(hit.kind, hit.tmdb_id, hit.title) for hit in page.items] == [
        (TitleKind.MOVIE, 438631, "Dune"),
        (TitleKind.MOVIE, 693134, "Dune: Part Two"),
        (TitleKind.MOVIE, 841, "Der Wüstenplanet"),
        (TitleKind.SERIES, 90228, "Dune: Prophecy"),
        (TitleKind.MOVIE, 990002, "Dune Messiah"),
    ]
    assert (page.total, page.page, page.pages, page.page_size) == (47, 1, 3, 20)


async def test_a_hit_says_what_it_is_and_whether_it_is_there(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        there, asked_for, unknown, series, undated = (await portal.search("dune")).items

    assert there.original_title == "Dune"
    assert (there.year, there.release_date) == (2021, date(2021, 9, 15))
    assert there.overview == "Paul Atreides reist auf den Wüstenplaneten Arrakis."
    assert there.poster_url == f"{POSTERS}/dune0000000000000000000001.jpg"
    assert there.original_language == "en"
    assert there.status() is MediaStatus.AVAILABLE
    assert there.status().in_library and not there.status().requested
    assert there.status(is_4k=True) is MediaStatus.PROCESSING
    assert there.media is not None
    assert there.media.standard.jellyfin_media_id == "c3d4e5f6071829304a5b6c7d8e9f0a1b"

    assert asked_for.status() is MediaStatus.PENDING
    assert asked_for.status().requested and not asked_for.status().in_library

    # Nobody has asked for it and it is not there: Seerr keeps nothing about it.
    assert unknown.media is None
    assert unknown.status() is MediaStatus.UNKNOWN
    assert (unknown.title, unknown.original_title) == ("Der Wüstenplanet", "Dune")
    assert (unknown.poster_url, unknown.overview) == (None, "")

    assert (series.title, series.year) == ("Dune: Prophecy", 2024)
    assert series.release_date == date(2024, 11, 17)

    assert (undated.year, undated.release_date) == (None, None)


async def test_the_search_text_is_percent_encoded_completely(seerr: FakeSeerr) -> None:
    """Seerr refuses ``+`` for a space and every reserved character that is not encoded.
    The fake does the same, so a wrong encoding would fail here twice."""
    async with seerr.portal() as portal:
        page = await portal.search("  Don't Look Up!  (500) a+b & c/d = é  ")

    assert page.items
    assert seerr.calls[0].target == (
        "/api/v1/search?query=Don%27t%20Look%20Up%21%20%28500%29%20a%2Bb%20%26%20c%2Fd%20%3D"
        "%20%C3%A9&page=1&language=de"
    )
    assert "+" not in seerr.calls[0].target
    assert seerr.calls[0].query["query"] == "Don't Look Up! (500) a+b & c/d = é"


async def test_search_in_another_language_and_on_another_page(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.search("dune", language="en", page=3)
        await portal.search("dune", page=0)

    assert seerr.asked == [
        "GET /search?query=dune&page=3&language=en",
        "GET /search?query=dune&page=1&language=de",
    ]


async def test_searching_for_nothing_asks_nothing(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        page = await portal.search("   ")

    assert (page.items, page.total, page.pages) == ((), 0, 0)
    assert seerr.asked == []


# --------------------------------------------------------------------------------- film


async def test_details_of_a_film(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        film = await portal.get_movie(438631)

    assert film.kind is TitleKind.MOVIE
    assert (film.tmdb_id, film.imdb_id, film.tvdb_id) == (438631, "tt1160419", None)
    assert (film.title, film.original_title, film.year) == ("Dune", "Dune", 2021)
    assert film.release_date == date(2021, 9, 15)
    assert film.runtime == timedelta(minutes=155)
    assert film.genres == ("Science Fiction", "Abenteuer")
    assert film.release_status == "Released"
    assert film.poster_url == f"{POSTERS}/dune0000000000000000000001.jpg"
    assert film.status() is MediaStatus.AVAILABLE
    assert film.status(is_4k=True) is MediaStatus.PROCESSING
    assert seerr.asked == ["GET /movie/438631?language=de"]


async def test_details_carry_every_request_for_the_title(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        film = await portal.get_movie(438631, language="en")

    assert [(request.id, request.status, request.is_4k) for request in film.requests] == [
        (38, RequestStatus.COMPLETED, False),
        (42, RequestStatus.FAILED, True),
    ]
    # Seerr nests the requests in the title without repeating the title in them.
    assert all(request.media == film.media for request in film.requests)
    assert all(request.tmdb_id == 438631 for request in film.requests)
    assert film.requests[1].state.status is MediaStatus.PROCESSING
    assert seerr.asked == ["GET /movie/438631?language=en"]


async def test_details_of_a_film_seerr_keeps_nothing_about(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        film = await portal.get_movie(841)

    assert film.media is None
    assert film.requests == ()
    assert film.status() is MediaStatus.UNKNOWN
    assert (film.title, film.original_title, film.imdb_id) == (
        "Der Wüstenplanet",
        "Dune",
        "tt0087182",
    )
    assert film.runtime is None
    assert film.poster_url is None


async def test_a_film_tmdb_does_not_know_looks_like_tmdb_being_down(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/movie/1", refused(500, "Unable to retrieve movie."))

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationUnavailableError) as error:
            await portal.get_movie(1)

    assert str(error.value) == "Seerr: server error (HTTP 500): Unable to retrieve movie."


# ------------------------------------------------------------------------------- series


async def test_details_of_a_series(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        series = await portal.get_series(95396)

    assert series.kind is TitleKind.SERIES
    assert (series.tmdb_id, series.tvdb_id, series.imdb_id) == (95396, 371980, "tt11280740")
    assert (series.title, series.year) == ("Severance", 2022)
    assert (series.release_date, series.last_air_date) == (date(2022, 2, 17), date(2025, 3, 20))
    # TMDB lists run times of 0 for some series; the first real one counts.
    assert series.runtime == timedelta(minutes=50)
    assert series.genres == ("Drama", "Mystery")
    assert series.release_status == "Returning Series"
    assert (series.season_count, series.episode_count) == (2, 19)
    assert series.status() is MediaStatus.PARTIALLY_AVAILABLE
    assert seerr.asked == ["GET /tv/95396?language=de"]


async def test_the_seasons_of_a_series_with_their_state(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        series = await portal.get_series(95396)

    assert [
        (season.season_number, season.name, season.episode_count, season.status)
        for season in series.seasons
    ] == [
        (0, "Extras", 3, MediaStatus.UNKNOWN),
        (1, "Staffel 1", 9, MediaStatus.AVAILABLE),
        (2, "Staffel 2", 10, MediaStatus.PROCESSING),
    ]
    assert [season.air_date for season in series.seasons] == [
        None,
        date(2022, 2, 17),
        date(2025, 1, 16),
    ]
    assert series.seasons[1].poster_url == f"{POSTERS}/severance00000000000000001.jpg"
    assert {season.status_4k for season in series.seasons} == {MediaStatus.UNKNOWN}

    (request,) = series.requests
    assert (request.id, request.kind, request.status) == (
        43,
        TitleKind.SERIES,
        RequestStatus.APPROVED,
    )
    assert [season.season_number for season in request.seasons] == [1, 2]
    assert request.media.tvdb_id == 371980
