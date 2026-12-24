"""The tools for where things stand (core/hermes/status.py), read over the demo world."""

import copy
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.config import Settings
from filmarr.core.hermes import HermesTools, ToolError
from filmarr.core.hermes.follow import FOLLOW_EVENT
from filmarr.core.people.accounts import AccountRef
from filmarr.core.people.store import save_person
from filmarr.db.models.events import Event
from filmarr.db.models.people import AccountKind, HermesAccess
from filmarr.db.models.titles import TitleRequest
from filmarr.integrations.base import ServiceKind
from tests.hermes.support import FakeServices
from tests.integrations.managers.support import FakeArr
from tests.integrations.managers.support import fixture as arr_fixture
from tests.sync.support import SyncWorld, sync_world

ALEX = 1
"""The Seerr account of the agent in the demo world."""
ANNA = 2


class WorldServices:
    """``core.hermes.Services`` over the demo world of a sync under test."""

    def __init__(self, demo: SyncWorld) -> None:
        self._demo = demo

    def _open(self, kind: ServiceKind) -> AbstractAsyncContextManager[Any]:
        config = self._demo.services.configs.get(kind)
        if config is None or kind in self._demo.services.off:
            return _missing()
        return self._demo.services.build(config)

    def seerr(self) -> AbstractAsyncContextManager[Any]:
        return self._open(ServiceKind.SEERR)

    def radarr(self) -> AbstractAsyncContextManager[Any]:
        return self._open(ServiceKind.RADARR)

    def sonarr(self) -> AbstractAsyncContextManager[Any]:
        return self._open(ServiceKind.SONARR)

    def jellyfin(self) -> AbstractAsyncContextManager[Any]:
        return self._open(ServiceKind.JELLYFIN)


@asynccontextmanager
async def _missing() -> AsyncIterator[Any]:
    raise LookupError("not connected")
    yield  # pragma: no cover


@pytest.fixture
async def demo(app: FastAPI, settings: Settings) -> SyncWorld:
    """The demo world, synced once at its start. The tests move the clock themselves."""
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    return world


@pytest.fixture
async def tools(app: FastAPI, demo: SyncWorld) -> HermesTools:
    await app.state.settings_store.update("hermes", {"seerr_user_id": ALEX})
    return HermesTools(
        session_factory=app.state.session_factory,
        settings_store=app.state.settings_store,
        services=lambda: WorldServices(demo),
        clock=demo.clock,
    )


async def _later(demo: SyncWorld, minutes: float) -> None:
    demo.clock.advance(minutes=minutes)
    await demo.make_all_due()
    await demo.all_beats()


async def _follow_events(app: FastAPI) -> list[Event]:
    async with app.state.session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type == FOLLOW_EVENT).order_by(Event.id)
        )
        return list(found)


def _titles(items: list[dict[str, Any]]) -> list[str]:
    return [item["title"] for item in items]


# --------------------------------------------------------------------------- list_requests


async def test_requests_are_found_by_the_name_of_their_title(tools: HermesTools) -> None:
    dune = await tools.call("list_requests", {"query": "dune"})
    nothing = await tools.call("list_requests", {"query": "Momo", "only": "all"})

    assert _titles(dune["requests"]) == ["Dune: Part Two"]
    assert dune["total"] == 1
    assert nothing == {
        "text": "Zu „Momo“ gibt es keine solche Anfrage.",
        "requests": [],
        "total": 0,
    }


async def test_the_open_requests_say_where_each_title_stands(tools: HermesTools) -> None:
    answer = await tools.call("list_requests", {})

    assert answer["total"] == 8
    assert _titles(answer["requests"]) == [
        "Poor Things",
        "Severance",
        "Oppenheimer",
        "Dune: Part Two",
        "The Bear",
        "Civil War",
        "Past Lives",
        "The Batman Part II",
    ]
    assert answer["text"].startswith(
        "Offene Anfragen: 8. „Poor Things“ (Film, 2023) wartet in Seerr auf Freigabe. "
        "„Severance“ (Serie, 2022) lädt (35 %). "
    )
    poor_things, severance = answer["requests"][:2]
    assert poor_things["status"] == "requested"
    assert poor_things["by_agent"] is False
    assert "progress" not in poor_things
    assert severance == {
        "request_id": 20,
        "request_status": "approved",
        "title_id": severance["title_id"],
        "kind": "series",
        "tmdb_id": 95396,
        "title": "Severance",
        "year": 2022,
        "status": "downloading",
        "progress": 0.35,
        "seasons": [2],
        "requested_by": "Alex",
        "requested_at": "2026-12-10T11:00:00+00:00",
        "by_agent": True,
        "jellyfin_url": severance["jellyfin_url"],
        "text": "„Severance“ (Serie, 2022) lädt (35 %).",
    }
    assert severance["jellyfin_url"].startswith("http://jellyfin.demo.invalid/")


async def test_requests_with_a_problem_name_it(tools: HermesTools) -> None:
    answer = await tools.call("list_requests", {"only": "problem"})

    assert answer["text"] == (
        "Anfragen mit Problem: 1. „Civil War“ (Film, 2024) ist freigegeben, aber noch nicht in "
        "Radarr oder Sonarr. Problem: Seerr konnte die Anfrage nicht an Radarr oder Sonarr geben."
    )
    assert answer["requests"][0]["problem"] == "request_failed"


async def test_all_requests_come_newest_first_and_cut_to_the_limit(tools: HermesTools) -> None:
    answer = await tools.call("list_requests", {"only": "all", "limit": 3})
    series = await tools.call("list_requests", {"only": "all", "kind": "series"})

    assert answer["total"] == 10
    assert answer["text"].startswith("Anfragen: 10. Die neuesten 3: „Poor Things“")
    assert len(answer["requests"]) == 3
    assert {item["kind"] for item in series["requests"]} == {"series"}


async def test_no_requests_is_a_sentence_too(app: FastAPI, tools: HermesTools) -> None:
    await app.state.settings_store.update("hermes", {"language": "en"})

    answer = await tools.call("list_requests", {"only": "problem", "kind": "series"})

    assert answer == {"text": "No request has a problem.", "requests": [], "total": 0}


async def _anna_and_alex(app: FastAPI) -> None:
    """The demo world's people with names in the chat; the agent tells them apart. Anna may
    only request, Alex everything."""
    async with app.state.session_factory() as session:
        for name, access, seerr_id in (
            ("Anna", HermesAccess.REQUEST, ANNA),
            ("Alex", HermesAccess.ADMIN, ALEX),
        ):
            chat = f"@{name.lower()}:example.org"
            await save_person(
                session,
                person=None,
                name=name,
                hermes=access,
                accounts=[
                    AccountRef(AccountKind.SEERR, str(seerr_id)),
                    AccountRef(AccountKind.CHAT, chat),
                ],
            )
        await session.commit()
    await app.state.settings_store.update("hermes", {"people": True})


async def test_a_person_who_only_requests_sees_only_their_own_requests(
    app: FastAPI, tools: HermesTools
) -> None:
    await _anna_and_alex(app)
    async with app.state.session_factory() as session:
        hers = set(
            await session.scalars(
                select(TitleRequest.service_id).where(TitleRequest.requested_by_id == ANNA)
            )
        )

    anna = await tools.call("list_requests", {"only": "all", "person": "@anna:example.org"})
    alex = await tools.call("list_requests", {"only": "all", "person": "@alex:example.org"})

    assert hers
    assert {item["request_id"] for item in anna["requests"]} == hers
    assert anna["total"] == len(hers)
    assert anna["text"].startswith(f"Nur die Anfragen von Anna. Anfragen: {len(hers)}.")
    assert {item["requested_by"] for item in anna["requests"]} == {"Anna"}
    assert all(item["own"] for item in anna["requests"])
    assert alex["total"] > anna["total"]
    assert {"Anna", "Alex"} <= {item["requested_by"] for item in alex["requests"]}


async def test_a_person_who_only_requests_is_not_followed(app: FastAPI, tools: HermesTools) -> None:
    await _anna_and_alex(app)
    await app.state.settings_store.update("hermes_reports", {"enabled": True})

    anna = await tools.call("get_status", {"query": "Perfect Days", "person": "@anna:example.org"})
    alex = await tools.call("get_status", {"query": "Perfect Days", "person": "@alex:example.org"})

    assert anna["followed"] is False
    assert not anna["text"].endswith("Filmarr meldet sich, sobald es da ist.")
    assert all(item["requested_by"] == "Anna" for item in anna["requests"])
    assert alex["followed"] is True
    assert len(await _follow_events(app)) == 1


# ------------------------------------------------------------------------------ get_status


async def test_the_status_of_a_series_tells_each_season_and_the_download(
    app: FastAPI, tools: HermesTools
) -> None:
    answer = await tools.call("get_status", {"query": "severance"})

    assert answer["result"] == "found"
    assert answer["text"] == (
        "„Severance“ (Serie, 2022) lädt. 13 von 19 Folgen sind da. Staffel 2 lädt. "
        "Der Download steht bei 35 %, noch etwa 11 Min."
    )
    assert answer["title"]["tvdb_id"] == 371980
    assert answer["title"]["status"] == "downloading"
    assert [step["step"] for step in answer["steps"]][:4] == [
        "requested",
        "approved",
        "found",
        "downloading",
    ]
    assert answer["seasons"][1] == {
        "season": 2,
        "status": "downloading",
        "monitored": True,
        "episodes": 10,
        "files": 4,
        "total": 10,
        "in_jellyfin": 4,
        "downloading": 6,
    }
    [download] = answer["downloads"]
    assert download["episodes"][0] == {"season": 2, "episode": 5}
    assert download["eta_seconds"] == 660
    assert download["text"] == (
        "„Severance“ (Serie, 2022), Staffel 2, Folgen 5 bis 10 lädt (35 %, noch etwa 11 Min.)."
    )
    assert answer["requests"] == [
        {
            "request_id": 20,
            "status": "approved",
            "seasons": [2],
            "requested_by": "Alex",
            "requested_at": "2026-12-10T11:00:00+00:00",
        }
    ]
    assert answer["followed"] is True


async def test_asking_about_a_title_lets_the_agent_follow_it_once(
    app: FastAPI, tools: HermesTools
) -> None:
    await app.state.settings_store.update("hermes_reports", {"enabled": True})

    answer = await tools.call("get_status", {"query": "Perfect Days"})
    await tools.call("get_status", {"tmdb_id": answer["title"]["tmdb_id"]})

    assert answer["text"].endswith("Filmarr meldet sich, sobald es da ist.")
    [event] = await _follow_events(app)
    assert event.title_id == answer["title"]["title_id"]
    assert event.actor == "hermes"
    assert event.message == "Hermes meldet, was aus „Perfect Days“ (Film) wird"
    assert event.data == {
        "kind": "movie",
        "tmdb_id": answer["title"]["tmdb_id"],
        "name": "Perfect Days",
        "reason": "asked",
    }


async def test_a_title_in_jellyfin_needs_no_promise_to_report(
    app: FastAPI, tools: HermesTools
) -> None:
    await app.state.settings_store.update("hermes_reports", {"enabled": True})

    answer = await tools.call("get_status", {"query": "Slow Horses"})

    assert (
        answer["text"] == "„Slow Horses“ (Serie, 2022) ist in Jellyfin. Staffel 5 startet am 15.12."
    )


async def test_several_titles_that_fit_are_listed_and_nothing_is_followed(
    app: FastAPI, tools: HermesTools
) -> None:
    several = await tools.call("get_status", {"query": "the"})
    unknown = await tools.call("get_status", {"query": "Matrix"})
    gone = await tools.call("get_status", {"title_id": 999})

    assert several["result"] == "several"
    assert several["text"] == (
        "Zu „the“ passen mehrere Titel: „The Batman Part II“ (Film, 2027), „The Bear“ "
        "(Serie, 2022) und „The Zone of Interest“ (Film, 2023). Welcher ist gemeint?"
    )
    assert _titles(several["titles"]) == ["The Batman Part II", "The Bear", "The Zone of Interest"]
    assert unknown == {
        "result": "unknown",
        "text": "Filmarr kennt „Matrix“ nicht. Ob es sich anfragen lässt, zeigt search_media.",
    }
    assert gone["result"] == "unknown"
    assert await _follow_events(app) == []


async def test_the_kind_narrows_the_search(tools: HermesTools) -> None:
    answer = await tools.call("get_status", {"query": "the", "kind": "series"})

    assert answer["result"] == "found"
    assert answer["title"]["title"] == "The Bear"


async def test_a_status_needs_something_to_look_for(tools: HermesTools) -> None:
    with pytest.raises(ToolError, match=r"name the title"):
        await tools.call("get_status", {"kind": "movie"})


async def test_the_status_comes_in_english_too(app: FastAPI, tools: HermesTools) -> None:
    await app.state.settings_store.update("hermes", {"language": "en"})

    answer = await tools.call("get_status", {"query": "Slow Horses"})

    assert (
        answer["text"] == "“Slow Horses” (series, 2022) is in Jellyfin. Season 5 starts on Dec 15."
    )


# ----------------------------------------------------------------------------------- queue


async def test_the_queue_puts_what_moves_first(tools: HermesTools) -> None:
    answer = await tools.call("queue", {})

    assert [item["state"] for item in answer["downloads"]] == [
        "downloading",
        "downloading",
        "downloading",
        "stalled",
        "import_blocked",
        "import_blocked",
        "failed",
    ]
    assert answer["text"].startswith(
        "Downloads: 7. „Dune: Part Two“ (Film, 2024) lädt (42 %, noch etwa 2 Std.). "
    )
    unknown = answer["downloads"][4]
    assert unknown == {
        "release": "Some.Unknown.Film.2023.1080p.WEB.h264-DEMO",
        "state": "import_blocked",
        "progress": 1.0,
        "size_bytes": 5368709120,
        "client": "SABnzbd",
        "protocol": "usenet",
        "problem_detail": "Unknown Movie",
        "text": "„Some.Unknown.Film.2023.1080p.WEB.h264-DEMO“ ist geladen, der Import wartet "
        "auf einen Menschen.",
    }
    assert answer["downloads"][-1]["text"] == "„Anatomy of a Fall“ (Film, 2023) ist fehlgeschlagen."

    first = await tools.call("queue", {"limit": 1})
    assert len(first["downloads"]) == 1
    assert first["text"].startswith("Downloads: 7. Davon hier aufgeführt: 1. „Dune: Part Two“")


# ------------------------------------------------------------------------------- whats_new


async def test_what_is_new_counts_the_new_episodes_of_a_series(
    tools: HermesTools, demo: SyncWorld
) -> None:
    before = await tools.call("whats_new", {})
    await _later(demo, 14)
    after = await tools.call("whats_new", {})
    films = await tools.call("whats_new", {"kind": "movie"})

    assert before == {
        "text": "In den letzten 7 Tagen ist nichts Neues in Jellyfin angekommen.",
        "titles": [],
    }
    assert after["text"] == (
        "Neu in Jellyfin in den letzten 7 Tagen: „Severance“ (Serie, 2022): 6 neue Folgen; "
        "„Oppenheimer“ (Film, 2023)."
    )
    severance = after["titles"][0]
    assert severance["new_episodes"] == 6
    assert severance["arrived_at"] == "2026-12-10T12:13:00+00:00"
    assert severance["jellyfin_url"].startswith("http://jellyfin.demo.invalid/")
    assert _titles(films["titles"]) == ["Oppenheimer"]


# ---------------------------------------------------------------------------- whats_coming


async def test_what_is_coming_groups_the_episodes_by_day(tools: HermesTools) -> None:
    answer = await tools.call("whats_coming", {"days": 30})

    assert answer["text"] == (
        "In den nächsten 30 Tagen: 15.12. „Slow Horses“ (Serie, 2022), Staffel 5, Folge 1; "
        "22.12. „Slow Horses“ (Serie, 2022), Staffel 5, Folge 2; 29.12. „Slow Horses“ "
        "(Serie, 2022), Staffel 5, Folge 3; 5.1. „Slow Horses“ (Serie, 2022), Staffel 5, Folge 4."
    )
    assert answer["entries"][0] == {
        "kind": "series",
        "title": "Slow Horses",
        "year": 2022,
        "tmdb_id": 95480,
        "tvdb_id": 360990,
        "date": "2026-12-15",
        "season": 5,
        "episodes": [1],
        "episode_titles": ["Episode 1"],
        "text": "15.12. „Slow Horses“ (Serie, 2022), Staffel 5, Folge 1",
    }


async def test_nothing_coming_is_a_sentence(tools: HermesTools) -> None:
    answer = await tools.call("whats_coming", {"kind": "movie"})

    assert answer == {
        "text": "In den nächsten 14 Tagen erscheint nichts, was Radarr oder Sonarr überwachen.",
    }


async def test_films_come_with_their_kind_of_release_and_a_failing_manager_is_named(
    app: FastAPI,
) -> None:
    flood = copy.deepcopy(arr_fixture(ServiceKind.RADARR, "calendar"))
    flood[0]["digitalRelease"] = "2027-03-25T00:00:00Z"
    radarr = FakeArr(ServiceKind.RADARR).on("GET", "/calendar", flood)
    sonarr = FakeArr(ServiceKind.SONARR).on("GET", "/calendar", {"message": "down"}, status=503)
    tools = HermesTools(
        session_factory=app.state.session_factory,
        settings_store=app.state.settings_store,
        services=lambda: FakeServices(radarr=radarr, sonarr=sonarr),
        clock=lambda: datetime(2027, 3, 5, 12, 0, tzinfo=UTC),
    )

    answer = await tools.call("whats_coming", {"days": 30})

    assert answer["text"].startswith(
        "In den nächsten 30 Tagen: 11.3. „Sturmflut“ (Film, 2027) im Kino; "
        "25.3. „Sturmflut“ (Film, 2027) digital. Sonarr hat nicht geantwortet: "
    )
    assert answer["text"].endswith("Sonarr: server error (HTTP 503).")
    assert [(entry["date"], entry["release"]) for entry in answer["entries"]] == [
        ("2027-03-11", "cinema"),
        ("2027-03-25", "digital"),
    ]
    assert answer["entries"][0]["tmdb_id"] == 900003
    assert radarr.query() == {
        "start": "2027-03-05T12:00:00Z",
        "end": "2027-04-04T12:00:00Z",
        "unmonitored": "false",
    }


async def test_without_radarr_and_sonarr_nothing_is_coming(app: FastAPI) -> None:
    tools = HermesTools(
        session_factory=app.state.session_factory,
        settings_store=app.state.settings_store,
        services=FakeServices,
    )

    with pytest.raises(ToolError, match=r"Weder Radarr noch Sonarr"):
        await tools.call("whats_coming", {})
