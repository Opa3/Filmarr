"""The Jellyfin adapter against a Jellyfin played by ``fake_jellyfin.py``."""

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationRateLimitError,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
)
from filmarr.integrations.mediaserver import jellyfin
from filmarr.integrations.mediaserver.base import (
    MAX_PAGE_SIZE,
    ActivityEntry,
    ActivityKind,
    LibraryKind,
    MediaEventKind,
    MediaItem,
    MediaKind,
    MediaNotFoundError,
    MediaServer,
    Page,
    PlayMethod,
    ScanResult,
    WatchState,
    collect_pages,
)
from filmarr.integrations.mediaserver.jellyfin import Jellyfin, _remote
from filmarr.integrations.registry import adapter_available, build_adapter
from filmarr.logging import redact
from tests.integrations.mediaserver.fake_jellyfin import (
    API_KEY,
    EPISODE_DARK_S01E01,
    EPISODE_SEVERANCE_S01E01,
    EPISODE_SEVERANCE_S01E02,
    EPISODE_SEVERANCE_S01E03,
    EPISODE_SEVERANCE_S02E01,
    EPISODE_SEVERANCE_SPECIAL,
    LIBRARY_MIXED,
    LIBRARY_MOVIES,
    LIBRARY_MUSIC,
    LIBRARY_PODCASTS,
    LIBRARY_SERIES,
    MOVIE_DAS_BOOT,
    MOVIE_DUNE,
    MOVIE_DUNE_2,
    MOVIE_DUNE_2_COPY,
    MOVIE_HOLIDAY,
    MOVIE_OPPENHEIMER,
    SERIES_DARK,
    SERIES_SEVERANCE,
    SERVER_ID,
    UNKNOWN_ID,
    USER_FORMER,
    USER_JONAS,
    USER_MARA,
    USER_NEW,
    FakeJellyfin,
    load,
)

WEB = "https://jellyfin.example.test/web/#/details"


def config(**values: object) -> ConnectionConfig:
    defaults: dict[str, object] = {
        "id": 4,
        "kind": ServiceKind.JELLYFIN,
        "name": "Jellyfin",
        "base_url": "http://jellyfin:8096",
        "api_key": SecretStr(API_KEY),
        "public_url": "https://jellyfin.example.test",
    }
    return ConnectionConfig(**{**defaults, **values})  # type: ignore[arg-type]


@pytest.fixture
def fake() -> FakeJellyfin:
    return FakeJellyfin()


@pytest.fixture
async def server(fake: FakeJellyfin) -> AsyncIterator[Jellyfin]:
    async with jellyfin.build(config(), transport=httpx.MockTransport(fake)) as adapter:
        yield adapter


def ids(items: Page[MediaItem] | list[MediaItem]) -> list[str]:
    return [item.id for item in (items.items if isinstance(items, Page) else items)]


# ---------------------------------------------------------------------------- the contract


async def test_the_registry_builds_the_adapter(fake: FakeJellyfin) -> None:
    assert adapter_available(ServiceKind.JELLYFIN)

    async with build_adapter(config(), httpx.MockTransport(fake)) as adapter:
        assert isinstance(adapter, Jellyfin)
        assert adapter.kind is ServiceKind.JELLYFIN
        assert (await adapter.status()).ok


async def test_the_adapter_offers_the_interface_of_a_media_server(fake: FakeJellyfin) -> None:
    # The assignment is the test: mypy checks that ``Jellyfin`` has every method of the interface.
    server: MediaServer = jellyfin.build(config(), transport=httpx.MockTransport(fake))

    async with server:
        assert (await server.status()).server_id == SERVER_ID


async def test_the_key_travels_in_the_header_and_never_in_an_address(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    await server.status()
    await server.list_items(MediaKind.MOVIE)
    await server.watch_state(USER_MARA, SERIES_SEVERANCE)
    await server.scan(LIBRARY_MOVIES)

    assert len(fake.requests) == 5
    for request in fake.requests:
        assert request.headers["authorization"] == f'MediaBrowser Token="{API_KEY}"'
        assert API_KEY not in str(request.url)
        assert "x-emby-token" not in request.headers


async def test_a_key_with_other_characters_is_encoded_for_the_header() -> None:
    fake = FakeJellyfin(api_key="odd%20key%2B%2F%3D%22x%22-%C3%A4")
    odd = config(api_key=SecretStr('  odd key+/="x"-ä\n'))

    async with jellyfin.build(odd, transport=httpx.MockTransport(fake)) as server:
        assert (await server.status()).ok


def test_the_key_is_masked_in_logs() -> None:
    jellyfin.build(config(api_key=SecretStr("  jellyfin-key-of-this-test  ")))
    jellyfin.build(config(api_key=SecretStr("jellyfin key/of this test")))

    assert redact("sent jellyfin-key-of-this-test to Jellyfin") == "sent *** to Jellyfin"
    # As it was entered and as it travels in the header.
    assert redact("jellyfin key/of this test") == "***"
    assert redact('Token="jellyfin%20key%2Fof%20this%20test"') == 'Token="***"'


# ---------------------------------------------------------------------------------- status


async def test_status_tells_version_name_and_id_of_the_server(server: Jellyfin) -> None:
    status = await server.status()

    assert status.model_dump() == {
        "ok": True,
        "version": "12.4.0",
        "instance_name": "Wohnzimmer",
        "message": "",
        "server_id": SERVER_ID,
        "auth_failed": False,
    }


async def test_status_reports_a_wrong_or_missing_key_instead_of_raising(
    fake: FakeJellyfin,
) -> None:
    wrong = config(api_key=SecretStr("wrong-key-0123456789"))
    async with jellyfin.build(wrong, transport=httpx.MockTransport(fake)) as server:
        refused = await server.status()
    sent = len(fake.requests)
    async with jellyfin.build(config(api_key=None), transport=httpx.MockTransport(fake)) as server:
        missing = await server.status()

    assert (refused.ok, refused.message) == (False, "Jellyfin: access denied (HTTP 401)")
    assert (missing.ok, missing.message) == (False, "Jellyfin: no API key set")
    assert len(fake.requests) == sent, "without a key nothing is sent at all"
    assert refused.version is None
    assert refused.server_id is None


async def test_status_reports_a_server_that_is_not_there() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    async with jellyfin.build(config(), transport=httpx.MockTransport(down)) as server:
        unreachable = await server.status()
    async with jellyfin.build(config(), transport=httpx.MockTransport(slow)) as server:
        timed_out = await server.status()

    assert (unreachable.ok, unreachable.message) == (False, "Jellyfin: not reachable")
    assert (timed_out.ok, timed_out.message) == (False, "Jellyfin: request timed out")


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (
            httpx.Response(200, text="<html>Anmeldung am Proxy</html>"),
            "Jellyfin: response is not valid JSON",
        ),
        (
            httpx.Response(200, json={"ServerName": "Wohnzimmer"}),
            "Jellyfin: unexpected response format (system info)",
        ),
        (httpx.Response(200, json=[]), "Jellyfin: unexpected response format (system info)"),
        (
            httpx.Response(302, headers={"location": "/login"}),
            "Jellyfin: the address redirects (HTTP 302), check the address and the URL base",
        ),
        (httpx.Response(502), "Jellyfin: server error (HTTP 502)"),
    ],
)
async def test_status_reports_an_answer_that_is_not_from_jellyfin(
    fake: FakeJellyfin, server: Jellyfin, answer: httpx.Response, message: str
) -> None:
    fake.overrides["GET", "/System/Info"] = answer

    status = await server.status()

    assert (status.ok, status.message) == (False, message)


async def test_a_jellyfin_below_a_sub_path_is_reached_there() -> None:
    fake = FakeJellyfin(prefix="/jellyfin")
    below = config(base_url="http://proxy.example.test/jellyfin/", public_url=None)

    async with jellyfin.build(below, transport=httpx.MockTransport(fake)) as server:
        status = await server.status()
        films = await server.list_items(MediaKind.MOVIE, limit=1)

    assert status.ok
    assert [request.url.path for request in fake.requests] == [
        "/jellyfin/System/Info",
        "/jellyfin/Items",
    ]
    assert films.items[0].url == (
        f"http://proxy.example.test/jellyfin/web/#/details?id={MOVIE_HOLIDAY}&serverId={SERVER_ID}"
    )


# ------------------------------------------------------------------------------- libraries


async def test_libraries_come_with_their_kind_and_folders(server: Jellyfin) -> None:
    libraries = await server.list_libraries()

    assert [(library.id, library.name, library.kind) for library in libraries] == [
        (LIBRARY_MOVIES, "Filme", LibraryKind.MOVIES),
        (LIBRARY_SERIES, "Serien", LibraryKind.SERIES),
        (LIBRARY_MIXED, "Gemischt", LibraryKind.MIXED),
        (LIBRARY_MUSIC, "Musik", LibraryKind.MUSIC),
        (LIBRARY_PODCASTS, "Podcasts", LibraryKind.UNKNOWN),
    ], "a library without an id can neither be listed nor scanned, so it is left out"
    assert libraries[0].locations == ("/media/filme",)


# ----------------------------------------------------------------------- films and series


async def test_a_film_comes_with_its_ids_times_and_link(server: Jellyfin) -> None:
    page = await server.list_items(MediaKind.MOVIE)

    film = next(item for item in page.items if item.id == MOVIE_DUNE_2)
    assert film == MediaItem(
        id=MOVIE_DUNE_2,
        kind=MediaKind.MOVIE,
        name="Dune: Part Two",
        year=2024,
        tmdb_id=693134,
        tvdb_id=None,
        imdb_id="tt15239678",
        added_at=datetime(2025, 11, 2, 18, 4, 11, 836666, tzinfo=UTC),
        runtime=timedelta(hours=2, minutes=45, seconds=48),
        path="/media/filme/Dune - Part Two (2024)/Dune - Part Two (2024).mkv",
        url=f"{WEB}?id={MOVIE_DUNE_2}&serverId={SERVER_ID}",
    )


async def test_sizes_come_only_when_asked_for_and_count_every_version(
    server: Jellyfin, fake: FakeJellyfin
) -> None:
    fake.item(MOVIE_DUNE_2)["MediaSources"] = [
        {"Id": "a", "Size": 40_000_000_000},
        {"Id": "b", "Size": 8_000_000_000},
        {"Id": "b", "Size": 8_000_000_000},
    ]
    fake.item(MOVIE_DAS_BOOT)["MediaSources"] = [{"Id": "c"}]

    plain = await server.list_items(MediaKind.MOVIE)
    sized = await server.list_items(MediaKind.MOVIE, sizes=True)

    assert {item.size_bytes for item in plain.items} == {None}
    sizes = {item.id: item.size_bytes for item in sized.items}
    assert sizes[MOVIE_DUNE_2] == 48_000_000_000
    assert sizes[MOVIE_DAS_BOOT] is None
    assert "MediaSources" not in fake.queries("/Items")[0]["fields"]
    assert "MediaSources" in fake.queries("/Items")[1]["fields"]


async def test_ids_are_read_whatever_letters_jellyfin_kept_for_the_provider(
    server: Jellyfin,
) -> None:
    page = await server.list_items(MediaKind.MOVIE)

    film = next(item for item in page.items if item.id == MOVIE_OPPENHEIMER)
    assert (film.tmdb_id, film.imdb_id) == (872585, "tt15398776")


async def test_an_entry_without_ids_year_or_date_is_still_an_entry(server: Jellyfin) -> None:
    page = await server.list_items(MediaKind.MOVIE)

    film = next(item for item in page.items if item.id == MOVIE_HOLIDAY)
    assert film == MediaItem(
        id=MOVIE_HOLIDAY,
        kind=MediaKind.MOVIE,
        name="Urlaub 2019",
        path="/media/filme/Urlaub 2019.mp4",
        url=f"{WEB}?id={MOVIE_HOLIDAY}&serverId={SERVER_ID}",
    ), 'the year 1 is how Jellyfin writes "never", so there is no time of arrival'


@pytest.mark.parametrize(
    ("providers", "expected"),
    [
        ({"Tmdb": "0", "Tvdb": "-12", "Imdb": "nm0000001"}, (None, None, None)),
        ({"Tmdb": "", "Tvdb": None, "Imdb": ""}, (None, None, None)),
        ({"Tmdb": " 387 ", "Tvdb": 79168, "Imdb": "TT0082096"}, (387, 79168, "tt0082096")),
        ({"Tmdb": "movie/387", "Tvdb": "12.5", "Imdb": "0082096"}, (None, None, None)),
    ],
)
async def test_only_ids_that_can_be_ids_are_taken(
    fake: FakeJellyfin,
    server: Jellyfin,
    providers: dict[str, Any],
    expected: tuple[int | None, int | None, str | None],
) -> None:
    fake.item(MOVIE_DAS_BOOT)["ProviderIds"] = providers

    film = await server.get_item(MOVIE_DAS_BOOT)

    assert film is not None
    assert (film.tmdb_id, film.tvdb_id, film.imdb_id) == expected


async def test_films_are_read_page_by_page_oldest_arrival_first(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    first = await server.list_items(MediaKind.MOVIE, limit=4)
    assert first.next_start == 4
    second = await server.list_items(MediaKind.MOVIE, start=first.next_start, limit=4)

    assert ids(first) == [MOVIE_HOLIDAY, MOVIE_DAS_BOOT, MOVIE_DUNE, MOVIE_DUNE_2]
    assert ids(second) == [MOVIE_OPPENHEIMER, MOVIE_DUNE_2_COPY]
    assert (first.start, first.total) == (0, 6)
    assert (second.start, second.total, second.next_start) == (4, 6, None)
    assert fake.queries("/Items")[1] == {
        "recursive": "true",
        "includeItemTypes": "Movie",
        "isMissing": "false",
        "collapseBoxSetItems": "false",
        "fields": "ProviderIds,DateCreated,Path",
        "enableImages": "false",
        "enableUserData": "false",
        "enableTotalRecordCount": "true",
        "sortBy": "DateCreated,SortName",
        "sortOrder": "Ascending",
        "startIndex": "4",
        "limit": "4",
    }


async def test_films_of_a_collection_are_listed_one_by_one(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    fake.collections = {"Dune Collection": [MOVIE_DUNE, MOVIE_DUNE_2]}

    listed = await server.list_items(MediaKind.MOVIE)
    arrived = await server.recently_added()

    assert {MOVIE_DUNE, MOVIE_DUNE_2} <= set(ids(listed))
    assert {MOVIE_DUNE, MOVIE_DUNE_2} <= {item.id for item in arrived}
    assert all(item.kind is not MediaKind.OTHER for item in (*listed.items, *arrived))


async def test_a_whole_listing_is_collected_page_by_page(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    films = await collect_pages(
        lambda start: server.list_items(MediaKind.MOVIE, start=start, limit=4)
    )
    watched = await collect_pages(
        lambda start: server.list_watched(USER_MARA, start=start, limit=1)
    )
    cut_short = await collect_pages(
        lambda start: server.list_items(MediaKind.EPISODE, start=start, limit=1), max_pages=2
    )

    assert len(films) == len(set(ids(films))) == 6
    assert [state.item.id for state in watched] == [
        EPISODE_SEVERANCE_S01E02,
        EPISODE_SEVERANCE_S01E01,
        MOVIE_DUNE_2,
        MOVIE_DAS_BOOT,
    ]
    assert ids(cut_short) == [EPISODE_SEVERANCE_SPECIAL, EPISODE_SEVERANCE_S01E01]
    starts = [query["startIndex"] for query in fake.queries("/Items")]
    assert starts == ["0", "4", "0", "1", "2", "3", "0", "1"]


async def test_a_page_behind_the_end_is_empty_and_the_last(server: Jellyfin) -> None:
    page = await server.list_items(MediaKind.MOVIE, start=10)

    assert (page.items, page.start, page.total, page.next_start) == ((), 10, 6, None)


async def test_the_count_never_says_less_than_a_page_has_shown(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    # A film arrived between counting and reading.
    answer = load("items_movies") | {"TotalRecordCount": 5}
    fake.overrides["GET", "/Items"] = httpx.Response(200, json=answer)

    page = await server.list_items(MediaKind.MOVIE)

    assert (len(page.items), page.total, page.next_start) == (6, 6, None)


async def test_a_page_is_never_larger_than_the_interface_allows(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    await server.list_items(MediaKind.MOVIE, start=-5, limit=100_000)
    await server.list_items(MediaKind.MOVIE, limit=0)
    await server.list_watched(USER_MARA, limit=100_000)
    await server.recently_added(limit=100_000)

    assert [(query["startIndex"], query["limit"]) for query in fake.queries("/Items")[:3]] == [
        ("0", str(MAX_PAGE_SIZE)),
        ("0", "1"),
        ("0", str(MAX_PAGE_SIZE)),
    ]
    assert fake.queries("/Items")[3]["limit"] == str(MAX_PAGE_SIZE)


async def test_a_listing_can_be_narrowed_to_one_library(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    films = await server.list_items(MediaKind.MOVIE, library_id=LIBRARY_MOVIES)
    mixed = await server.list_items(MediaKind.MOVIE, library_id=LIBRARY_MIXED.upper())

    assert MOVIE_DUNE_2_COPY not in ids(films)
    assert films.total == 5
    assert ids(mixed) == [MOVIE_DUNE_2_COPY]
    assert fake.queries("/Items")[1]["parentId"] == LIBRARY_MIXED


async def test_a_library_jellyfin_does_not_know(fake: FakeJellyfin, server: Jellyfin) -> None:
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: library not found$"):
        await server.list_items(MediaKind.MOVIE, library_id="filme")
    assert fake.requests == [], "an id of another shape cannot exist at Jellyfin"

    # What Jellyfin answers to an id it does not have is not written down anywhere.
    with pytest.raises(IntegrationResponseError, match=r"^Jellyfin: unexpected HTTP 400$"):
        await server.list_items(MediaKind.MOVIE, library_id=UNKNOWN_ID)

    fake.overrides["GET", "/Items"] = httpx.Response(404)
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: library not found$") as error:
        await server.list_items(MediaKind.MOVIE, library_id=UNKNOWN_ID)
    assert error.value.status_code == 404

    # Without a library in the question, "not found" is about the address, not about a library.
    with pytest.raises(IntegrationResponseError, match=r"^Jellyfin: unexpected HTTP 404$") as plain:
        await server.list_items(MediaKind.MOVIE)
    assert not isinstance(plain.value, MediaNotFoundError)


async def test_only_films_series_and_episodes_can_be_listed(server: Jellyfin) -> None:
    with pytest.raises(ValueError, match="other"):
        await server.list_items(MediaKind.OTHER)


async def test_series_come_with_their_ids(server: Jellyfin) -> None:
    page = await server.list_items(MediaKind.SERIES)

    assert ids(page) == [SERIES_SEVERANCE, SERIES_DARK]
    series = page.items[0]
    assert (series.kind, series.name, series.year) == (MediaKind.SERIES, "Severance", 2022)
    assert (series.tmdb_id, series.tvdb_id, series.imdb_id) == (95396, 371980, "tt11280740")
    assert series.path == "/media/serien/Severance (2022)"
    assert series.series_id is None


async def test_all_episodes_of_a_library_are_listed_with_their_series(
    server: Jellyfin,
) -> None:
    page = await server.list_items(MediaKind.EPISODE, library_id=LIBRARY_SERIES)

    assert ids(page) == [
        EPISODE_SEVERANCE_SPECIAL,
        EPISODE_SEVERANCE_S01E01,
        EPISODE_SEVERANCE_S01E02,
        EPISODE_SEVERANCE_S01E03,
        EPISODE_DARK_S01E01,
    ], "an episode Jellyfin only knows from the metadata has not arrived"
    assert page.total == 5
    assert {item.series_id for item in page.items} == {SERIES_SEVERANCE, SERIES_DARK}


async def test_the_episodes_of_a_series_in_its_order(server: Jellyfin) -> None:
    episodes = await server.list_episodes(SERIES_SEVERANCE)

    assert [
        (item.season_number, item.episode_number, item.episode_number_end) for item in episodes
    ] == [(0, 1, None), (1, 1, None), (1, 2, None), (1, 3, 4)]
    double = episodes[-1]
    assert double == MediaItem(
        id=EPISODE_SEVERANCE_S01E03,
        kind=MediaKind.EPISODE,
        name="In Perpetuity / The You You Are",
        year=2022,
        tmdb_id=9100103,
        tvdb_id=9000103,
        imdb_id="tt9000103",
        added_at=datetime(2026, 2, 1, 8, tzinfo=UTC),
        runtime=timedelta(minutes=95),
        path="/media/serien/Severance (2022)/Season 01/Severance - S01E03-E04.mkv",
        url=f"{WEB}?id={EPISODE_SEVERANCE_S01E03}&serverId={SERVER_ID}",
        series_id=SERIES_SEVERANCE,
        series_name="Severance",
        season_number=1,
        episode_number=3,
        episode_number_end=4,
    )


async def test_a_long_series_is_read_in_several_requests(
    fake: FakeJellyfin, server: Jellyfin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jellyfin, "_EPISODE_PAGE_SIZE", 3)

    episodes = await server.list_episodes(SERIES_SEVERANCE)

    assert len(episodes) == 4
    queries = fake.queries(f"/Shows/{SERIES_SEVERANCE}/Episodes")
    assert [(query["startIndex"], query["limit"]) for query in queries] == [("0", "3"), ("3", "3")]
    assert queries[0] == {
        "isMissing": "false",
        "fields": "ProviderIds,DateCreated,Path",
        "enableImages": "false",
        "enableUserData": "false",
        "limit": "3",
        "startIndex": "0",
    }


async def test_episodes_without_a_file_are_dropped_even_if_jellyfin_sends_them(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    answer = load("items_episodes")
    fake.overrides["GET", f"/Shows/{SERIES_SEVERANCE}/Episodes"] = httpx.Response(200, json=answer)

    episodes = await server.list_episodes(SERIES_SEVERANCE)

    assert len(answer["Items"]) == 6
    assert EPISODE_SEVERANCE_S02E01 not in ids(episodes)
    assert len(episodes) == 5


async def test_a_server_that_does_not_page_episodes_returns_none_twice(
    fake: FakeJellyfin, server: Jellyfin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jellyfin, "_EPISODE_PAGE_SIZE", 2)
    fake.pages_episodes = False
    path = f"/Shows/{SERIES_SEVERANCE}/Episodes"

    assert len(await server.list_episodes(SERIES_SEVERANCE)) == 4
    assert len(fake.queries(path)) == 1, "the count says that everything is there"

    # The same without a count that could be trusted.
    everything = {"Items": load("items_episodes")["Items"][:4], "TotalRecordCount": 0}
    fake.overrides["GET", path] = httpx.Response(200, json=everything)

    assert len(await server.list_episodes(SERIES_SEVERANCE)) == 4
    assert len(fake.queries(path)) == 3, "asked once more, got nothing new, stopped"


async def test_the_episodes_of_a_series_jellyfin_does_not_know(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: series not found$") as error:
        await server.list_episodes(UNKNOWN_ID)
    assert error.value.status_code == 404
    assert isinstance(error.value, IntegrationResponseError)

    with pytest.raises(MediaNotFoundError):
        await server.list_episodes("tvdb-371980")
    assert len(fake.requests) == 1


async def test_one_entry_by_its_id(fake: FakeJellyfin, server: Jellyfin) -> None:
    film = await server.get_item(MOVIE_DUNE_2)
    # The webhook plugin and some links write the same id with dashes and capitals.
    dashed = await server.get_item("F1000000-0000-0000-0000-000000000001")

    assert film is not None
    assert (film.name, film.tmdb_id) == ("Dune: Part Two", 693134)
    assert dashed == film
    assert fake.queries("/Items")[1] == {
        "ids": MOVIE_DUNE_2,
        "fields": "ProviderIds,DateCreated,Path",
        "enableImages": "false",
        "enableUserData": "false",
    }


async def test_an_entry_that_is_not_there(fake: FakeJellyfin, server: Jellyfin) -> None:
    assert await server.get_item(UNKNOWN_ID) is None
    assert await server.get_item(EPISODE_SEVERANCE_S02E01) is None, "known, but no file"
    sent = len(fake.requests)

    assert await server.get_item("") is None
    assert await server.get_item("693134") is None
    assert await server.get_item("0" * 32) is None
    assert len(fake.requests) == sent, "what cannot be an id of Jellyfin is not asked for"


async def test_an_answer_about_another_entry_is_not_taken_for_the_one_asked_for(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    # Jellyfin skips an id it cannot read and answers as if none had been given.
    fake.overrides["GET", "/Items"] = httpx.Response(200, json=load("items_movies"))

    assert await server.get_item(UNKNOWN_ID) is None
    assert await server.watch_state(USER_MARA, UNKNOWN_ID) is None


# ------------------------------------------------------------------- finding by foreign ids


async def test_a_film_is_found_by_its_tmdb_id_wherever_it_is(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    found = await server.find_titles(MediaKind.MOVIE, ["Dune: Part Two"], tmdb_id=693134)

    assert sorted(ids(found)) == [MOVIE_DUNE_2, MOVIE_DUNE_2_COPY]
    assert {item.path for item in found} == {
        "/media/filme/Dune - Part Two (2024)/Dune - Part Two (2024).mkv",
        "/media/gemischt/Dune - Part Two (2024) 4K/Dune - Part Two (2024) 4K.mkv",
    }
    assert fake.queries("/Items") == [
        {
            "recursive": "true",
            "includeItemTypes": "Movie",
            "isMissing": "false",
            "collapseBoxSetItems": "false",
            "fields": "ProviderIds,DateCreated,Path",
            "enableImages": "false",
            "enableUserData": "false",
            "enableTotalRecordCount": "false",
            "searchTerm": "Dune: Part Two",
            "limit": "100",
        }
    ]


async def test_the_name_only_leads_to_candidates_the_id_decides(server: Jellyfin) -> None:
    # "Dune" finds three films, two of them are "Dune: Part Two".
    first = await server.find_titles(MediaKind.MOVIE, ["Dune"], tmdb_id=438631)
    by_imdb = await server.find_titles(MediaKind.MOVIE, ["dune"], imdb_id="TT1160419")
    other = await server.find_titles(MediaKind.MOVIE, ["Dune"], tmdb_id=841)

    assert ids(first) == [MOVIE_DUNE]
    assert ids(by_imdb) == [MOVIE_DUNE]
    assert other == []


async def test_names_are_tried_one_after_the_other_until_one_leads_to_the_id(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    names = ["Dune: Teil 2", " ", "dune: teil 2", "Dune: Part Two", "Dune"]

    found = await server.find_titles(MediaKind.MOVIE, names, tmdb_id=693134, tvdb_id=1)

    assert len(found) == 2
    assert [query["searchTerm"] for query in fake.queries("/Items")] == [
        "Dune: Teil 2",
        "Dune: Part Two",
    ]


async def test_a_series_is_found_by_its_tvdb_id_and_a_film_of_that_name_is_not(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    found = await server.find_titles(MediaKind.SERIES, ["Dark"], tvdb_id=334824)
    missing = await server.find_titles(MediaKind.MOVIE, ["Dark"], tvdb_id=334824)

    assert ids(found) == [SERIES_DARK]
    assert missing == []
    assert [query["includeItemTypes"] for query in fake.queries("/Items")] == ["Series", "Movie"]


async def test_finding_needs_an_id_and_a_kind_of_title(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    with pytest.raises(ValueError, match="an id of TMDB, TVDB or IMDb is needed"):
        await server.find_titles(MediaKind.MOVIE, ["Dune"])
    with pytest.raises(ValueError, match="an id of TMDB, TVDB or IMDb is needed"):
        await server.find_titles(MediaKind.MOVIE, ["Dune"], imdb_id="438631")
    with pytest.raises(ValueError, match="only films and series"):
        await server.find_titles(MediaKind.EPISODE, ["Half Loop"], tvdb_id=9000102)

    assert await server.find_titles(MediaKind.MOVIE, [], tmdb_id=693134) == []
    assert fake.requests == []


async def test_one_name_given_as_text_is_one_name(fake: FakeJellyfin, server: Jellyfin) -> None:
    found = await server.find_titles(MediaKind.SERIES, "Severance", imdb_id="tt11280740")

    assert ids(found) == [SERIES_SEVERANCE]
    assert [query["searchTerm"] for query in fake.queries("/Items")] == ["Severance"]


# ------------------------------------------------------------ new arrivals and playbacks


async def test_what_arrived_last_comes_first(fake: FakeJellyfin, server: Jellyfin) -> None:
    latest = await server.recently_added(limit=3)

    assert ids(latest) == [EPISODE_DARK_S01E01, EPISODE_SEVERANCE_S01E03, MOVIE_DUNE_2_COPY]
    assert latest[0].added_at == datetime(2026, 12, 9, 20, 14, 55, tzinfo=UTC)
    assert (latest[0].series_name, latest[0].season_number, latest[0].episode_number) == (
        "Dark",
        1,
        1,
    )
    assert fake.queries("/Items") == [
        {
            "recursive": "true",
            "includeItemTypes": "Movie,Episode",
            "isMissing": "false",
            "collapseBoxSetItems": "false",
            "fields": "ProviderIds,DateCreated,Path",
            "enableImages": "false",
            "enableUserData": "false",
            "enableTotalRecordCount": "false",
            "sortBy": "DateCreated",
            "sortOrder": "Descending",
            "limit": "3",
        }
    ]


async def test_who_is_watching_what_on_which_device(server: Jellyfin) -> None:
    sessions = await server.list_sessions()

    assert len(sessions) == 5, "a device that is only connected is not a playback"
    film = sessions[0]
    assert (film.user_id, film.user_name) == (USER_MARA, "mara")
    assert (film.device, film.client) == ("Wohnzimmer TV", "Jellyfin Android TV")
    assert (film.item.id, film.item.kind, film.item.tmdb_id) == (
        MOVIE_DUNE_2,
        MediaKind.MOVIE,
        693134,
    )
    assert film.position == timedelta(hours=1, minutes=22, seconds=54)
    assert film.progress == 0.5
    assert film.paused is False
    assert film.last_activity_at == datetime(2026, 12, 9, 20, 15, 3, 123456, tzinfo=UTC)
    assert film.id == "5e55000000000000000000000000a001"

    episode = sessions[1]
    assert (episode.user_name, episode.paused, episode.progress) == ("jonas", True, 0.25)
    assert (episode.item.kind, episode.item.series_id) == (MediaKind.EPISODE, SERIES_SEVERANCE)
    assert (
        episode.item.series_name,
        episode.item.season_number,
        episode.item.episode_number,
    ) == ("Severance", 1, 2)


async def test_how_a_playback_reaches_the_device(server: Jellyfin) -> None:
    sessions = await server.list_sessions()

    assert [(session.item.name, session.method) for session in sessions] == [
        ("Dune: Part Two", PlayMethod.DIRECT_PLAY),
        ("Half Loop", PlayMethod.TRANSCODE),
        # The app reports "Transcode", but picture and sound are only copied.
        ("Oppenheimer", PlayMethod.REMUX),
        ("Das Boot", PlayMethod.DIRECT_STREAM),
        ("Nachtfahrt", PlayMethod.DIRECT_PLAY),
    ]
    assert [session.progress for session in sessions[2:]] == [0.0, 1.0, None]


async def test_music_in_a_session_is_something_else(server: Jellyfin) -> None:
    music = (await server.list_sessions())[-1]

    assert music.item.kind is MediaKind.OTHER
    assert music.item.runtime is None
    assert music.position == timedelta(minutes=1)
    assert (music.item.season_number, music.item.episode_number) == (None, None)


async def test_a_session_without_details_is_still_a_session(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    fake.sessions = [{"Id": "abc", "NowPlayingItem": {"Id": MOVIE_DUNE, "Type": "Movie"}}]

    (session,) = await server.list_sessions()

    assert session.model_dump(exclude={"item"}) == {
        "id": "abc",
        "user_id": None,
        "user_name": None,
        "device": None,
        "client": None,
        "position": None,
        "progress": None,
        "paused": False,
        "method": None,
        "bitrate": None,
        "remote": None,
        "transcode_reasons": (),
        "last_activity_at": None,
    }
    assert (session.item.id, session.item.name) == (MOVIE_DUNE, "")


# -------------------------------------------------------------- accounts and what they saw


async def test_accounts_with_their_last_activity(server: Jellyfin) -> None:
    users = await server.list_users()

    assert [(user.id, user.name, user.is_admin, user.is_disabled) for user in users] == [
        (USER_MARA, "mara", True, False),
        (USER_JONAS, "jonas", False, False),
        (USER_FORMER, "ehemalig", False, True),
        (USER_NEW, "neu", False, False),
    ]
    assert users[0].last_login_at == datetime(2026, 12, 9, 19, 58, 40, 111222, tzinfo=UTC)
    assert users[0].last_activity_at == datetime(2026, 12, 9, 20, 15, 3, 123456, tzinfo=UTC)
    assert (users[3].last_login_at, users[3].last_activity_at) == (None, None)


async def test_what_an_account_has_seen_of_a_film(fake: FakeJellyfin, server: Jellyfin) -> None:
    finished = await server.watch_state(USER_MARA, MOVIE_DUNE_2)
    started = await server.watch_state(USER_MARA, MOVIE_OPPENHEIMER)
    never = await server.watch_state(USER_JONAS, MOVIE_DUNE_2)

    assert finished is not None
    assert finished.model_dump(exclude={"item"}) == {
        "user_id": USER_MARA,
        "played": True,
        "play_count": 2,
        "last_played_at": datetime(2026, 11, 30, 21, 40, tzinfo=UTC),
        "position": None,
        "episodes_total": None,
        "episodes_unplayed": None,
    }
    assert (finished.item.id, finished.item.tmdb_id) == (MOVIE_DUNE_2, 693134)
    assert started is not None
    assert (started.played, started.play_count) == (False, 1)
    assert started.position == timedelta(hours=1, minutes=12)
    assert never is not None
    assert (never.played, never.play_count, never.last_played_at) == (False, 0, None)
    assert fake.queries("/Items")[0] == {
        "ids": MOVIE_DUNE_2,
        "userId": USER_MARA,
        "fields": "ProviderIds,DateCreated,Path,RecursiveItemCount",
        "enableImages": "false",
        "enableUserData": "true",
    }
    assert len(fake.requests) == 3, "a film needs one request"


async def test_what_an_account_has_seen_of_a_series(fake: FakeJellyfin, server: Jellyfin) -> None:
    state = await server.watch_state(USER_MARA, SERIES_SEVERANCE)

    assert state is not None
    assert state.model_dump(exclude={"item"}) == {
        "user_id": USER_MARA,
        "played": False,
        "play_count": 0,
        # Jellyfin keeps the time per episode only: this is when "Half Loop" was played.
        "last_played_at": datetime(2026, 12, 2, 20, 5, tzinfo=UTC),
        "position": None,
        "episodes_total": 4,
        "episodes_unplayed": 2,
    }
    assert state.item.kind is MediaKind.SERIES
    assert fake.queries("/Items")[1] == {
        "recursive": "true",
        "includeItemTypes": "Episode",
        "isMissing": "false",
        "collapseBoxSetItems": "false",
        "fields": "ProviderIds,DateCreated,Path",
        "enableImages": "false",
        "enableUserData": "true",
        "enableTotalRecordCount": "false",
        "userId": USER_MARA,
        "parentId": SERIES_SEVERANCE,
        "isPlayed": "true",
        "sortBy": "DatePlayed",
        "sortOrder": "Descending",
        "limit": "1",
    }


async def test_a_series_nobody_started_and_one_that_is_finished(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    untouched = await server.watch_state(USER_JONAS, SERIES_SEVERANCE)
    fake.user_data[USER_MARA][EPISODE_DARK_S01E01] = {
        "PlayCount": 1,
        "LastPlayedDate": "2026-12-09T22:00:00.0000000Z",
        "Played": True,
    }
    finished = await server.watch_state(USER_MARA, SERIES_DARK)

    assert untouched is not None
    assert (untouched.played, untouched.last_played_at) == (False, None)
    assert (untouched.episodes_total, untouched.episodes_unplayed) == (4, 4)
    assert finished is not None
    assert (finished.played, finished.episodes_total, finished.episodes_unplayed) == (True, 1, 0)
    assert finished.last_played_at == datetime(2026, 12, 9, 22, tzinfo=UTC)


async def test_a_series_without_any_episode_is_not_watched(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    fake.remove(EPISODE_DARK_S01E01)

    state = await server.watch_state(USER_MARA, SERIES_DARK)

    # Jellyfin itself says "played" here, because nothing is left to play.
    assert state is not None
    assert (state.played, state.episodes_total, state.episodes_unplayed) == (False, 0, 0)


async def test_the_state_of_something_that_is_not_there(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    assert await server.watch_state(USER_MARA, UNKNOWN_ID) is None
    assert await server.watch_state(USER_MARA, EPISODE_SEVERANCE_S02E01) is None
    sent = len(fake.requests)

    assert await server.watch_state(USER_MARA, "tt15239678") is None
    assert len(fake.requests) == sent


@pytest.mark.parametrize("forgets", [False, True])
async def test_an_account_jellyfin_does_not_know(
    fake: FakeJellyfin, server: Jellyfin, forgets: bool
) -> None:
    # Newer versions answer with HTTP 404, older ones as if no account had been named.
    fake.forgets_unknown_accounts = forgets

    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: account not found$"):
        await server.watch_state(UNKNOWN_ID, MOVIE_DUNE_2)
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: account not found$"):
        await server.list_watched(UNKNOWN_ID)
    sent = len(fake.requests)

    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: account not found$"):
        await server.watch_state("mara", MOVIE_DUNE_2)
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: account not found$"):
        await server.list_watched("mara")
    assert len(fake.requests) == sent, "a name is not an id, nothing is sent for it"


async def test_everything_an_account_has_finished_last_played_first(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    first = await server.list_watched(USER_MARA, limit=3)
    assert first.next_start == 3
    second = await server.list_watched(USER_MARA, start=first.next_start, limit=3)
    nothing = await server.list_watched(USER_JONAS)

    states: list[WatchState] = [*first.items, *second.items]
    assert [state.item.id for state in states] == [
        EPISODE_SEVERANCE_S01E02,
        EPISODE_SEVERANCE_S01E01,
        MOVIE_DUNE_2,
        MOVIE_DAS_BOOT,
    ], "a film that was only started is not in the list"
    assert (first.total, second.next_start) == (4, None)
    assert all(state.played and state.user_id == USER_MARA for state in states)
    assert [state.play_count for state in states] == [3, 1, 2, 1]
    assert states[0].last_played_at == datetime(2026, 12, 2, 20, 5, tzinfo=UTC)
    assert states[0].item.series_id == SERIES_SEVERANCE
    assert (nothing.items, nothing.total, nothing.next_start) == ((), 0, None)
    assert fake.queries("/Items")[0] == {
        "recursive": "true",
        "includeItemTypes": "Movie,Episode",
        "isMissing": "false",
        "collapseBoxSetItems": "false",
        "fields": "ProviderIds,DateCreated,Path",
        "enableImages": "false",
        "enableUserData": "true",
        "enableTotalRecordCount": "true",
        "userId": USER_MARA,
        "isPlayed": "true",
        "sortBy": "DatePlayed,SortName",
        "sortOrder": "Descending,Ascending",
        "startIndex": "0",
        "limit": "3",
    }


async def test_what_an_account_started_and_has_not_finished(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    started = await server.list_started(USER_MARA)
    nothing = await server.list_started(USER_JONAS)

    (state,) = started.items
    assert state.item.id == MOVIE_OPPENHEIMER
    assert (state.played, state.play_count) == (False, 1)
    assert state.position == timedelta(hours=1, minutes=12)
    assert state.last_played_at == datetime(2026, 12, 8, 22, 10, tzinfo=UTC)
    assert (started.total, started.next_start) == (1, None)
    assert nothing.items == ()
    query = fake.queries("/Items")[0]
    assert (query["filters"], query["sortBy"], query["sortOrder"], query["userId"]) == (
        "IsResumable",
        "DatePlayed,SortName",
        "Descending,Ascending",
        USER_MARA,
    )
    assert query["includeItemTypes"] == "Movie,Episode"
    assert "isPlayed" not in query


async def test_watched_and_started_together_are_everything_an_account_played(
    server: Jellyfin,
) -> None:
    watched = await collect_pages(lambda start: server.list_watched(USER_MARA, start=start))
    started = await collect_pages(lambda start: server.list_started(USER_MARA, start=start))

    played = {state.item.id: state.last_played_at for state in [*watched, *started]}
    assert set(played) == {
        MOVIE_DUNE_2,
        MOVIE_OPPENHEIMER,
        MOVIE_DAS_BOOT,
        EPISODE_SEVERANCE_S01E01,
        EPISODE_SEVERANCE_S01E02,
    }
    assert all(played.values())


async def test_started_of_an_account_jellyfin_does_not_know(server: Jellyfin) -> None:
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: account not found$"):
        await server.list_started(UNKNOWN_ID)
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: account not found$"):
        await server.list_started("mara")


# ---------------------------------------------------------------------------- activity log


async def test_the_activity_log_tells_who_started_and_stopped_what(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    since = datetime(2026, 12, 1, tzinfo=UTC)
    page = await server.activity_log(since)

    entries: list[ActivityEntry] = list(page.items)
    assert [(entry.id, entry.kind) for entry in entries] == [
        (1208, ActivityKind.PLAYBACK_START),
        (1207, ActivityKind.OTHER),
        (1206, ActivityKind.PLAYBACK_STOP),
        (1205, ActivityKind.PLAYBACK_START),
        (1204, ActivityKind.PLAYBACK_STOP),
        (1203, ActivityKind.PLAYBACK_START),
        (1202, ActivityKind.OTHER),
    ], "newest first, only lines of an account, music is not a film"
    first = entries[0]
    assert first.user_id == USER_MARA, "Jellyfin writes the account with dashes here"
    assert first.item_id == MOVIE_DUNE_2
    assert first.at == datetime(2026, 12, 9, 19, 59, 10, 440000, tzinfo=UTC)
    assert first.type == "VideoPlayback"
    assert "Wohnzimmer TV" in first.text
    assert entries[1].item_id is None
    assert (entries[2].item_id, entries[2].user_id) == (MOVIE_OPPENHEIMER, USER_MARA)
    assert (entries[4].item_id, entries[4].user_id) == (EPISODE_SEVERANCE_S01E02, USER_JONAS)
    assert entries[6].type == "AudioPlayback"
    assert (page.total, page.next_start) == (7, None)
    (query,) = fake.queries("/System/ActivityLog/Entries")
    assert query == {
        "minDate": "2026-12-01T00:00:00.000000Z",
        "hasUserId": "true",
        "startIndex": "0",
        "limit": "200",
    }


async def test_the_activity_log_is_read_page_by_page(fake: FakeJellyfin, server: Jellyfin) -> None:
    since = datetime(2026, 12, 9, 2, tzinfo=timezone(timedelta(hours=2)))
    entries = await collect_pages(lambda start: server.activity_log(since, start=start, limit=1))

    assert [entry.id for entry in entries] == [1208, 1207]
    queries = fake.queries("/System/ActivityLog/Entries")
    assert [query["startIndex"] for query in queries] == ["0", "1"]
    assert queries[0]["minDate"] == "2026-12-09T00:00:00.000000Z", "sent in UTC"


async def test_a_broken_activity_log(fake: FakeJellyfin, server: Jellyfin) -> None:
    since = datetime(2026, 12, 1, tzinfo=UTC)
    fake.overrides["GET", "/System/ActivityLog/Entries"] = httpx.Response(200, json=[])
    with pytest.raises(IntegrationResponseError, match=r"\(activity log\)$"):
        await server.activity_log(since)

    line = load("activity_log")["Items"][0] | {"Date": None}
    fake.overrides["GET", "/System/ActivityLog/Entries"] = httpx.Response(
        200, json={"Items": [line], "TotalRecordCount": 1}
    )
    with pytest.raises(IntegrationResponseError, match=r"\(activity log\)$"):
        await server.activity_log(since)

    fake.overrides["GET", "/System/ActivityLog/Entries"] = httpx.Response(200, json={"Items": []})
    with pytest.raises(IntegrationResponseError, match=r"\(count\)$"):
        await server.activity_log(since)

    fake.overrides["GET", "/System/ActivityLog/Entries"] = httpx.Response(403)
    with pytest.raises(IntegrationAuthError):
        await server.activity_log(since)


# ----------------------------------------------------------------------------------- scans


async def test_all_libraries_are_scanned(fake: FakeJellyfin, server: Jellyfin) -> None:
    await server.scan()

    (request,) = fake.requests
    assert (request.method, request.url.path, request.url.query) == (
        "POST",
        "/Library/Refresh",
        b"",
    )
    assert request.content == b""


async def test_one_library_or_one_entry_is_looked_at_again(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    await server.scan(LIBRARY_SERIES)
    await server.refresh_item(SERIES_SEVERANCE)

    assert [(request.method, request.url.path) for request in fake.requests] == [
        ("POST", f"/Items/{LIBRARY_SERIES}/Refresh"),
        ("POST", f"/Items/{SERIES_SEVERANCE}/Refresh"),
    ]
    # New and changed files only: nothing that is already there is fetched again.
    assert fake.queries(f"/Items/{SERIES_SEVERANCE}/Refresh", "POST") == [
        {"metadataRefreshMode": "Default", "imageRefreshMode": "Default"}
    ]


async def test_a_scan_of_something_jellyfin_does_not_know(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: library not found$"):
        await server.scan(UNKNOWN_ID)
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: item not found$"):
        await server.refresh_item(UNKNOWN_ID)
    sent = len(fake.requests)

    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: library not found$"):
        await server.scan("Serien")
    with pytest.raises(MediaNotFoundError, match=r"^Jellyfin: item not found$"):
        await server.refresh_item("../System/Shutdown")
    assert len(fake.requests) == sent == 2


async def test_a_redirect_is_not_taken_for_a_started_scan(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    # A proxy in front of Jellyfin that sends everybody to its login page.
    login = httpx.Response(302, headers={"location": "https://login.example.test/"})
    fake.overrides["POST", "/Library/Refresh"] = login
    fake.overrides["POST", f"/Items/{SERIES_SEVERANCE}/Refresh"] = login
    fake.overrides["GET", "/Users"] = login

    with pytest.raises(
        IntegrationResponseError, match=r"^Jellyfin: the address redirects \(HTTP 302\)"
    ):
        await server.scan()
    with pytest.raises(
        IntegrationResponseError, match=r"^Jellyfin: the address redirects \(HTTP 302\)"
    ):
        await server.refresh_item(SERIES_SEVERANCE)
    with pytest.raises(
        IntegrationResponseError, match=r"^Jellyfin: the address redirects \(HTTP 302\)"
    ):
        await server.list_users()
    assert len(fake.requests) == 3, "the redirect is not followed"


# ----------------------------------------------------------------------------------- links


def test_a_link_opens_the_entry_in_the_web_ui_of_jellyfin() -> None:
    public = jellyfin.build(config())
    internal = jellyfin.build(config(public_url=None, base_url="http://jellyfin:8096/"))

    assert public.item_url(MOVIE_DUNE_2) == f"{WEB}?id={MOVIE_DUNE_2}"
    assert public.item_url(MOVIE_DUNE_2, server_id=SERVER_ID) == (
        f"{WEB}?id={MOVIE_DUNE_2}&serverId={SERVER_ID}"
    )
    assert internal.item_url(MOVIE_DUNE_2) == (
        f"http://jellyfin:8096/web/#/details?id={MOVIE_DUNE_2}"
    )
    assert public.item_url("a b&c") == f"{WEB}?id=a%20b%26c"


# ---------------------------------------------------------------------------------- errors

type Call = Callable[[Jellyfin], Awaitable[object]]

CALLS: dict[str, tuple[str, str, Call]] = {
    "list_libraries": ("GET", "/Library/VirtualFolders", lambda s: s.list_libraries()),
    "list_items": ("GET", "/Items", lambda s: s.list_items(MediaKind.MOVIE)),
    "list_episodes": (
        "GET",
        f"/Shows/{SERIES_SEVERANCE}/Episodes",
        lambda s: s.list_episodes(SERIES_SEVERANCE),
    ),
    "get_item": ("GET", "/Items", lambda s: s.get_item(MOVIE_DUNE_2)),
    "find_titles": (
        "GET",
        "/Items",
        lambda s: s.find_titles(MediaKind.MOVIE, ["Dune"], tmdb_id=438631),
    ),
    "recently_added": ("GET", "/Items", lambda s: s.recently_added()),
    "list_sessions": ("GET", "/Sessions", lambda s: s.list_sessions()),
    "list_users": ("GET", "/Users", lambda s: s.list_users()),
    "watch_state": ("GET", "/Items", lambda s: s.watch_state(USER_MARA, MOVIE_DUNE_2)),
    "list_watched": ("GET", "/Items", lambda s: s.list_watched(USER_MARA)),
    "scan": ("POST", "/Library/Refresh", lambda s: s.scan()),
    "scan_library": (
        "POST",
        f"/Items/{LIBRARY_MOVIES}/Refresh",
        lambda s: s.scan(LIBRARY_MOVIES),
    ),
    "refresh_item": (
        "POST",
        f"/Items/{MOVIE_DUNE_2}/Refresh",
        lambda s: s.refresh_item(MOVIE_DUNE_2),
    ),
}


@pytest.mark.parametrize("name", CALLS)
@pytest.mark.parametrize(
    ("status", "expected", "message"),
    [
        (401, IntegrationAuthError, "Jellyfin: access denied (HTTP 401)"),
        (403, IntegrationAuthError, "Jellyfin: access denied (HTTP 403)"),
        (429, IntegrationRateLimitError, "Jellyfin: too many requests"),
        (500, IntegrationUnavailableError, "Jellyfin: server error (HTTP 500)"),
        (400, IntegrationResponseError, "Jellyfin: unexpected HTTP 400"),
    ],
)
async def test_every_call_raises_the_shared_errors(
    fake: FakeJellyfin,
    server: Jellyfin,
    name: str,
    status: int,
    expected: type[IntegrationError],
    message: str,
) -> None:
    method, path, call = CALLS[name]
    fake.overrides[method, path] = httpx.Response(status)

    with pytest.raises(expected) as error:
        await call(server)

    assert str(error.value).startswith(message)
    assert error.value.status_code == status
    assert "jellyfin:8096" not in str(error.value)
    assert API_KEY not in str(error.value)


@pytest.mark.parametrize("name", CALLS)
async def test_every_call_reports_a_server_that_is_not_there(name: str) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async with jellyfin.build(config(), transport=httpx.MockTransport(down)) as server:
        with pytest.raises(IntegrationUnavailableError, match=r"^Jellyfin: not reachable$"):
            await CALLS[name][2](server)


@pytest.mark.parametrize("name", CALLS)
async def test_without_a_key_nothing_is_sent(fake: FakeJellyfin, name: str) -> None:
    keyless = config(api_key=SecretStr("  "))

    async with jellyfin.build(keyless, transport=httpx.MockTransport(fake)) as server:
        with pytest.raises(IntegrationAuthError, match=r"^Jellyfin: no API key set$"):
            await CALLS[name][2](server)

    assert fake.requests == []


@pytest.mark.parametrize(
    ("name", "answer", "what"),
    [
        ("list_libraries", {"Items": []}, "libraries"),
        ("list_libraries", [{"Name": "Filme", "Locations": "/media/filme"}], "libraries"),
        ("list_items", [], "items"),
        ("list_items", {"TotalRecordCount": 3}, "items"),
        ("list_items", {"Items": [{"Name": "ohne Kennung"}], "TotalRecordCount": 1}, "items"),
        ("list_items", {"Items": [], "TotalRecordCount": "viele"}, "items"),
        ("list_items", {"Items": []}, "count"),
        ("list_watched", {"Items": []}, "count"),
        ("list_episodes", {"Items": [{"Id": 17}]}, "episodes"),
        ("get_item", {"Items": None}, "item"),
        ("find_titles", "Dune", "search"),
        ("recently_added", {"Items": [{"Id": MOVIE_DUNE, "RunTimeTicks": "lang"}]}, "items"),
        ("list_sessions", {"Sessions": []}, "sessions"),
        ("list_sessions", [{"NowPlayingItem": {"Name": "ohne Kennung"}}], "sessions"),
        ("list_users", [{"Name": "ohne Kennung"}], "accounts"),
        ("watch_state", {"Items": [{"Id": MOVIE_DUNE_2, "UserData": "gesehen"}]}, "item"),
    ],
)
async def test_an_answer_of_another_shape_is_an_error_and_not_a_guess(
    fake: FakeJellyfin, server: Jellyfin, name: str, answer: Any, what: str
) -> None:
    method, path, call = CALLS[name]
    fake.overrides[method, path] = httpx.Response(200, json=answer)

    with pytest.raises(IntegrationResponseError) as error:
        await call(server)

    assert str(error.value) == f"Jellyfin: unexpected response format ({what})"
    assert not isinstance(error.value, MediaNotFoundError)


async def test_an_answer_that_is_no_json_is_an_error(fake: FakeJellyfin, server: Jellyfin) -> None:
    fake.overrides["GET", "/Users"] = httpx.Response(200, text="<html>Wartung</html>")

    with pytest.raises(IntegrationResponseError, match=r"^Jellyfin: response is not valid JSON$"):
        await server.list_users()


# --------------------------------------------------------------------------------- webhook


def test_the_webhook_reports_a_new_film() -> None:
    server = jellyfin.build(config())

    event = server.parse_webhook(load("webhook_item_added_movie"))

    assert event is not None
    assert event.model_dump(exclude={"item"}) == {
        "kind": MediaEventKind.ITEM_ADDED,
        "occurred_at": datetime(2026, 12, 9, 20, 15, 3, 123456, tzinfo=UTC),
        "server_id": SERVER_ID,
        "user_id": None,
        "user_name": None,
        "device": None,
        "client": None,
        "position": None,
        "played_to_completion": None,
    }
    assert event.item == MediaItem(
        id=MOVIE_DUNE_2,
        kind=MediaKind.MOVIE,
        name="Dune: Part Two",
        year=2024,
        tmdb_id=693134,
        imdb_id="tt15239678",
        runtime=timedelta(hours=2, minutes=45, seconds=48),
        url=f"{WEB}?id={MOVIE_DUNE_2}&serverId={SERVER_ID}",
    )


def test_the_webhook_reports_a_new_episode_with_its_series() -> None:
    server = jellyfin.build(config())

    event = server.parse_webhook(load("webhook_item_added_episode"))

    assert event is not None
    assert event.kind is MediaEventKind.ITEM_ADDED
    assert event.item == MediaItem(
        id=EPISODE_SEVERANCE_S01E03,
        kind=MediaKind.EPISODE,
        name="In Perpetuity / The You You Are",
        year=2022,
        tmdb_id=9100103,
        tvdb_id=9000103,
        imdb_id="tt9000103",
        runtime=timedelta(minutes=95),
        url=f"{WEB}?id={EPISODE_SEVERANCE_S01E03}&serverId={SERVER_ID}",
        series_id=SERIES_SEVERANCE,
        series_name="Severance",
        season_number=1,
        episode_number=3,
        episode_number_end=4,
    )


def test_the_webhook_reports_who_started_and_who_stopped_watching() -> None:
    server = jellyfin.build(config())

    started = server.parse_webhook(load("webhook_playback_start"))
    stopped = server.parse_webhook(load("webhook_playback_stop"))

    assert started is not None
    assert started.model_dump(exclude={"item"}) == {
        "kind": MediaEventKind.PLAYBACK_START,
        "occurred_at": datetime(2026, 12, 9, 20, 15, 3, 123456, tzinfo=UTC),
        "server_id": SERVER_ID,
        "user_id": USER_JONAS,
        "user_name": "jonas",
        "device": "Pixel 9",
        "client": "Jellyfin Android",
        "position": timedelta(minutes=14, seconds=15),
        "played_to_completion": None,
    }
    assert (started.item.id, started.item.series_id) == (
        EPISODE_SEVERANCE_S01E02,
        SERIES_SEVERANCE,
    )
    assert stopped is not None
    assert (stopped.kind, stopped.user_name, stopped.played_to_completion) == (
        MediaEventKind.PLAYBACK_STOP,
        "mara",
        True,
    )
    assert stopped.position == timedelta(hours=2, minutes=45)
    assert (stopped.item.id, stopped.item.kind) == (MOVIE_DUNE_2, MediaKind.MOVIE)


def test_a_message_from_a_template_is_read_too() -> None:
    # A template writes everything as text: ids with dashes, numbers and yes/no in quotes,
    # and the time the way the server's language writes it.
    message = {
        "notificationtype": "PlaybackStop",
        "itemtype": "episode",
        "ITEMID": "E9000000-0000-0000-0000-000000000102",
        "serverId": SERVER_ID,
        "Name": " Half Loop ",
        "Year": "2022",
        "SeriesName": "Severance",
        "SeasonNumber": "1",
        "EpisodeNumber": "2",
        "EpisodeNumberEnd": "",
        "Provider_tvdb": "9000102",
        "Provider_imdb": "",
        "RunTimeTicks": "34200000000",
        "UtcTimestamp": "12/09/2026 20:15:03",
        "UserId": "a5e00000-0000-0000-0000-000000000002",
        "NotificationUsername": "jonas",
        "DeviceName": "",
        "PlaybackPositionTicks": "34000000000",
        "PlayedToCompletion": "True",
    }

    event = jellyfin.build(config()).parse_webhook(message)

    assert event is not None
    assert event.model_dump() == {
        "kind": MediaEventKind.PLAYBACK_STOP,
        "item": {
            "id": EPISODE_SEVERANCE_S01E02,
            "kind": MediaKind.EPISODE,
            "name": "Half Loop",
            "year": 2022,
            "tmdb_id": None,
            "tvdb_id": 9000102,
            "imdb_id": None,
            "added_at": None,
            "runtime": timedelta(minutes=57),
            "path": None,
            "size_bytes": None,
            "url": f"{WEB}?id={EPISODE_SEVERANCE_S01E02}&serverId={SERVER_ID}",
            "series_id": None,
            "series_name": "Severance",
            "season_number": 1,
            "episode_number": 2,
            "episode_number_end": None,
        },
        "occurred_at": None,
        "server_id": SERVER_ID,
        "user_id": USER_JONAS,
        "user_name": "jonas",
        "device": None,
        "client": None,
        "position": timedelta(minutes=56, seconds=40),
        "played_to_completion": True,
    }


@pytest.mark.parametrize(
    "change",
    [
        {"NotificationType": "PlaybackProgress"},
        {"NotificationType": "AuthenticationSuccess"},
        {"NotificationType": None},
        {"ItemType": "Season"},
        {"ItemType": "Audio"},
        {"ItemType": ""},
    ],
)
def test_messages_filmarr_has_no_use_for_are_ignored(change: dict[str, Any]) -> None:
    server = jellyfin.build(config())

    assert server.parse_webhook(load("webhook_playback_start") | change) is None
    assert server.parse_webhook({}) is None
    assert server.parse_webhook({"text": "Dune wurde hinzugefügt"}) is None


@pytest.mark.parametrize("item_id", [None, "", "693134", "0" * 32, 17])
def test_a_message_that_does_not_say_which_entry_is_an_error(item_id: object) -> None:
    server = jellyfin.build(config(name="Jellyfin Keller"))
    message = load("webhook_item_added_movie") | {"ItemId": item_id}

    with pytest.raises(IntegrationResponseError) as error:
        server.parse_webhook(message)

    assert str(error.value) == (
        "Jellyfin Keller: the webhook message does not say which item it is about"
    )


def test_a_playback_that_is_not_over_says_nothing_about_the_end() -> None:
    server = jellyfin.build(config())
    message = load("webhook_playback_stop") | {"PlayedToCompletion": False}

    stopped = server.parse_webhook(message)
    unknown = server.parse_webhook(message | {"PlayedToCompletion": "vielleicht"})
    started = server.parse_webhook(message | {"NotificationType": "PlaybackStart"})

    assert stopped is not None
    assert stopped.played_to_completion is False
    assert unknown is not None
    assert unknown.played_to_completion is None
    assert started is not None
    assert started.played_to_completion is None, "only a stop knows whether it was the end"


# ------------------------------------------------------------------------------ the types


def test_a_page_knows_where_the_next_one_starts() -> None:
    film = MediaItem(id=MOVIE_DUNE, kind=MediaKind.MOVIE, name="Dune")

    assert Page[MediaItem](items=(film, film), start=0, total=5).next_start == 2
    assert Page[MediaItem](items=(film,), start=4, total=5).next_start is None
    assert Page[MediaItem](items=(), start=0, total=0).next_start is None
    # Something was deleted while the pages were read: an empty page is the end.
    assert Page[MediaItem](items=(), start=4, total=5).next_start is None


def _scan_task(**fields: object) -> httpx.Response:
    others = {"Key": "CleanCache", "State": "Running", "CurrentProgressPercentage": 3}
    return httpx.Response(200, json=[others, {"Key": "RefreshLibrary"} | fields])


async def test_a_running_scan_says_how_far_it_is(fake: FakeJellyfin, server: Jellyfin) -> None:
    fake.overrides["GET", "/ScheduledTasks"] = _scan_task(
        State="Running",
        CurrentProgressPercentage=42.5,
        LastExecutionResult={"EndTimeUtc": "2026-12-20T18:00:00.1234567Z", "Status": "Cancelled"},
    )

    scan = await server.scan_state()

    assert (scan.running, scan.progress, scan.result) == (True, 0.425, ScanResult.CANCELLED)


async def test_a_finished_scan_says_when_and_how(fake: FakeJellyfin, server: Jellyfin) -> None:
    fake.overrides["GET", "/ScheduledTasks"] = _scan_task(
        State="Idle",
        LastExecutionResult={"EndTimeUtc": "2026-12-20T18:00:00Z", "Status": "Completed"},
    )

    scan = await server.scan_state()

    assert (scan.running, scan.progress, scan.result) == (False, None, ScanResult.COMPLETED)
    assert scan.finished_at == datetime(2026, 12, 20, 18, tzinfo=UTC)


async def test_a_jellyfin_that_never_scanned(fake: FakeJellyfin, server: Jellyfin) -> None:
    fake.overrides["GET", "/ScheduledTasks"] = _scan_task(State="Idle")

    scan = await server.scan_state()

    assert (scan.running, scan.finished_at, scan.result) == (False, None, None)


async def test_tasks_without_the_library_scan(fake: FakeJellyfin, server: Jellyfin) -> None:
    fake.overrides["GET", "/ScheduledTasks"] = httpx.Response(200, json=[])

    with pytest.raises(IntegrationResponseError, match="no library scan"):
        await server.scan_state()


@pytest.mark.parametrize(
    ("address", "remote"),
    [
        ("192.168.1.20", False),
        ("10.0.0.4:52100", False),
        ("::ffff:192.168.1.20", False),
        ("[fe80::1%eth0]:443", False),
        ("127.0.0.1", False),
        ("9.9.9.9", True),
        ("9.9.9.9:1234", True),
        ("2620:fe::fe", True),
        ("", None),
        ("unknown", None),
        (None, None),
    ],
)
def test_where_a_player_is(address: str | None, remote: bool | None) -> None:
    assert _remote(address) is remote


async def test_a_session_says_its_bitrate_and_why_it_is_converted(
    fake: FakeJellyfin, server: Jellyfin
) -> None:
    session = fake.sessions[0]
    session["NowPlayingItem"]["MediaStreams"] = [
        {"Type": "Video", "BitRate": 4_000_000},
        {"Type": "Audio", "BitRate": 500_000},
        {"Type": "Audio", "BitRate": 100_000, "IsExternal": True},
    ]

    (direct, *_) = await server.list_sessions()
    assert (direct.bitrate, direct.transcode_reasons) == (4_500_000, ())

    session["TranscodingInfo"] = {
        "IsVideoDirect": False,
        "Bitrate": 2_128_000,
        "TranscodeReasons": ["VideoCodecNotSupported", "AudioCodecNotSupported"],
    }
    (converted, *_) = await server.list_sessions()
    assert converted.bitrate == 2_128_000
    assert converted.transcode_reasons == ("VideoCodecNotSupported", "AudioCodecNotSupported")
