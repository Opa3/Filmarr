"""The tools of the chat agent (core/hermes/tools.py) against Seerr, Radarr and Sonarr fakes."""

import copy
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.core.hermes import HermesTools, ToolError
from filmarr.core.hermes.follow import FOLLOW_EVENT
from filmarr.db.models.connections import ConnectionState
from filmarr.db.models.events import Event
from filmarr.integrations.base import ServiceKind
from tests.hermes.support import (
    ACCOUNT,
    JELLYFIN_WEB,
    OTHER,
    FakeServices,
    created,
    movie,
    request,
    store_connection,
)
from tests.integrations.managers.support import FakeArr
from tests.integrations.managers.support import fixture as arr_fixture
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused

DUNE = 438631
DUNE_2 = 693134
WUESTENPLANET = 841
SEVERANCE = 95396


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/search", fixture("search"))
    return fake


@pytest.fixture
def services(seerr: FakeSeerr) -> FakeServices:
    return FakeServices(seerr=seerr, jellyfin=True)


@pytest.fixture
async def tools(app: FastAPI, services: FakeServices) -> HermesTools:
    await app.state.settings_store.update("hermes", {"seerr_user_id": ACCOUNT})
    return HermesTools(
        session_factory=app.state.session_factory,
        settings_store=app.state.settings_store,
        services=lambda: services,
    )


async def _events(app: FastAPI) -> list[Event]:
    async with app.state.session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type.startswith("action.")).order_by(Event.id)
        )
        return list(found)


async def _follows(app: FastAPI) -> list[Event]:
    async with app.state.session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type == FOLLOW_EVENT).order_by(Event.id)
        )
        return list(found)


# ---------------------------------------------------------------------------------- search


async def test_each_hit_says_whether_it_is_there_requested_or_can_be_requested(
    tools: HermesTools, seerr: FakeSeerr
) -> None:
    answer = await tools.call("search_media", {"query": "Dune"})

    # People and collections Seerr finds are left out.
    assert answer["text"] == "5 Treffer zu „Dune“."
    hits = answer["results"]
    assert [(hit["kind"], hit["tmdb_id"], hit["state"]) for hit in hits] == [
        ("movie", DUNE, "available"),
        ("movie", DUNE_2, "requested"),
        ("movie", WUESTENPLANET, "not_requested"),
        ("series", 90228, "not_requested"),
        ("movie", 990002, "not_requested"),
    ]
    assert hits[0]["text"] == "„Dune“ (Film, 2021) ist schon in Jellyfin."
    assert hits[0]["jellyfin_url"] == f"{JELLYFIN_WEB}?id=c3d4e5f6071829304a5b6c7d8e9f0a1b"
    assert hits[1]["text"] == "„Dune: Part Two“ (Film, 2024) ist schon angefragt."
    assert hits[2]["original_title"] == "Dune"
    assert hits[3]["text"] == "„Dune: Prophecy“ (Serie, 2024) lässt sich anfragen."
    assert "jellyfin_url" not in hits[1]
    assert seerr.called("GET", "/search")[0].query == {
        "query": "Dune",
        "page": "1",
        "language": "de",
    }


async def test_a_search_can_be_narrowed_to_series_and_to_fewer_hits(tools: HermesTools) -> None:
    series = await tools.call("search_media", {"query": "Dune", "kind": "series"})
    first = await tools.call("search_media", {"query": "Dune", "limit": 1})

    assert [hit["title"] for hit in series["results"]] == ["Dune: Prophecy"]
    assert [hit["title"] for hit in first["results"]] == ["Dune"]


async def test_without_jellyfin_a_hit_has_no_link(app: FastAPI, seerr: FakeSeerr) -> None:
    tools = HermesTools(
        session_factory=app.state.session_factory,
        settings_store=app.state.settings_store,
        services=lambda: FakeServices(seerr=seerr),
    )

    answer = await tools.call("search_media", {"query": "Dune"})

    assert answer["results"][0]["state"] == "available"
    assert "jellyfin_url" not in answer["results"][0]


async def test_sentences_and_titles_come_in_the_language_of_the_settings(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    await app.state.settings_store.update("hermes", {"language": "en"})
    seerr.on("GET", "/search", {**fixture("search"), "results": []})

    nothing = await tools.call("search_media", {"query": "Nichts"})

    assert nothing == {"text": "Seerr finds nothing for “Nichts”.", "results": []}
    assert seerr.called("GET", "/search")[0].query["language"] == "en"


async def test_without_seerr_the_agent_hears_where_to_connect_it(app: FastAPI) -> None:
    tools = HermesTools(
        session_factory=app.state.session_factory,
        settings_store=app.state.settings_store,
        services=FakeServices,
    )

    with pytest.raises(ToolError, match=r"Seerr ist in Filmarr nicht verbunden"):
        await tools.call("search_media", {"query": "Dune"})


async def test_a_failing_seerr_becomes_a_sentence(tools: HermesTools, seerr: FakeSeerr) -> None:
    seerr.on("GET", "/search", refused(503, "TMDB is down"))

    with pytest.raises(ToolError, match=r"^Seerr hat nicht geantwortet wie erwartet: "):
        await tools.call("search_media", {"query": "Dune"})


async def test_wrong_arguments_and_unknown_tools_are_refused(tools: HermesTools) -> None:
    with pytest.raises(ToolError, match=r"Invalid arguments: query"):
        await tools.call("search_media", {"query": "D"})
    with pytest.raises(ToolError, match=r"Invalid arguments: arguments: .*a film has no seasons"):
        await tools.call("request_media", {"kind": "movie", "tmdb_id": 1, "seasons": [1]})
    with pytest.raises(ToolError, match=r"Invalid arguments: page"):
        await tools.call("search_media", {"query": "Dune", "page": 2})
    with pytest.raises(ToolError, match=r"Unknown tool: delete_media"):
        await tools.call("delete_media", {})


# --------------------------------------------------------------------------------- request


async def test_a_film_is_requested_for_the_account_and_approved_at_once(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    seerr.on("GET", "/request/45", request("request_movie", 45, by=ACCOUNT, status=2))

    answer = await tools.call("request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET})

    post = seerr.called("POST", "/request")[0]
    assert post.body == {
        "mediaType": "movie",
        "mediaId": WUESTENPLANET,
        "is4k": False,
        "userId": ACCOUNT,
    }
    assert post.acting_user is None  # the owner of the key asks: approved at once
    assert answer["result"] == "requested"
    assert answer["text"] == (
        "„Der Wüstenplanet“ (Film, 1984) ist angefragt und freigegeben. Radarr sucht jetzt danach."
    )
    assert answer["request"]["request_id"] == 45
    assert answer["request"]["status"] == "approved"
    assert answer["title"] == {
        "kind": "movie",
        "tmdb_id": WUESTENPLANET,
        "title": "Der Wüstenplanet",
        "year": 1984,
        "state": "not_requested",
    }
    [event] = await _events(app)
    assert (event.event_type, event.actor) == ("action.request_created", "hermes")
    assert event.message == "Hermes hat „Der Wüstenplanet“ (Film) in Seerr angefragt"
    assert event.data == {
        "request_id": 45,
        "kind": "movie",
        "tmdb_id": WUESTENPLANET,
        "title": "Der Wüstenplanet",
        "seerr_user_id": ACCOUNT,
    }
    # Filmarr does not know the film yet: the agent follows it by kind and TMDB id.
    assert answer["followed"] is True
    [follow] = await _follows(app)
    assert (follow.actor, follow.title_id) == ("hermes", None)
    assert follow.message == "Hermes meldet, was aus „Der Wüstenplanet“ (Film) wird"
    assert follow.data["reason"] == "requested"


async def test_a_request_says_that_filmarr_will_report_only_with_reports_on(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    await app.state.settings_store.update("hermes_reports", {"enabled": True})
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    seerr.on("GET", "/request/45", request("request_movie", 45, by=ACCOUNT, status=2))

    answer = await tools.call("request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET})

    # With reports off (the test above) the sentence is missing.
    assert answer["text"].endswith(
        "Radarr sucht jetzt danach. Filmarr meldet sich, sobald es da ist."
    )


async def test_a_request_seerr_lets_wait_is_approved_by_filmarr(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    waiting = request("request_movie", 45, by=ACCOUNT, status=1)
    approved = request("request_movie", 45, by=ACCOUNT, status=2)
    seerr.on("GET", "/request/45", waiting, waiting, approved)
    seerr.on("POST", "/request/45/approve", {})

    answer = await tools.call("request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET})

    assert len(seerr.called("POST", "/request/45/approve")) == 1
    assert answer["request"]["status"] == "approved"
    assert [event.event_type for event in await _events(app)] == [
        "action.request_created",
        "action.request_approved",
    ]


async def test_when_approving_fails_the_answer_says_the_request_waits(
    tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    seerr.on("GET", "/request/45", request("request_movie", 45, by=ACCOUNT, status=1))
    seerr.on("POST", "/request/45/approve", refused(403, "You do not have permission"))

    answer = await tools.call("request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET})

    assert answer["result"] == "requested"
    assert answer["text"].startswith(
        "„Der Wüstenplanet“ (Film, 1984) ist angefragt, wartet aber in Seerr auf eine Freigabe: "
    )


async def test_a_film_in_jellyfin_is_not_requested_again(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/movie/{DUNE}", fixture("movie"))

    answer = await tools.call("request_media", {"kind": "movie", "tmdb_id": DUNE})

    assert answer["result"] == "available"
    assert answer["text"] == "„Dune“ (Film, 2021) ist schon in Jellyfin, anfragen ist nicht nötig."
    assert answer["title"]["jellyfin_url"].startswith(JELLYFIN_WEB)
    assert seerr.called("POST", "/request") == []
    assert "followed" not in answer
    assert await _follows(app) == []


async def test_a_film_asked_for_already_names_the_open_request(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    open_request = request("request_movie", 44, by=OTHER, status=2)
    seerr.on(
        "GET",
        f"/movie/{DUNE_2}",
        movie(DUNE_2, "Dune: Part Two", status=3, requests=[open_request]),
    )

    answer = await tools.call("request_media", {"kind": "movie", "tmdb_id": DUNE_2})

    assert answer["result"] == "already_requested"
    assert answer["request"]["request_id"] == 44
    assert answer["text"].endswith("ist schon angefragt, eine neue Anfrage braucht es nicht.")
    assert seerr.called("POST", "/request") == []
    # Somebody else asked for it: the agent follows it all the same, to report what comes.
    assert answer["followed"] is True
    [follow] = await _follows(app)
    assert follow.data == {
        "kind": "movie",
        "tmdb_id": DUNE_2,
        "name": "Dune: Part Two",
        "reason": "requested",
    }


async def test_a_series_with_every_season_asked_for_needs_nothing_new(
    tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/tv/{SEVERANCE}", fixture("tv"))
    seerr.on("POST", "/request", {"message": "No seasons available to request"}, status=202)

    answer = await tools.call("request_media", {"kind": "series", "tmdb_id": SEVERANCE})

    assert answer["result"] == "nothing_to_request"
    assert answer["text"] == (
        "Für „Severance“ (Serie, 2022) ist schon alles angefragt oder da, was angefragt werden "
        "sollte."
    )
    assert seerr.called("POST", "/request")[0].body["seasons"] == "all"


async def test_single_seasons_of_a_series(tools: HermesTools, seerr: FakeSeerr) -> None:
    seerr.on("GET", f"/tv/{SEVERANCE}", fixture("tv"))
    seerr.on("POST", "/request", created(43))
    seerr.on("GET", "/request/43", request("request_series", 43, by=ACCOUNT, status=2))

    answer = await tools.call(
        "request_media", {"kind": "series", "tmdb_id": SEVERANCE, "seasons": [2, 1]}
    )

    assert seerr.called("POST", "/request")[0].body["seasons"] == [1, 2]
    assert answer["text"] == (
        "„Severance“ (Serie, 2022), Staffel 1 und 2, ist angefragt und freigegeben. "
        "Sonarr sucht jetzt danach."
    )
    assert answer["request"]["seasons"] == [1, 2]


@pytest.mark.parametrize(
    ("message", "sentence"),
    [
        (
            "You do not have permission to make movie requests.",
            "Das Seerr-Konto des Agenten darf „Der Wüstenplanet“ (Film, 1984) nicht anfragen.",
        ),
        ("Movie Quota exceeded.", "Das Seerr-Konto des Agenten hat sein Kontingent erreicht."),
    ],
)
async def test_when_seerr_says_no_the_agent_gets_a_sentence(
    tools: HermesTools, seerr: FakeSeerr, message: str, sentence: str
) -> None:
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", refused(403, message))

    with pytest.raises(ToolError) as caught:
        await tools.call("request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET})

    assert str(caught.value) == sentence


async def test_without_an_account_nothing_is_requested(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    await app.state.settings_store.update("hermes", {"seerr_user_id": None})

    with pytest.raises(ToolError, match=r"kein Seerr-Konto für die Anfragen des Agenten"):
        await tools.call("request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET})
    with pytest.raises(ToolError, match=r"kein Seerr-Konto"):
        await tools.call("cancel_request", {"request_id": 44})

    assert [call for call in seerr.calls if call.path != "/status"] == []


# ---------------------------------------------------------------------------------- cancel


def _radarr(*, monitored: bool = True, has_file: bool = False) -> FakeArr:
    found = {**arr_fixture(ServiceKind.RADARR, "movie_single")}
    found.update({"tmdbId": DUNE_2, "monitored": monitored, "hasFile": has_file})
    if not has_file:
        found.pop("movieFile", None)
    fake = FakeArr(ServiceKind.RADARR)
    fake.on("GET", "/movie", [found])
    fake.on("PUT", "/movie/editor", status=202)
    return fake


def _sonarr() -> FakeArr:
    series = copy.deepcopy(arr_fixture(ServiceKind.SONARR, "series_single"))
    series["tvdbId"] = 371980
    fake = FakeArr(ServiceKind.SONARR)
    fake.on("GET", "/series", [series])
    fake.on("GET", "/series/5", series)
    fake.on("PUT", "/series/5", lambda request: httpx.Response(202, content=request.content))
    return fake


async def test_cancelling_a_film_removes_the_request_and_radarr_stops_looking(
    app: FastAPI, tools: HermesTools, services: FakeServices, seerr: FakeSeerr
) -> None:
    radarr = services.fake_radarr = _radarr()
    seerr.on("GET", "/request/44", request("request_movie", 44, by=ACCOUNT, status=2, media=3))
    seerr.on("GET", f"/movie/{DUNE_2}", movie(DUNE_2, "Dune: Part Two", status=3))
    seerr.on("DELETE", "/request/44", status=204)

    answer = await tools.call("cancel_request", {"request_id": 44})

    assert len(seerr.called("DELETE", "/request/44")) == 1
    editor = [request for request in radarr.requests if request.method == "PUT"]
    assert [httpx.Response(200, content=call.content).json() for call in editor] == [
        {"movieIds": [14], "monitored": False}
    ]
    assert answer == {
        "result": "cancelled",
        "text": (
            "Die Anfrage für „Dune: Part Two“ (Film, 2024) ist abgebrochen. Radarr sucht nicht "
            "weiter danach. Ein Download, der schon läuft, läuft zu Ende."
        ),
        "title": {
            "kind": "movie",
            "tmdb_id": DUNE_2,
            "title": "Dune: Part Two",
            "year": 2024,
            "state": "requested",
        },
        "request_id": 44,
    }
    assert [(event.event_type, event.actor) for event in await _events(app)] == [
        ("action.request_cancelled", "hermes"),
        ("action.monitoring_stopped", "hermes"),
    ]


async def test_cancelling_a_series_stops_only_the_seasons_that_have_not_arrived(
    tools: HermesTools, services: FakeServices, seerr: FakeSeerr
) -> None:
    sonarr = services.fake_sonarr = _sonarr()
    seerr.on("GET", "/request/43", request("request_series", 43, by=ACCOUNT, status=2))
    seerr.on("GET", f"/tv/{SEVERANCE}", fixture("tv"))
    seerr.on("DELETE", "/request/43", status=204)

    answer = await tools.call("cancel_request", {"request_id": 43})

    [put] = [request for request in sonarr.requests if request.method == "PUT"]
    seasons = httpx.Response(200, content=put.content).json()["seasons"]
    # Season 1 is in Jellyfin already and stays watched; season 2 has not arrived.
    assert [(season["seasonNumber"], season["monitored"]) for season in seasons] == [
        (0, False),
        (1, True),
        (2, False),
    ]
    assert answer["text"] == (
        "Die Anfrage für „Severance“ (Serie, 2022) ist abgebrochen. Sonarr sucht für Staffel 2 "
        "nicht weiter. Ein Download, der schon läuft, läuft zu Ende."
    )


async def test_without_radarr_the_answer_says_it_goes_on_there(
    tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", "/request/44", request("request_movie", 44, by=ACCOUNT, status=2, media=3))
    seerr.on("GET", f"/movie/{DUNE_2}", movie(DUNE_2, "Dune: Part Two", status=3))
    seerr.on("DELETE", "/request/44", status=204)

    answer = await tools.call("cancel_request", {"request_id": 44})

    assert answer["text"].endswith(
        "abgebrochen. Radarr ist in Filmarr nicht verbunden, dort läuft der Titel weiter."
    )


@pytest.mark.parametrize(
    ("by", "status", "media", "error"),
    [
        (
            OTHER,
            2,
            3,
            "Die Anfrage 44 gehört nicht zum Seerr-Konto des Agenten, die bricht er nicht ab.",
        ),
        (ACCOUNT, 3, 1, "Die Anfrage 44 wurde abgelehnt, es gibt nichts abzubrechen."),
        (
            ACCOUNT,
            5,
            5,
            "„Dune: Part Two“ (Film, 2024) ist schon da, abbrechen geht dann nicht mehr.",
        ),
    ],
)
async def test_the_agent_cancels_only_its_own_open_requests(
    tools: HermesTools, seerr: FakeSeerr, by: int, status: int, media: int, error: str
) -> None:
    seerr.on("GET", "/request/44", request("request_movie", 44, by=by, status=status, media=media))
    seerr.on("GET", f"/movie/{DUNE_2}", movie(DUNE_2, "Dune: Part Two", status=media))

    with pytest.raises(ToolError) as caught:
        await tools.call("cancel_request", {"request_id": 44})

    assert str(caught.value) == error
    assert seerr.called("DELETE", "/request/44") == []


async def test_with_interventions_allowed_the_operator_cancels_any_open_request(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    await app.state.settings_store.update("hermes", {"decisions": True, "seerr_user_id": None})
    seerr.on("GET", "/request/44", request("request_movie", 44, by=OTHER, status=2, media=3))
    seerr.on("GET", f"/movie/{DUNE_2}", movie(DUNE_2, "Dune: Part Two", status=3))
    seerr.on("DELETE", "/request/44", status=204)

    answer = await tools.call("cancel_request", {"request_id": 44})

    assert answer["result"] == "cancelled"
    assert len(seerr.called("DELETE", "/request/44")) == 1


async def test_an_unknown_request_is_named(tools: HermesTools, seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/4711", refused(404, "Request not found."))

    with pytest.raises(ToolError, match=r"^In Seerr gibt es keine Anfrage 4711\.$"):
        await tools.call("cancel_request", {"request_id": 4711})


# ---------------------------------------------------------------------------------- status


async def test_the_state_of_the_services_comes_from_the_last_checks(
    app: FastAPI, tools: HermesTools
) -> None:
    factory, cipher = app.state.session_factory, app.state.cipher
    checked = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
    await store_connection(
        factory, cipher, ServiceKind.SEERR, state=ConnectionState.OK, version="3.5.2"
    )
    await store_connection(
        factory,
        cipher,
        ServiceKind.RADARR,
        state=ConnectionState.DOWN,
        checked_at=checked,
        last_ok_at=datetime(2026, 12, 10, 13, 0, tzinfo=UTC),
        last_error="Radarr: HTTP 502",
    )
    await store_connection(
        factory, cipher, ServiceKind.BAZARR, state=ConnectionState.OK, enabled=False
    )

    answer = await tools.call("service_status", {})

    assert answer["text"] == (
        "1 von 3 Diensten sind erreichbar. Radarr ist nicht erreichbar und Bazarr ist "
        "abgeschaltet. Nicht eingerichtet: Sonarr, SABnzbd, qBittorrent, Prowlarr, Jellyfin."
    )
    assert answer["services"] == [
        {"kind": "seerr", "name": "Seerr", "state": "ok", "version": "3.5.2"},
        {
            "kind": "radarr",
            "name": "Radarr",
            "state": "down",
            "checked_at": "2026-12-10T14:00:00+00:00",
            "last_ok_at": "2026-12-10T13:00:00+00:00",
            "problem": "Radarr: HTTP 502",
        },
        {"kind": "bazarr", "name": "Bazarr", "state": "disabled"},
    ]
    # Addresses and credentials stay in Filmarr.
    assert "http://" not in str(answer)


async def test_with_every_service_fine_or_none_at_all(app: FastAPI, tools: HermesTools) -> None:
    nothing = await tools.call("service_status", {})
    await store_connection(
        app.state.session_factory, app.state.cipher, ServiceKind.SEERR, state=ConnectionState.OK
    )
    one = await tools.call("service_status", {})

    assert nothing == {"text": "In Filmarr ist noch kein Dienst verbunden.", "not_set_up": _ALL}
    assert one["text"].startswith(
        "Alle verbundenen Dienste sind erreichbar. Nicht eingerichtet: Radarr,"
    )


_ALL: Any = [
    "Seerr",
    "Radarr",
    "Sonarr",
    "SABnzbd",
    "qBittorrent",
    "Prowlarr",
    "Jellyfin",
    "Bazarr",
]
