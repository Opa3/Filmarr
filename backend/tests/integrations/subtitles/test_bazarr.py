"""The Bazarr adapter against a Bazarr that ``httpx.MockTransport`` plays.

The answers in ``fixtures/`` were recorded from a Bazarr 1.6.2 with a small test library and
cleaned up. A few entries that instance could not produce (a running job, the hit of an online
provider, health issues, a profile with a cutoff) follow Bazarr's source. ``FakeBazarr``
filters and pages them the way Bazarr does, with its quirks.
"""

import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
)
from filmarr.integrations.registry import adapter_available, build_adapter
from filmarr.integrations.subtitles.base import (
    AudioLanguage,
    EpisodeHistoryEntry,
    HealthIssue,
    Language,
    LanguageProfile,
    LanguageProfileItem,
    MovieHistoryEntry,
    MovieSubtitles,
    ProviderStatus,
    SeriesSubtitles,
    Subtitle,
    SubtitleAction,
    SubtitleCandidate,
    SubtitleCounters,
    SubtitleJobState,
    SubtitleLanguage,
    SubtitleManager,
    SubtitleRequestRefusedError,
    WantedEpisode,
    WantedMovie,
)
from filmarr.integrations.subtitles.bazarr import SEARCH_TIMEOUT, Bazarr, build

FIXTURES = Path(__file__).parent / "fixtures"
API_KEY = "bazarr-api-key-0123456789"
NOW = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)

GERMAN = SubtitleLanguage(code="de", name="German", code3="deu")
ENGLISH = SubtitleLanguage(code="en", name="English", code3="eng")
EMBEDDED_HIT = "11111111-2222-4333-8444-555555555555"
ONLINE_HIT = "66666666-7777-4888-8999-000000000000"
EPISODE_HIT = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"

Call = tuple[str, str, dict[str, str]]


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def config(**values: object) -> ConnectionConfig:
    defaults: dict[str, object] = {
        "id": 5,
        "kind": ServiceKind.BAZARR,
        "name": "Bazarr",
        "base_url": "http://bazarr:6767",
        "api_key": SecretStr(API_KEY),
    }
    return ConnectionConfig(**{**defaults, **values})  # type: ignore[arg-type]


class FakeBazarr:
    """Bazarr 1.6.2 as far as the adapter uses it."""

    def __init__(self) -> None:
        self.reads: list[Call] = []
        """Every GET: method, path below ``/api/``, arguments of the query."""
        self.orders: list[Call] = []
        """Everything else: method, path, arguments of the form."""
        self.read_timeouts: dict[str, float] = {}
        self.answers: dict[tuple[str, str], tuple[int, Any]] = {}
        """Answers a test puts in place of the usual ones: status and JSON, or text."""
        self.missing: set[str] = set()
        """Paths this Bazarr does not have, like an older version."""

    def answer(self, method: str, path: str, status: int, payload: Any) -> None:
        self.answers[method, path] = (status, payload)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("x-api-key") != API_KEY:
            return httpx.Response(401, json={"message": "The server could not verify that you..."})
        assert request.url.path.startswith("/api/")
        path = request.url.path.removeprefix("/api/")
        self.read_timeouts[path] = request.extensions["timeout"]["read"]
        query = {key: values[-1] for key, values in parse_qs(request.url.query.decode()).items()}
        if request.method == "GET":
            self.reads.append(("GET", path, query))
        else:
            assert not query, "Bazarr reads orders from the form"
            assert request.headers["content-type"] == "application/x-www-form-urlencoded"
            form = {key: values[-1] for key, values in parse_qs(request.content.decode()).items()}
            self.orders.append((request.method, path, form))

        if path in self.missing:
            return self.web_page()
        if (request.method, path) in self.answers:
            status, payload = self.answers[request.method, path]
            if isinstance(payload, str) and payload.startswith("<"):
                return httpx.Response(status, html=payload)
            return httpx.Response(status, json=payload)
        if request.method != "GET":
            return httpx.Response(204)
        return self.read(path, query)

    def read(self, path: str, query: dict[str, str]) -> httpx.Response:
        name = path.replace("/", "_")
        if path in {"movies", "series", "episodes"}:
            return self.titles(path, query)
        if path in {"movies/wanted", "episodes/wanted"}:
            return httpx.Response(200, json=self.page(fixture(name), query))
        if path in {"movies/history", "episodes/history"}:
            return self.history(name, query)
        if path == "providers/movies":
            return self.hits(name, "radarrId", "Movie", int(query["radarrid"]), fixture("movies"))
        if path == "providers/episodes":
            return self.hits(
                name, "sonarrEpisodeId", "Episode", int(query["episodeid"]), fixture("episodes")
            )
        if (FIXTURES / f"{name}.json").exists():
            return httpx.Response(200, json=fixture(name))
        return self.web_page()

    @staticmethod
    def web_page() -> httpx.Response:
        # What Bazarr answers on a path of its API it does not know.
        return httpx.Response(200, html="<!doctype html><title>Bazarr</title>")

    @staticmethod
    def page(listing: dict[str, Any], query: dict[str, str]) -> dict[str, Any]:
        start, length = int(query.get("start", 0)), int(query.get("length", -1))
        entries = listing["data"]
        if length > 0:
            entries = entries[start : start + length]
        return {"data": entries, "total": listing["total"]}

    @staticmethod
    def titles(path: str, query: dict[str, str]) -> httpx.Response:
        keys = {
            "movies": {"radarrid[]": "radarrId"},
            "series": {"seriesid[]": "sonarrSeriesId"},
            "episodes": {"seriesid[]": "sonarrSeriesId", "episodeid[]": "sonarrEpisodeId"},
        }[path]
        wanted = [(field, int(query[name])) for name, field in keys.items() if name in query]
        if not wanted:
            return httpx.Response(404, json="Series or Episode ID not provided")
        entries = [
            entry
            for entry in fixture(path)["data"]
            if all(entry[field] == value for field, value in wanted)
        ]
        if path == "episodes":
            return httpx.Response(200, json={"data": entries})
        return httpx.Response(200, json={"data": entries, "total": len(entries)})

    def history(self, name: str, query: dict[str, str]) -> httpx.Response:
        listing = fixture(name)
        for argument, field in (("radarrid", "radarrId"), ("episodeid", "sonarrEpisodeId")):
            if argument in query:
                listing["data"] = [
                    entry for entry in listing["data"] if entry[field] == int(query[argument])
                ]
        # "total" stays the size of the whole history, whatever the filter.
        return httpx.Response(200, json=self.page(listing, query))

    @staticmethod
    def hits(
        name: str, field: str, what: str, wanted: int, titles: dict[str, Any]
    ) -> httpx.Response:
        title = next((entry for entry in titles["data"] if entry[field] == wanted), None)
        if title is None:
            return httpx.Response(404, json=f"{what} not found")
        if title["title"] == "Past Lives":
            return httpx.Response(500, json=f"{what} file not found. Path mapping issue?")
        return httpx.Response(200, json=fixture(name))


@pytest.fixture
def fake() -> FakeBazarr:
    return FakeBazarr()


@pytest.fixture
async def bazarr(fake: FakeBazarr) -> AsyncIterator[Bazarr]:
    async with Bazarr(config(), transport=httpx.MockTransport(fake), clock=lambda: NOW) as adapter:
        yield adapter


def down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


def too_slow(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("no answer", request=request)


def web_page(request: httpx.Request) -> httpx.Response:
    return FakeBazarr.web_page()


def another_service(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"version": "5.14.0", "instanceName": "Radarr"})


def crashed(request: httpx.Request) -> httpx.Response:
    return httpx.Response(500, json={"message": "Internal Server Error"})


def proxy_without_bazarr(request: httpx.Request) -> httpx.Response:
    return httpx.Response(502, html="<html><h1>502 Bad Gateway</h1></html>")


# --------------------------------------------------------------- the shared contract


async def test_status_gives_the_version_and_proves_the_key(
    bazarr: Bazarr, fake: FakeBazarr
) -> None:
    status = await bazarr.status()

    assert status.model_dump() == {
        "ok": True,
        "version": "1.6.2",
        "instance_name": None,
        "message": "",
        "auth_failed": False,
    }
    assert fake.reads == [("GET", "system/status", {})]
    assert fake.read_timeouts["system/status"] == 30.0


@pytest.mark.parametrize(
    ("service", "message"),
    [
        (down, "Bazarr: not reachable"),
        (too_slow, "Bazarr: request timed out"),
        (web_page, "Bazarr: response is not valid JSON"),
        (another_service, "Bazarr: unexpected answer to system/status"),
        (crashed, "Bazarr: server error (HTTP 500)"),
        (proxy_without_bazarr, "Bazarr: server error (HTTP 502)"),
    ],
)
async def test_status_reports_problems_instead_of_raising(
    service: Callable[[httpx.Request], httpx.Response], message: str
) -> None:
    async with build(config(), transport=httpx.MockTransport(service)) as adapter:
        status = await adapter.status()

    assert (status.ok, status.version, status.message) == (False, None, message)


async def test_status_says_when_the_key_is_wrong(fake: FakeBazarr) -> None:
    wrong_key = config(api_key=SecretStr("wrong-key-0123456789"))
    no_key = config(api_key=None)

    async with build(wrong_key, transport=httpx.MockTransport(fake)) as adapter:
        refused = await adapter.status()
    async with build(no_key, transport=httpx.MockTransport(fake)) as adapter:
        anonymous = await adapter.status()

    assert (refused.ok, refused.message) == (False, "Bazarr: access denied (HTTP 401)")
    assert (anonymous.ok, anonymous.message) == (False, "Bazarr: access denied (HTTP 401)")


@pytest.mark.parametrize(
    ("service", "error", "message"),
    [
        (down, IntegrationUnavailableError, "Bazarr: not reachable"),
        (too_slow, IntegrationUnavailableError, "Bazarr: request timed out"),
        (crashed, IntegrationUnavailableError, "Bazarr: server error (HTTP 500)"),
        (proxy_without_bazarr, IntegrationUnavailableError, "Bazarr: server error (HTTP 502)"),
        (web_page, IntegrationResponseError, "Bazarr: response is not valid JSON"),
        (another_service, IntegrationResponseError, "Bazarr: unexpected answer to movies/wanted"),
    ],
)
async def test_everything_but_status_raises(
    service: Callable[[httpx.Request], httpx.Response],
    error: type[IntegrationError],
    message: str,
) -> None:
    async with build(config(), transport=httpx.MockTransport(service)) as adapter:
        with pytest.raises(IntegrationError) as caught:
            await adapter.wanted_movies()

    assert type(caught.value) is error
    assert str(caught.value) == message


async def test_a_wrong_key_raises_everywhere_else(fake: FakeBazarr) -> None:
    wrong_key = config(api_key=SecretStr("wrong-key-0123456789"))

    async with build(wrong_key, transport=httpx.MockTransport(fake)) as adapter:
        with pytest.raises(IntegrationAuthError) as caught:
            await adapter.search_movie(41)

    assert str(caught.value) == "Bazarr: access denied (HTTP 401)"
    assert caught.value.status_code == 401


async def test_the_registry_builds_bazarr_and_it_is_a_subtitle_manager(fake: FakeBazarr) -> None:
    assert adapter_available(ServiceKind.BAZARR)

    async with build_adapter(config(), transport=httpx.MockTransport(fake)) as adapter:
        assert isinstance(adapter, Bazarr)
        assert adapter.kind is ServiceKind.BAZARR
        manager: SubtitleManager = adapter
        assert (await manager.status()).ok

    assert adapter._client.is_closed, "leaving the block closes the connections"


@pytest.mark.parametrize(
    ("options", "radarr", "sonarr"),
    [
        ({}, None, None),
        ({"radarr_connection_id": 2, "sonarr_connection_id": 3}, 2, 3),
        ({"radarr_connection_id": "2", "sonarr_connection_id": None}, 2, None),
        ({"radarr_connection_id": True, "sonarr_connection_id": "the first"}, None, None),
    ],
)
async def test_the_options_say_whose_ids_bazarr_uses(
    options: dict[str, object], radarr: int | None, sonarr: int | None
) -> None:
    async with build(config(options=options)) as adapter:
        assert (adapter.radarr_connection_id, adapter.sonarr_connection_id) == (radarr, sonarr)


async def test_a_bazarr_below_a_path_is_asked_there() -> None:
    paths = []

    def service(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=fixture("system_status"))

    behind_proxy = config(base_url="https://media.example.org/bazarr/")
    async with build(behind_proxy, transport=httpx.MockTransport(service)) as adapter:
        assert (await adapter.status()).ok

    assert paths == ["/bazarr/api/system/status"]


# ---------------------------------------------------------- health, numbers, providers


async def test_health_lists_what_bazarr_reports_as_wrong(bazarr: Bazarr) -> None:
    folder, profile = await bazarr.health()

    assert folder == HealthIssue(
        subject="/data/media/movies-4k",
        message="This Radarr root directory does not seem to be accessible by Bazarr. "
        "Please check path mapping or if directory/drive is online.",
    )
    assert profile.subject == "No assigned languages profile"


async def test_health_is_empty_when_all_is_well(bazarr: Bazarr, fake: FakeBazarr) -> None:
    fake.answer("GET", "system/health", 200, {"data": []})

    assert await bazarr.health() == ()


async def test_counters_tell_titles_from_subtitles(bazarr: Bazarr, fake: FakeBazarr) -> None:
    counters = await bazarr.counters()

    # Two films miss three subtitles, three episodes miss five.
    assert counters == SubtitleCounters(
        movies_missing=2,
        episodes_missing=3,
        movie_subtitles_missing=3,
        episode_subtitles_missing=5,
        providers_with_issues=1,
        health_issues=2,
        radarr_live=True,
        sonarr_live=False,
    )
    assert fake.reads == [
        ("GET", "badges", {}),
        ("GET", "movies/wanted", {"start": "0", "length": "1"}),
        ("GET", "episodes/wanted", {"start": "0", "length": "1"}),
    ]


async def test_a_bazarr_that_hides_the_live_badge_is_still_live(
    bazarr: Bazarr, fake: FakeBazarr
) -> None:
    # With "show live badge" off Bazarr sends "" for a connection that is up.
    fake.answer("GET", "badges", 200, {**fixture("badges"), "radarr_signalr": ""})

    assert (await bazarr.counters()).radarr_live


async def test_providers_say_who_is_blocked_why_and_until_when(bazarr: Bazarr) -> None:
    embedded, online = await bazarr.providers()

    assert embedded == ProviderStatus(name="embeddedsubtitles", ok=True)
    assert online == ProviderStatus(
        name="opensubtitlescom",
        ok=False,
        reason="ConfigurationError",
        blocked_until=NOW + timedelta(hours=12),
    )


@pytest.mark.parametrize(
    ("retry", "wait"),
    [
        ("in 45 seconds", timedelta(seconds=45)),
        ("in a minute", timedelta(minutes=1)),
        ("in 20 minutes", timedelta(minutes=20)),
        ("in an hour", timedelta(hours=1)),
        ("in 3 hours", timedelta(hours=3)),
        ("tomorrow", timedelta(days=1)),
        ("day after", timedelta(days=2)),
        ("in 4 days", timedelta(days=4)),
        ("next week", timedelta(weeks=1)),
        ("in 2 weeks", timedelta(weeks=2)),
        # Bazarr has lifted the block in the meantime, or words it in a way nobody knows yet.
        ("-", None),
        ("some time", None),
        (None, None),
    ],
)
async def test_the_end_of_a_block_is_read_from_bazarrs_words(
    bazarr: Bazarr, fake: FakeBazarr, retry: str | None, wait: timedelta | None
) -> None:
    blocked = {"name": "subdl", "status": "TooManyRequests", "retry": retry}
    fake.answer("GET", "providers", 200, {"data": [blocked]})

    (provider,) = await bazarr.providers()

    assert (provider.ok, provider.reason) == (False, "TooManyRequests")
    assert provider.blocked_until == (None if wait is None else NOW + wait)


async def test_blocks_of_providers_can_be_lifted(bazarr: Bazarr, fake: FakeBazarr) -> None:
    await bazarr.reset_providers()

    assert fake.orders == [("POST", "providers", {"action": "reset"})]


# --------------------------------------------------------------------- what is missing


async def test_films_that_miss_subtitles(bazarr: Bazarr, fake: FakeBazarr) -> None:
    page = await bazarr.wanted_movies()

    assert (page.page, page.page_size, page.total, page.has_more) == (1, 50, 2, False)
    assert page.items == (
        WantedMovie(
            radarr_id=41,
            title="Dune: Part Two",
            missing=(
                GERMAN.model_copy(update={"forced": True}),
                ENGLISH.model_copy(update={"hearing_impaired": True}),
            ),
        ),
        WantedMovie(radarr_id=12, title="Arrival", missing=(GERMAN,)),
    )
    assert fake.reads == [("GET", "movies/wanted", {"start": "0", "length": "50"})]


async def test_episodes_that_miss_subtitles_page_by_page(bazarr: Bazarr, fake: FakeBazarr) -> None:
    first = await bazarr.wanted_episodes(page_size=2)
    page = await bazarr.wanted_episodes(page=2, page_size=2)

    assert (len(first.items), first.total, first.has_more) == (2, 3, True)
    assert (page.page, page.page_size, page.total, page.has_more) == (2, 2, 3, False)
    assert page.items == (
        WantedEpisode(
            sonarr_series_id=3,
            sonarr_episode_id=101,
            series_title="Severance",
            season=1,
            episode=1,
            episode_title="Good News About Hell",
            missing=(GERMAN,),
        ),
    )
    # Bazarr counts entries, Filmarr pages like for Radarr and Sonarr.
    assert fake.reads == [
        ("GET", "episodes/wanted", {"start": "0", "length": "2"}),
        ("GET", "episodes/wanted", {"start": "2", "length": "2"}),
    ]


@pytest.mark.parametrize(
    ("page", "page_size", "start", "length"), [(0, 50, "0", "50"), (-3, 0, "0", "1")]
)
async def test_a_page_before_the_first_is_the_first(
    bazarr: Bazarr, fake: FakeBazarr, page: int, page_size: int, start: str, length: str
) -> None:
    result = await bazarr.wanted_movies(page=page, page_size=page_size)

    assert (result.page, result.page_size) == (1, int(length))
    assert fake.reads == [("GET", "movies/wanted", {"start": start, "length": length})]


# -------------------------------------------------------------------- state of a title


async def test_a_film_with_an_embedded_track_and_missing_languages(
    bazarr: Bazarr, fake: FakeBazarr
) -> None:
    dune = await bazarr.movie(41)

    assert dune == MovieSubtitles(
        radarr_id=41,
        title="Dune: Part Two",
        year=2024,
        imdb_id="tt15239678",
        monitored=True,
        profile_id=2,
        audio_languages=(AudioLanguage(name="English", code="en", code3="eng"),),
        subtitles=(Subtitle(language=ENGLISH, embedded=True),),
        missing=(
            GERMAN.model_copy(update={"forced": True}),
            ENGLISH.model_copy(update={"hearing_impaired": True}),
        ),
        scene_name="Dune.Part.Two.2024.2160p.WEB-DL.DDP5.1.Atmos.H.265-FLUX",
    )
    assert fake.reads == [("GET", "movies", {"radarrid[]": "41"})]


async def test_a_film_with_subtitle_files(bazarr: Bazarr) -> None:
    boot = await bazarr.movie(27)

    assert boot is not None
    folder = "/data/media/movies/Das Boot (1981)"
    release = "Das.Boot.1981.Directors.Cut.German.1080p.BluRay.x264-DETAiLS"
    assert boot.subtitles == (
        Subtitle(language=ENGLISH, embedded=False, path=f"{folder}/{release}.en.srt", size=103),
        Subtitle(language=GERMAN, embedded=False, path=f"{folder}/{release}.de.srt", size=101),
    )
    assert boot.missing == ()


async def test_a_film_without_a_profile_is_not_looked_after(bazarr: Bazarr) -> None:
    past_lives = await bazarr.movie(55)

    assert past_lives is not None
    assert (past_lives.profile_id, past_lives.monitored) == (None, False)
    assert [audio.code for audio in past_lives.audio_languages] == ["ko", "en"]
    assert (past_lives.subtitles, past_lives.missing) == ((), ())


async def test_a_series_and_its_episodes(bazarr: Bazarr, fake: FakeBazarr) -> None:
    severance = await bazarr.series(3)
    episodes = await bazarr.episodes(3)

    assert severance == SeriesSubtitles(
        sonarr_series_id=3,
        title="Severance",
        year=2022,
        tvdb_id=371980,
        imdb_id="tt11280740",
        monitored=True,
        profile_id=1,
        audio_languages=(AudioLanguage(name="English", code="en", code3="eng"),),
        episode_file_count=3,
        episode_missing_count=3,
    )
    # Bazarr lists the newest episode first, the adapter the first one.
    assert [(entry.season, entry.episode, entry.sonarr_episode_id) for entry in episodes] == [
        (1, 1, 101),
        (1, 2, 102),
        (2, 1, 110),
    ]
    assert episodes[0].title == "Good News About Hell"
    assert episodes[0].subtitles == (Subtitle(language=ENGLISH, embedded=True),)
    assert episodes[0].missing == (GERMAN,)
    assert episodes[2].missing == (GERMAN, ENGLISH)
    assert fake.reads == [
        ("GET", "series", {"seriesid[]": "3"}),
        ("GET", "episodes", {"seriesid[]": "3"}),
    ]


async def test_one_episode(bazarr: Bazarr, fake: FakeBazarr) -> None:
    episode = await bazarr.episode(201)

    assert episode is not None
    assert (episode.sonarr_series_id, episode.season, episode.episode) == (8, 1, 1)
    assert episode.title == "Geheimnisse"
    assert [(entry.language.code, entry.embedded, entry.size) for entry in episode.subtitles] == [
        ("en", False, 103),
        ("de", True, None),
    ]
    assert episode.scene_name == "Dark.S01E01.Geheimnisse.German.1080p.NF.WEB-DL.DD5.1.x264-TVS"
    assert fake.reads == [("GET", "episodes", {"episodeid[]": "201"})]


async def test_what_bazarr_does_not_know_is_none(bazarr: Bazarr) -> None:
    assert await bazarr.movie(999) is None
    assert await bazarr.series(999) is None
    assert await bazarr.episode(999) is None
    assert await bazarr.episodes(999) == ()


async def test_odd_fields_do_not_break_a_title(bazarr: Bazarr, fake: FakeBazarr) -> None:
    # Missing values as Bazarr marshals them: one object of empty fields instead of a list,
    # nothing at all, a year that is no number, a subtitle without a language.
    nothing = {"name": None, "code2": None, "code3": None}
    odd = {
        "radarrId": 7,
        "title": "Unsorted",
        "year": "",
        "imdbId": "",
        "audio_language": nothing,
        "subtitles": None,
        "missing_subtitles": [{**nothing, "forced": None, "hi": None}, {"code2": "de"}],
        "something_new": {"that": "this adapter ignores"},
    }
    fake.answer("GET", "movies", 200, {"data": [odd], "total": 1})

    assert await bazarr.movie(7) == MovieSubtitles(
        radarr_id=7, title="Unsorted", missing=(SubtitleLanguage(code="de"),)
    )


# ------------------------------------------------------------------------------ history


async def test_the_history_of_films_in_utc(bazarr: Bazarr, fake: FakeBazarr) -> None:
    page = await bazarr.movie_history(page_size=3)

    assert page.total == 4
    assert [entry.action for entry in page.items] == [
        SubtitleAction.DOWNLOAD,
        SubtitleAction.DELETE,
        SubtitleAction.UPLOAD,
    ]
    folder = "/data/media/movies/Arrival (2016)"
    # Bazarr wrote 01:45:31, the clock of its host in Berlin.
    assert page.items[0] == MovieHistoryEntry(
        occurred_at=datetime(2026, 12, 10, 0, 45, 31, tzinfo=UTC),
        action=SubtitleAction.DOWNLOAD,
        description="English subtitles downloaded from embeddedsubtitles with a score of 100.0%.",
        language=ENGLISH,
        provider="embeddedsubtitles",
        score=1.0,
        subtitle_path=f"{folder}/Arrival.2016.1080p.BluRay.x264-SPARKS.en.srt",
        radarr_id=12,
        title="Arrival",
    )
    deleted, uploaded = page.items[1], page.items[2]
    assert (deleted.provider, deleted.score) == (None, None)
    assert (uploaded.provider, uploaded.language) == ("manual", GERMAN)
    assert fake.reads == [
        ("GET", "movies/history", {"start": "0", "length": "3"}),
        ("GET", "system/status", {}),
    ]


async def test_the_zone_of_the_host_is_asked_for_once(bazarr: Bazarr, fake: FakeBazarr) -> None:
    await bazarr.status()
    await bazarr.movie_history()
    await bazarr.episode_history()

    assert [path for _, path, _ in fake.reads].count("system/status") == 1


async def test_the_history_of_one_film_is_counted_and_paged_here(
    bazarr: Bazarr, fake: FakeBazarr
) -> None:
    # Asked for one film, Bazarr still reports the size of the whole history.
    first = await bazarr.movie_history(radarr_id=12, page_size=2)
    second = await bazarr.movie_history(radarr_id=12, page=2, page_size=2)
    dune = await bazarr.movie_history(radarr_id=41)

    assert [entry.action for entry in first.items] == [
        SubtitleAction.DOWNLOAD,
        SubtitleAction.DELETE,
    ]
    assert [entry.action for entry in second.items] == [
        SubtitleAction.UPLOAD,
        SubtitleAction.MANUAL,
    ]
    assert (first.total, first.has_more, second.has_more) == (4, True, False)
    assert (dune.items, dune.total, dune.has_more) == ((), 0, False)
    assert ("GET", "movies/history", {"radarrid": "12"}) in fake.reads


async def test_the_history_of_episodes(bazarr: Bazarr, fake: FakeBazarr) -> None:
    everything = await bazarr.episode_history()
    dark = await bazarr.episode_history(sonarr_episode_id=201)

    assert everything.total == 2
    assert dark.total == 1
    assert dark.items == (
        EpisodeHistoryEntry(
            occurred_at=datetime(2026, 12, 10, 0, 43, 49, tzinfo=UTC),
            action=SubtitleAction.DOWNLOAD,
            description="German subtitles downloaded from embeddedsubtitles "
            "with a score of 100.0%.",
            language=GERMAN,
            provider="embeddedsubtitles",
            score=1.0,
            subtitle_path="/data/media/tv/Dark/Season 01/"
            "Dark.S01E01.Geheimnisse.German.1080p.NF.WEB-DL.DD5.1.x264-TVS.de.srt",
            sonarr_series_id=8,
            sonarr_episode_id=201,
            series_title="Dark",
            season=1,
            episode=1,
            episode_title="Geheimnisse",
        ),
    )
    assert [path for _, path, _ in fake.reads] == [
        "episodes/history",
        "system/status",
        "episodes/history",
    ]
    assert fake.reads[2] == ("GET", "episodes/history", {"episodeid": "201"})


def history_of(*, parsed_timestamp: str, **fields: object) -> dict[str, Any]:
    entry = {**fixture("movies_history")["data"][0], "parsed_timestamp": parsed_timestamp}
    return {"data": [{**entry, **fields}], "total": 1}


async def test_summer_time_of_the_host_counts(bazarr: Bazarr, fake: FakeBazarr) -> None:
    fake.answer("GET", "movies/history", 200, history_of(parsed_timestamp="07/01/26 12:00:00"))

    (entry,) = (await bazarr.movie_history()).items

    assert entry.occurred_at == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize("zone", ["Undefined", "Exception while getting time zone name.", None])
async def test_a_host_without_a_known_zone_is_read_as_utc(
    bazarr: Bazarr, fake: FakeBazarr, caplog: pytest.LogCaptureFixture, zone: str | None
) -> None:
    status = fixture("system_status")
    status["data"]["timezone"] = zone
    fake.answer("GET", "system/status", 200, status)

    with caplog.at_level(logging.WARNING, logger="filmarr.integrations.subtitles.bazarr"):
        page = await bazarr.movie_history(page_size=1)

    assert page.items[0].occurred_at == datetime(2026, 12, 10, 1, 45, 31, tzinfo=UTC)
    assert "times of its history are read as UTC" in caplog.text


async def test_history_entries_bazarr_fills_only_half(bazarr: Bazarr, fake: FakeBazarr) -> None:
    nothing = {"name": None, "code2": None, "code3": None, "forced": None, "hi": None}
    fake.answer(
        "GET",
        "movies/history",
        200,
        history_of(
            parsed_timestamp="12/10/26 01:45:31",
            action=9,
            language=nothing,
            score="91.67%",
            description=None,
        ),
    )

    (entry,) = (await bazarr.movie_history()).items

    assert (entry.action, entry.language, entry.description) == (SubtitleAction.UNKNOWN, None, "")
    assert entry.score == pytest.approx(0.9167)


async def test_a_time_in_another_form_is_an_unexpected_answer(
    bazarr: Bazarr, fake: FakeBazarr
) -> None:
    fake.answer("GET", "movies/history", 200, history_of(parsed_timestamp="10.12.2026 01:45:31"))

    with pytest.raises(IntegrationResponseError) as caught:
        await bazarr.movie_history()

    assert str(caught.value) == "Bazarr: unexpected time in the history"


# ----------------------------------------------------------------------------- searches


async def test_search_for_everything_a_film_misses(bazarr: Bazarr, fake: FakeBazarr) -> None:
    await bazarr.search_movie(41)

    assert fake.orders == [("PATCH", "movies", {"radarrid": "41", "action": "search-missing"})]
    assert fake.read_timeouts["movies"] == SEARCH_TIMEOUT.read == 180.0


async def test_search_for_one_language_of_a_film(bazarr: Bazarr, fake: FakeBazarr) -> None:
    await bazarr.search_movie(41, language=SubtitleLanguage(code="de", forced=True))
    await bazarr.search_movie(41, language=SubtitleLanguage(code="en", hearing_impaired=True))

    assert fake.orders == [
        (
            "PATCH",
            "movies/subtitles",
            {"radarrid": "41", "language": "de", "forced": "True", "hi": "False"},
        ),
        (
            "PATCH",
            "movies/subtitles",
            {"radarrid": "41", "language": "en", "forced": "False", "hi": "True"},
        ),
    ]


async def test_search_for_a_whole_series(bazarr: Bazarr, fake: FakeBazarr) -> None:
    await bazarr.search_series(3)

    assert fake.orders == [("PATCH", "series", {"seriesid": "3", "action": "search-missing"})]


async def test_an_episode_is_searched_language_by_language(
    bazarr: Bazarr, fake: FakeBazarr
) -> None:
    # Bazarr has no call for all missing languages of one episode.
    await bazarr.search_episode(110)

    episode = {"seriesid": "3", "episodeid": "110", "forced": "False", "hi": "False"}
    assert fake.orders == [
        ("PATCH", "episodes/subtitles", {**episode, "language": "de"}),
        ("PATCH", "episodes/subtitles", {**episode, "language": "en"}),
    ]


async def test_search_for_one_language_of_an_episode(bazarr: Bazarr, fake: FakeBazarr) -> None:
    await bazarr.search_episode(201, language=SubtitleLanguage(code="fr"))

    assert fake.orders == [
        (
            "PATCH",
            "episodes/subtitles",
            {
                "seriesid": "8",
                "episodeid": "201",
                "language": "fr",
                "forced": "False",
                "hi": "False",
            },
        )
    ]


async def test_an_episode_that_misses_nothing_gets_no_order(
    bazarr: Bazarr, fake: FakeBazarr
) -> None:
    await bazarr.search_episode(201)

    assert fake.orders == []


@pytest.mark.parametrize(
    ("order", "reason"),
    [
        (lambda bazarr, hit: bazarr.search_movie(999), "Movie not found"),
        (lambda bazarr, hit: bazarr.search_movie(999, language=GERMAN), "Movie not found"),
        (lambda bazarr, hit: bazarr.search_series(999), "Series not found"),
        (lambda bazarr, hit: bazarr.search_episode(999), "Episode not found"),
        (lambda bazarr, hit: bazarr.search_episode(999, language=GERMAN), "Episode not found"),
        (lambda bazarr, hit: bazarr.download_movie_subtitle(999, hit), "Movie not found"),
        (lambda bazarr, hit: bazarr.download_episode_subtitle(999, hit), "Episode not found"),
    ],
)
async def test_orders_for_titles_bazarr_does_not_know_are_refused(
    bazarr: Bazarr,
    fake: FakeBazarr,
    order: Callable[[Bazarr, SubtitleCandidate], Awaitable[None]],
    reason: str,
) -> None:
    # Bazarr itself would take the order, answer with success and drop it later.
    (hit,) = await bazarr.find_episode_subtitles(201)

    with pytest.raises(SubtitleRequestRefusedError) as caught:
        await order(bazarr, hit)

    assert (caught.value.reason, caught.value.status_code) == (reason, 404)
    assert str(caught.value) == f"Bazarr: {reason}"
    assert fake.orders == []


# ------------------------------------------------------------------------ manual search


async def test_the_providers_are_asked_for_a_film(bazarr: Bazarr, fake: FakeBazarr) -> None:
    embedded, online = await bazarr.find_movie_subtitles(12)

    assert embedded == SubtitleCandidate(
        provider="embeddedsubtitles",
        language=SubtitleLanguage(code="en"),
        score=1.0,
        release_names=("Arrival.2016.1080p.BluRay.x264-SPARKS.en.srt", "Duration: 0:00:04"),
        # The provider reads the video file and names its path, which is no page to open.
        url=None,
        matches=("hash", "hearing_impaired"),
        handle=EMBEDDED_HIT,
    )
    assert online == SubtitleCandidate(
        provider="opensubtitlescom",
        language=SubtitleLanguage(code="de", hearing_impaired=True),
        score=0.91,
        release_names=("Arrival.2016.1080p.BluRay.x264-GECKOS", "Arrival 2016 BDRip"),
        uploader="untertitel-fan",
        url="https://www.opensubtitles.com/de/subtitles/arrival-2016-de",
        matches=("title", "year", "source", "resolution", "video_codec", "audio_codec"),
        misses=("release_group", "streaming_service"),
        handle=ONLINE_HIT,
    )
    assert fake.reads == [("GET", "providers/movies", {"radarrid": "12"})]
    assert fake.read_timeouts["providers/movies"] == 180.0


async def test_a_hit_for_a_film_is_loaded(bazarr: Bazarr, fake: FakeBazarr) -> None:
    _, online = await bazarr.find_movie_subtitles(12)

    await bazarr.download_movie_subtitle(12, online)

    assert fake.orders == [
        (
            "POST",
            "providers/movies",
            {
                "radarrid": "12",
                "hi": "True",
                "forced": "False",
                "original_format": "False",
                "provider": "opensubtitlescom",
                "subtitle": ONLINE_HIT,
            },
        )
    ]
    assert fake.read_timeouts["providers/movies"] == 180.0


async def test_a_hit_for_an_episode_is_found_and_loaded(bazarr: Bazarr, fake: FakeBazarr) -> None:
    (hit,) = await bazarr.find_episode_subtitles(201)

    await bazarr.download_episode_subtitle(201, hit)

    assert (hit.provider, hit.language, hit.score) == (
        "embeddedsubtitles",
        SubtitleLanguage(code="de"),
        1.0,
    )
    assert fake.reads[0] == ("GET", "providers/episodes", {"episodeid": "201"})
    assert fake.orders == [
        (
            "POST",
            "providers/episodes",
            {
                "seriesid": "8",
                "episodeid": "201",
                "hi": "False",
                "forced": "False",
                "original_format": "False",
                "provider": "embeddedsubtitles",
                "subtitle": EPISODE_HIT,
            },
        )
    ]


async def test_no_hits_is_an_empty_list(bazarr: Bazarr, fake: FakeBazarr) -> None:
    fake.answer("GET", "providers/movies", 200, {"data": []})

    assert await bazarr.find_movie_subtitles(12) == ()


# ----------------------------------------------------------------------------- refusals


async def test_what_bazarr_refuses_arrives_with_its_reason(bazarr: Bazarr) -> None:
    with pytest.raises(SubtitleRequestRefusedError) as unknown:
        await bazarr.find_movie_subtitles(999)
    with pytest.raises(SubtitleRequestRefusedError) as no_file:
        await bazarr.find_movie_subtitles(55)

    assert str(unknown.value) == "Bazarr: Movie not found (HTTP 404)"
    assert (unknown.value.reason, unknown.value.status_code) == ("Movie not found", 404)
    # Bazarr sends this one as HTTP 500. It is an answer and no outage.
    assert str(no_file.value) == "Bazarr: Movie file not found. Path mapping issue? (HTTP 500)"
    assert no_file.value.status_code == 500
    assert not isinstance(no_file.value, IntegrationUnavailableError)


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (500, "All providers are throttled", "All providers are throttled"),
        (400, "Unknown action", "Unknown action"),
        (
            400,
            {
                "errors": {"language": "Language code2"},
                "message": "Input payload validation failed",
            },
            "Input payload validation failed",
        ),
        (500, "  Too \n many\twords  ", "Too many words"),
        (500, "no " * 200, ("no " * 67)[:200]),
    ],
)
async def test_refusals_of_orders(
    bazarr: Bazarr, fake: FakeBazarr, status: int, body: object, reason: str
) -> None:
    fake.answer("PATCH", "movies", status, body)

    with pytest.raises(SubtitleRequestRefusedError) as caught:
        await bazarr.search_movie(41)

    assert caught.value.reason == reason
    assert str(caught.value) == f"Bazarr: {reason} (HTTP {status})"


@pytest.mark.parametrize(
    ("status", "body", "error", "message"),
    [
        # A crash of Bazarr, in the form of its web framework.
        (
            500,
            {"message": "Internal Server Error"},
            IntegrationUnavailableError,
            "Bazarr: server error (HTTP 500)",
        ),
        (
            502,
            "<html><h1>502 Bad Gateway</h1></html>",
            IntegrationUnavailableError,
            "Bazarr: server error (HTTP 502)",
        ),
        (
            404,
            "<html><h1>404 Not Found</h1></html>",
            IntegrationResponseError,
            "Bazarr: unexpected HTTP 404",
        ),
        (500, "", IntegrationUnavailableError, "Bazarr: server error (HTTP 500)"),
        (500, ["a", "list"], IntegrationUnavailableError, "Bazarr: server error (HTTP 500)"),
    ],
)
async def test_an_error_without_a_sentence_of_bazarr_stays_what_it_is(
    bazarr: Bazarr,
    fake: FakeBazarr,
    status: int,
    body: object,
    error: type[IntegrationError],
    message: str,
) -> None:
    fake.answer("GET", "providers/movies", status, body)

    with pytest.raises(IntegrationError) as caught:
        await bazarr.find_movie_subtitles(12)

    assert type(caught.value) is error
    assert str(caught.value) == message


async def test_the_key_shows_neither_in_an_error_nor_in_the_log(
    fake: FakeBazarr, caplog: pytest.LogCaptureFixture
) -> None:
    # Bazarr does not repeat the key. The sentence is still its own and not ours.
    fake.answer("GET", "providers/movies", 500, f"key {API_KEY} is not allowed to do this")
    fake.answer("GET", "movies/wanted", 200, {"data": [{"radarrId": API_KEY}]})

    with caplog.at_level(logging.DEBUG):
        async with build_adapter(config(), transport=httpx.MockTransport(fake)) as adapter:
            assert isinstance(adapter, Bazarr)
            with pytest.raises(SubtitleRequestRefusedError) as refused:
                await adapter.find_movie_subtitles(12)
            with pytest.raises(IntegrationResponseError) as unexpected:
                await adapter.wanted_movies()

    assert refused.value.reason == "key *** is not allowed to do this"
    assert API_KEY not in str(refused.value)
    assert API_KEY not in str(unexpected.value)
    assert API_KEY not in repr(adapter.config)
    assert "unexpected answer to movies/wanted" in caplog.text
    assert API_KEY not in caplog.text


# ---------------------------------------------------------- jobs, languages, profiles


async def test_the_queue_shows_what_became_of_searches(bazarr: Bazarr) -> None:
    jobs = await bazarr.jobs()

    assert [(job.id, job.state, job.progress, job.message) for job in jobs] == [
        (12, SubtitleJobState.RUNNING, pytest.approx(1 / 3), "Severance - S01E02 - Half Loop"),
        (13, SubtitleJobState.PENDING, None, ""),
        (14, SubtitleJobState.PENDING, None, ""),
        (11, SubtitleJobState.FAILED, None, ""),
        (2, SubtitleJobState.COMPLETED, 1.0, "No subtitles found"),
        (9, SubtitleJobState.COMPLETED, 1.0, "1 subtitle(s) downloaded"),
        (1, SubtitleJobState.COMPLETED, None, ""),
    ]
    assert jobs[0].name == "Downloading missing subtitles for Severance"
    assert jobs[0].updated_at == datetime(2026, 12, 10, 0, 50, 3, 118204, tzinfo=UTC)


async def test_a_job_in_a_state_nobody_knows_yet(bazarr: Bazarr, fake: FakeBazarr) -> None:
    fake.answer("GET", "system/jobs", 200, {"data": [{"job_id": 3, "status": "paused"}]})

    (job,) = await bazarr.jobs()

    assert (job.state, job.name, job.updated_at) == (SubtitleJobState.UNKNOWN, "", None)


async def test_a_bazarr_without_a_queue_says_so(bazarr: Bazarr, fake: FakeBazarr) -> None:
    # Before 1.6 there was no queue. Bazarr answers such a path with its web page.
    fake.missing.add("system/jobs")

    with pytest.raises(IntegrationResponseError) as caught:
        await bazarr.jobs()

    assert str(caught.value) == "Bazarr: response is not valid JSON"


async def test_languages(bazarr: Bazarr) -> None:
    enabled = await bazarr.languages()
    everything = await bazarr.languages(only_enabled=False)

    assert enabled == (
        Language(code="en", name="English", code3="eng", enabled=True),
        Language(code="de", name="German", code3="deu", enabled=True),
    )
    assert [language.code for language in everything] == ["zt", "nl", "en", "fr", "de", "pb"]
    assert everything[-1] == Language(code="pb", name="Portuguese (Brazil)", code3="pob")


async def test_language_profiles(bazarr: Bazarr) -> None:
    both, forced_and_hi, english_is_enough = await bazarr.language_profiles()

    assert both == LanguageProfile(
        id=1,
        name="Deutsch und Englisch",
        items=(
            LanguageProfileItem(id=1, language=SubtitleLanguage(code="de")),
            LanguageProfileItem(id=2, language=SubtitleLanguage(code="en")),
        ),
    )
    assert [item.language for item in forced_and_hi.items] == [
        SubtitleLanguage(code="de", forced=True),
        SubtitleLanguage(code="en", hearing_impaired=True),
    ]
    assert (forced_and_hi.cutoff_item_id, forced_and_hi.cutoff_any) == (2, False)
    assert (english_is_enough.cutoff_item_id, english_is_enough.cutoff_any) == (None, True)
    assert english_is_enough.items == (
        LanguageProfileItem(
            id=1,
            language=SubtitleLanguage(code="en"),
            hearing_impaired_excluded=True,
            audio_exclude=True,
        ),
        LanguageProfileItem(id=2, language=SubtitleLanguage(code="de"), audio_only_include=True),
    )


async def test_a_list_in_another_shape_is_an_unexpected_answer(
    bazarr: Bazarr, fake: FakeBazarr, caplog: pytest.LogCaptureFixture
) -> None:
    fake.answer("GET", "system/languages", 200, {"data": "not a list"})
    fake.answer("GET", "episodes/wanted", 200, {"data": [{"sonarrSeriesId": "three"}]})

    with pytest.raises(IntegrationResponseError) as languages:
        await bazarr.languages()
    with (
        caplog.at_level(logging.WARNING, logger="filmarr.integrations.subtitles.bazarr"),
        pytest.raises(IntegrationResponseError) as episodes,
    ):
        await bazarr.wanted_episodes()

    assert str(languages.value) == "Bazarr: unexpected answer to system/languages"
    assert str(episodes.value) == "Bazarr: unexpected answer to episodes/wanted"
    # The log names the field, so the next version of Bazarr is quickly understood.
    assert "data.0.sonarrSeriesId" in caplog.text
    assert "three" not in caplog.text
