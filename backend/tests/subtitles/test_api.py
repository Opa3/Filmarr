"""The page "Untertitel" through the API (FP-16): what is missing, the providers, searching
and loading by hand."""

from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.api.v1 import subtitles as subtitles_api
from filmarr.core.subtitles.orders import Subtitles
from filmarr.db.base import utcnow
from filmarr.db.models.events import Event
from filmarr.db.models.jobs import Job
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.subtitles.base import SubtitleCandidate
from tests.subtitles.fakes import GERMAN, FakeServices
from tests.subtitles.support import Library, add_library

SUBTITLES = "/api/v1/subtitles"


@pytest.fixture
async def stopped(app: FastAPI) -> FastAPI:
    """No worker: the jobs the API queues stay in the table to be looked at."""
    await app.state.job_worker.stop()
    return app


@pytest.fixture
async def library(stopped: FastAPI) -> Library:
    return await add_library(stopped.state.session_factory)


@pytest.fixture
def services(stopped: FastAPI, library: Library, monkeypatch: pytest.MonkeyPatch) -> FakeServices:
    fake = FakeServices(ids=library.ids)
    orders = Subtitles(stopped.state.session_factory, fake)
    monkeypatch.setattr(subtitles_api, "get_subtitles", lambda context: orders)
    return fake


async def get(client: httpx.AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(f"{SUBTITLES}{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_what_is_missing_comes_longest_first_with_its_title(
    client: httpx.AsyncClient, stopped: FastAPI, library: Library
) -> None:
    async with stopped.state.session_factory() as session:
        problem = Problem(
            key=f"subtitles:{library.film}",
            kind=ProblemKind.SUBTITLES_MISSING,
            state=ProblemState.OPEN,
            title_id=library.film,
            data={},
            since=utcnow() - timedelta(days=3),
            opened_at=utcnow(),
            seen_at=utcnow(),
        )
        session.add(problem)
        await session.commit()

    page = await get(client, "")

    assert [item["name"] for item in page["items"]] == ["Shōgun", "Fallen Leaves", "Home Video"]
    shogun, leaves, home = page["items"]
    assert (shogun["kind"], shogun["service_id"], shogun["episodes_missing"]) == ("series", 3, 4)
    assert shogun["seasons"] == [{"season": 1, "episodes": 3}, {"season": 2, "episodes": 1}]
    assert shogun["title"]["id"] == library.series
    assert shogun["title"]["poster"].endswith("/poster")
    assert leaves["problem_id"] == problem.id
    assert shogun["problem_id"] is None
    assert home["title"] is None
    assert (page["total"], page["movies"], page["series"], page["episodes"]) == (3, 2, 1, 4)
    assert page["languages"] == [
        {"language": "de", "titles": 2},
        {"language": "en:forced", "titles": 1},
        {"language": "en:hi", "titles": 1},
    ]
    assert page["bazarr"] == {"id": library.bazarr, "name": "Bazarr", "link_url": "http://bazarr"}


async def test_one_title_has_its_gap_for_its_page(
    client: httpx.AsyncClient, library: Library
) -> None:
    series = await get(client, f"/titles/{library.series}")
    film = await get(client, f"/titles/{library.film}")
    unknown = await get(client, "/titles/9999")

    assert series["gap"]["service_id"] == 3
    assert series["gap"]["missing"] == ["en:forced", "de"]
    assert series["gap"]["title"]["id"] == library.series
    assert series["bazarr"]["name"] == "Bazarr"
    assert film["gap"]["kind"] == "movie"
    assert unknown == {"gap": None, "bazarr": series["bazarr"]}


async def test_the_list_can_be_narrowed_and_sorted(
    client: httpx.AsyncClient, library: Library
) -> None:
    series = await get(client, "", kind="series")
    hearing = await get(client, "", language="en:hi")
    named = await get(client, "", q="FALL")
    by_name = await get(client, "", sort="name", limit=2)

    assert [item["name"] for item in series["items"]] == ["Shōgun"]
    assert [item["name"] for item in hearing["items"]] == ["Home Video"]
    assert [item["name"] for item in named["items"]] == ["Fallen Leaves"]
    assert [item["name"] for item in by_name["items"]] == ["Fallen Leaves", "Home Video"]
    assert by_name["total"] == 3
    assert len(series["languages"]) == 3, "the counts are over everything"
    wrong = await client.get(SUBTITLES, params={"language": "german"})
    assert wrong.status_code == 422


async def test_searching_is_ordered_noted_and_looked_at_again_later(
    client: httpx.AsyncClient, stopped: FastAPI, services: FakeServices, library: Library
) -> None:
    response = await client.post(
        f"{SUBTITLES}/search", json={"kind": "series", "id": 3, "season": 1, "episode": 3}
    )

    assert response.status_code == 202, response.text
    assert response.json() == {
        "name": "Shōgun",
        "title_id": library.series,
        "episodes": [{"season": 1, "episode": 3}],
        "left_out": 0,
        "languages": ["de", "en:forced"],
    }
    assert services.bazarr_fake.calls == [("search_episode", (30103, None))]
    async with stopped.state.session_factory() as session:
        event = await session.scalar(select(Event).where(Event.event_type.like("action.%")))
        recheck = await session.scalar(select(Job).where(Job.kind == "subtitles.recheck"))
    assert event is not None and event.event_type == "action.subtitles_searched"
    assert event.actor.startswith("user:")
    assert recheck is not None


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "movie", "id": 41, "season": 1},
        {"kind": "series", "id": 3, "episode": 2},
        {"kind": "movie", "id": 41, "language": "Deutsch"},
        {"kind": "episode", "id": 30103},
    ],
)
async def test_a_search_that_does_not_fit_together_is_refused(
    client: httpx.AsyncClient, services: FakeServices, body: dict[str, Any]
) -> None:
    response = await client.post(f"{SUBTITLES}/search", json=body)

    assert response.status_code == 422
    assert services.bazarr_fake.calls == []


async def test_the_reasons_of_a_refusal_come_as_codes(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.bazarr_fake.refuse = "All providers are throttled"
    refused = await client.post(f"{SUBTITLES}/search", json={"kind": "movie", "id": 41})
    nothing = await client.post(
        f"{SUBTITLES}/search", json={"kind": "series", "id": 3, "season": 2, "language": "en:hi"}
    )
    services.missing.add(ServiceKind.BAZARR)
    without = await client.get(f"{SUBTITLES}/bazarr")

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "refused"
    assert refused.json()["detail"]["reason"] == "All providers are throttled"
    assert (nothing.status_code, nothing.json()["detail"]["code"]) == (409, "nothing_missing")
    assert (without.status_code, without.json()["detail"]["code"]) == (409, "no_connection")


async def test_the_providers_blocked_first_and_the_running_jobs_first(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    state = await get(client, "/bazarr")

    assert [(p["name"], p["ok"]) for p in state["providers"]] == [
        ("addic7ed", False),
        ("opensubtitlescom", True),
    ]
    assert [job["name"] for job in state["jobs"]] == ["now", "old"]

    reset = await client.post(f"{SUBTITLES}/providers/reset")

    assert reset.json() == {"reset": ["addic7ed"]}
    assert services.bazarr_fake.calls == [("reset_providers", None)]


async def test_the_episodes_of_a_series_that_miss_something(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    found = await get(client, "/series/3/episodes")
    unknown = await client.get(f"{SUBTITLES}/series/8/episodes")

    assert [(e["season"], e["episode"], e["missing"]) for e in found] == [
        (1, 1, ["en:forced"]),
        (1, 2, ["en:forced"]),
        (1, 3, ["de", "en:forced"]),
        (2, 1, ["de"]),
    ]
    assert found[2]["episode_id"] == 30103
    assert (unknown.status_code, unknown.json()["detail"]["code"]) == (409, "gone")


async def test_a_hit_is_chosen_and_loaded_without_its_handle_leaving(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.bazarr_fake.found = [
        SubtitleCandidate(
            provider="opensubtitlescom",
            language=GERMAN,
            score=0.93,
            release_names=("Fallen.Leaves.2023.1080p",),
            handle="short-lived-handle",
        )
    ]

    response = await client.get(f"{SUBTITLES}/movies/41/candidates")
    assert response.status_code == 200
    assert "short-lived-handle" not in response.text
    (hit,) = response.json()
    assert (hit["language"], hit["score"], hit["forced"]) == ("de", 0.93, False)

    picked = await client.post(f"{SUBTITLES}/movies/41/candidates/{hit['id']}")
    again = await client.post(f"{SUBTITLES}/episodes/30103/candidates/{hit['id']}")

    assert picked.status_code == 200, picked.text
    assert picked.json()["language"] == "de"
    assert picked.json()["episode"] is None
    assert services.bazarr_fake.calls == [("download_movie", (41, "short-lived-handle"))]
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "expired")
