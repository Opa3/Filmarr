"""The API of titles, requests, activity and overview, read over the demo world."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import update

from filmarr.config import Settings
from filmarr.connections import get_connections
from filmarr.core.titles.posters import PosterCache
from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import Title
from filmarr.integrations.base import ServiceKind
from filmarr.jobs.handlers.sync import NOW, get_syncer
from filmarr.main import use_demo_adapters
from tests.sync.support import SyncWorld, sync_world
from tests.sync.test_posters import JPEG, TMDB, Server

TITLES = "/api/v1/titles"


@pytest.fixture
async def demo(app: FastAPI, settings: Settings) -> SyncWorld:
    """The demo world, synced once at its start. The job worker is stopped: the tests
    move the clock and run the beats themselves."""
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    return world


@pytest.fixture
def demo_adapters() -> Iterator[None]:
    """Connections the API opens itself talk to the demo world."""
    restore = use_demo_adapters()
    yield
    restore()


async def _later(demo: SyncWorld, minutes: float) -> None:
    demo.clock.advance(minutes=minutes)
    await demo.make_all_due()
    await demo.all_beats()


async def _get(client: httpx.AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _names(items: list[dict[str, Any]]) -> list[str]:
    return [item["name"] for item in items]


# ---------------------------------------------------------------------------- the list


async def test_the_list_pages_through_the_titles(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    first = await _get(client, TITLES, limit=5)
    assert first["total"] == 18
    assert _names(first["items"]) == [
        "Anatomy of a Fall",
        "Arrival",
        "Babylon Berlin",
        "The Batman Part II",
        "The Bear",
    ]
    last = await _get(client, TITLES, limit=5, offset=15)
    assert _names(last["items"]) == ["Shōgun", "Slow Horses", "The Zone of Interest"]

    arrival = first["items"][1]
    assert arrival["status"] == "complete"
    assert arrival["poster"] == f"{TITLES}/{arrival['id']}/poster"
    assert arrival["jellyfin_url"].startswith("http://jellyfin.demo.invalid/")
    assert arrival["episodes"] is None


@pytest.mark.parametrize(
    ("params", "names"),
    [
        (
            {"kind": "series"},
            ["Babylon Berlin", "The Bear", "Dark", "Severance", "Shōgun", "Slow Horses"],
        ),
        (
            {"status": ["downloading", "importing"]},
            [
                "Anatomy of a Fall",
                "Dune: Part Two",
                "Oppenheimer",
                "Perfect Days",
                "Severance",
                "The Zone of Interest",
            ],
        ),
        (
            {"problem": "true"},
            ["Anatomy of a Fall", "Civil War", "Perfect Days", "The Zone of Interest"],
        ),
        ({"q": "sever"}, ["Severance"]),
        ({"q": "chute"}, ["Anatomy of a Fall"]),
        ({"tmdb_id": 95396}, ["Severance"]),
        ({"imdb_id": "tt1375666"}, ["Inception"]),
        ({"sort": "year", "descending": "true", "limit": 2}, ["The Batman Part II", "Civil War"]),
    ],
)
async def test_the_list_filters(
    demo: SyncWorld, client: httpx.AsyncClient, params: dict[str, Any], names: list[str]
) -> None:
    found = await _get(client, TITLES, **params)
    assert _names(found["items"]) == names


async def test_a_series_in_the_list_counts_its_episodes(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    found = await _get(client, TITLES, q="Severance")
    severance = found["items"][0]
    assert severance["episodes"] == {"files": 13, "episodes": 19}
    assert severance["status"] == "downloading"
    assert severance["progress"] == pytest.approx(0.35)


async def test_the_list_refuses_unknown_values(client: httpx.AsyncClient) -> None:
    assert (await client.get(TITLES, params={"status": "lost"})).status_code == 422
    assert (await client.get(TITLES, params={"limit": 500})).status_code == 422


# ------------------------------------------------------------------------- one title


async def test_one_title_has_its_track_seasons_queue_and_request(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    severance = await demo.title("Severance")
    detail = await _get(client, f"{TITLES}/{severance.id}")

    assert detail["status"] == "downloading"
    assert [(step["stage"], step["state"]) for step in detail["steps"]][:4] == [
        ("requested", "done"),
        ("approved", "done"),
        ("found", "done"),
        ("downloading", "current"),
    ]
    season_two = detail["seasons"][1]
    assert (season_two["season_number"], season_two["files"], season_two["episodes"]) == (2, 4, 10)
    assert season_two["downloading"] == 6
    assert [(i["service_id"], i["slug"]) for i in detail["instances"]] == [(1, "severance")]
    assert [
        (request["status"], request["requested_by"], request["seasons"])
        for request in detail["requests"]
    ] == [("approved", "Alex", [2])]
    [pack] = detail["queue"]
    assert pack["release"].startswith("Severance.S02")
    assert [(e["season_number"], e["episode_number"]) for e in pack["episodes"]] == [
        (2, number) for number in range(5, 11)
    ]
    assert pack["client"]["state"] == "downloading"
    assert detail["jellyfin_url"] is not None
    assert detail["timeline"] == []  # the first sync reports nothing


async def test_the_timeline_of_a_title_is_newest_first(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    await _later(demo, 14)  # Severance imported at minute 12, in Jellyfin at 13
    severance = await demo.title("Severance")
    detail = await _get(client, f"{TITLES}/{severance.id}")

    assert detail["status"] == "complete"
    assert detail["queue"] == []
    assert [(event["event_type"], event["message"]) for event in detail["timeline"]] == [
        ("title.available", "„Severance“: 6 Folgen (Staffel 2) neu in Jellyfin"),
        ("title.imported", "„Severance“ importiert: 6 Folgen (Staffel 2)"),
    ]


async def test_an_unknown_title_is_not_found(demo: SyncWorld, client: httpx.AsyncClient) -> None:
    for path in ("", "/poster", "/episodes"):
        assert (await client.get(f"{TITLES}/999{path}")).status_code == 404
    assert (await client.post(f"{TITLES}/999/sync")).status_code == 404


async def test_what_could_not_be_matched_stays_visible(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    found = await _get(client, f"{TITLES}/unmatched")
    assert [row["release"] for row in found["queue"]] == [
        "Some.Unknown.Film.2023.1080p.WEB.h264-DEMO"
    ]
    assert {row["name"] for row in found["downloads"]} == {
        "Some.Unknown.Film.2023.1080p.WEB.h264-DEMO",
        "Some.Old.Film.2019.1080p.BluRay.x264-DEMO",
    }
    assert [row["name"] for row in found["library"]] == ["Sommerfest 2019"]
    assert found["subtitles"] == []


# ------------------------------------------------------------------------- sync now


async def test_sync_now_for_one_title(
    app: FastAPI, demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    severance = await demo.title("Severance")
    response = await client.post(f"{TITLES}/{severance.id}/sync")
    assert response.status_code == 202
    job_id = response.json()["job_id"]

    syncer = get_syncer(app.state.context)
    assert syncer.nudged
    assert [job.id for job in await app.state.jobs.list(kind=NOW)] == [job_id]

    # A second press before the job ran is the same job.
    again = await client.post(f"{TITLES}/sync")
    assert again.status_code == 202
    assert again.json()["job_id"] == job_id


# --------------------------------------------------------------------------- posters


async def test_a_title_without_a_poster_gets_a_placeholder(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    arrival = await demo.title("Arrival")
    response = await client.get(f"{TITLES}/{arrival.id}/poster")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.headers["cache-control"] == "private, max-age=300"
    assert ">Arrival<" in response.text and ">2016<" in response.text


async def test_a_poster_comes_from_filmarrs_store(
    app: FastAPI, demo: SyncWorld, client: httpx.AsyncClient, tmp_path: Path
) -> None:
    server = Server()
    app.state.posters = PosterCache(tmp_path / "posters", server.images())
    async with demo.session_factory() as session:
        await session.execute(update(Title).where(Title.name == "Arrival").values(poster_url=TMDB))
        await session.commit()
    arrival = await demo.title("Arrival")

    for _ in range(2):
        response = await client.get(f"{TITLES}/{arrival.id}/poster", params={"size": "small"})
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["cache-control"] == "private, max-age=86400"
        assert response.content == JPEG
    assert server.asked == ["https://image.tmdb.org/t/p/w185/abc123.jpg"]

    wrong = await client.get(f"{TITLES}/{arrival.id}/poster", params={"size": "huge"})
    assert wrong.status_code == 422


# -------------------------------------------------------------------------- episodes


@pytest.mark.usefixtures("demo_adapters")
async def test_the_episodes_of_a_series_come_from_sonarr(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    severance = await demo.title("Severance")
    episodes = await _get(client, f"{TITLES}/{severance.id}/episodes", season=2)
    assert [episode["episode_number"] for episode in episodes] == list(range(1, 11))
    assert {episode["season_number"] for episode in episodes} == {2}
    assert [episode["episode_number"] for episode in episodes if episode["downloading"]] == list(
        range(5, 11)
    )
    everything = await _get(client, f"{TITLES}/{severance.id}/episodes")
    assert len(everything) == 19


async def test_a_film_has_no_episodes(demo: SyncWorld, client: httpx.AsyncClient) -> None:
    arrival = await demo.title("Arrival")
    assert (await client.get(f"{TITLES}/{arrival.id}/episodes")).status_code == 404


async def test_episodes_without_sonarr(
    app: FastAPI, demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    severance = await demo.title("Severance")
    path = f"{TITLES}/{severance.id}/episodes"

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    get_connections(app.state.context).use_transport(
        ServiceKind.SONARR, httpx.MockTransport(refuse)
    )
    assert (await client.get(path)).status_code == 502

    async with demo.session_factory() as session:
        await session.execute(
            update(Connection).where(Connection.kind == ServiceKind.SONARR).values(enabled=False)
        )
        await session.commit()
    assert (await client.get(path)).status_code == 409


# -------------------------------------------------------------------------- requests


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        (
            {"only": "open"},
            [
                "Poor Things",
                "Severance",
                "Oppenheimer",
                "Dune: Part Two",
                "The Bear",
                "Civil War",
                "Past Lives",
                "The Batman Part II",
            ],
        ),
        ({"only": "waiting"}, ["Poor Things", "The Bear"]),
        (
            {"only": "working"},
            ["Severance", "Oppenheimer", "Dune: Part Two", "Past Lives", "The Batman Part II"],
        ),
        ({"only": "there"}, ["Arrival", "Babylon Berlin"]),
        ({"only": "problem"}, ["Civil War"]),
        ({"requested_by": "Anna"}, ["The Bear", "Civil War", "Past Lives", "Arrival"]),
        ({"kind": "series"}, ["Severance", "The Bear", "Babylon Berlin"]),
    ],
)
async def test_requests_newest_first(
    demo: SyncWorld, client: httpx.AsyncClient, params: dict[str, Any], expected: list[str]
) -> None:
    found = await _get(client, "/api/v1/requests", **params)
    assert found["total"] == len(expected)
    assert [entry["title"]["name"] for entry in found["items"]] == expected


async def test_a_request_carries_where_its_title_stands(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    found = await _get(client, "/api/v1/requests", only="problem")
    [civil_war] = found["items"]
    assert civil_war["status"] == "failed"
    assert civil_war["title"]["problem"] == "request_failed"
    assert civil_war["requested_by"] == "Anna"


# -------------------------------------------------------------------------- activity


async def test_the_queue_has_one_entry_per_download(
    demo: SyncWorld, client: httpx.AsyncClient
) -> None:
    queue = await _get(client, "/api/v1/activity/queue")
    assert len(queue) == 7
    by_release = {entry["release"]: entry for entry in queue}
    pack = by_release["Severance.S02.1080p.ATVP.WEB-DL.DDP5.1.H.264-DEMO"]
    assert pack["title"]["name"] == "Severance"
    assert len(pack["episodes"]) == 6
    unknown = by_release["Some.Unknown.Film.2023.1080p.WEB.h264-DEMO"]
    assert unknown["title"] is None
    assert unknown["messages"] == ["Unknown Movie"]
    blocked = by_release["The.Zone.of.Interest.2023.1080p.BluRay.x264-DEMO"]
    assert blocked["tracked_state"] == "importBlocked"
    assert blocked["title"]["problem"] == "import_blocked"


async def test_the_history_of_the_titles(demo: SyncWorld, client: httpx.AsyncClient) -> None:
    await _later(demo, 10)  # Past Lives grabbed, Oppenheimer imported and in Jellyfin
    history = await _get(client, "/api/v1/activity/history")
    reported = [(entry["event_type"], entry["title"]["name"]) for entry in history]
    assert reported[:2] == [("title.available", "Oppenheimer"), ("title.imported", "Oppenheimer")]
    assert set(reported[2:]) == {
        ("title.added", "Poor Things"),
        ("request.approved", "Poor Things"),
        ("release.grabbed", "Past Lives"),
    }
    times = [entry["occurred_at"] for entry in history]
    assert times == sorted(times, reverse=True)
    available = await _get(client, "/api/v1/activity/history", type="title.available")
    assert [entry["title"]["name"] for entry in available] == ["Oppenheimer"]

    oppenheimer = await demo.title("Oppenheimer")
    own = await _get(client, "/api/v1/activity/history", title_id=oppenheimer.id)
    assert {entry["title_id"] for entry in own} == {oppenheimer.id}

    wrong = await client.get("/api/v1/activity/history", params={"type": "connection.down"})
    assert wrong.status_code == 422


# -------------------------------------------------------------------------- overview


async def test_the_overview_counts(demo: SyncWorld, client: httpx.AsyncClient) -> None:
    overview = await _get(client, "/api/v1/overview")
    assert overview["titles"]["series"] == {
        "available": 1,
        "complete": 3,
        "downloading": 1,
        "requested": 1,
    }
    assert sum(overview["titles"]["movie"].values()) == 12
    assert overview["problems"] == {
        "download_failed": 1,
        "import_blocked": 1,
        "request_failed": 1,
        "stalled": 1,
    }
    assert overview["requests_pending"] == 2
    assert overview["downloads"] == 7
    assert overview["unmatched"] == {"queue": 1, "downloads": 2, "library": 1, "subtitles": 0}
    assert len(overview["sources"]) == 15
    assert all(source["failures"] == 0 for source in overview["sources"])
    assert overview["recent"] == []

    await _later(demo, 14)
    later = await _get(client, "/api/v1/overview")
    assert [entry["title"]["name"] for entry in later["recent"]] == ["Severance", "Oppenheimer"]
