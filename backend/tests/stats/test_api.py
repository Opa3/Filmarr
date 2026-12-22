"""``GET /api/v1/stats/library``, ``/downloads``, ``/requests`` and ``/watching``."""

from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.core.events import record
from filmarr.core.titles.events import RELEASE_GRABBED, TITLE_IMPORTED
from tests.sync.support import sync_world

GB = 1024**3


async def test_the_library_of_the_demo_world_by_kind_and_quality(
    app: FastAPI, settings: Settings, client: httpx.AsyncClient
) -> None:
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()

    response = await client.get("/api/v1/stats/library")

    assert response.status_code == 200, response.text
    films, series = response.json()["kinds"]
    assert films["kind"] == "movie"
    assert films["titles"] > films["with_files"] > 0
    assert films["size_bytes"] > 0
    assert sum(group["titles"] for group in films["groups"]) == films["with_files"]
    assert all(group["name"] for group in films["groups"])
    assert series["kind"] == "series"
    assert series["episode_files"] > 0
    assert sum(group["titles"] for group in series["groups"]) == series["with_files"]


async def test_downloads_per_day_in_the_time_zone_asked_for(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    now = datetime.now(UTC)
    async with app.state.session_factory() as session:
        record(
            session,
            RELEASE_GRABBED,
            "found",
            data={"protocol": "torrent", "size_bytes": 7 * GB},
            occurred_at=now - timedelta(minutes=5),
        )
        record(session, TITLE_IMPORTED, "imported", occurred_at=now - timedelta(minutes=1))
        await session.commit()

    response = await client.get(
        "/api/v1/stats/downloads", params={"period": "days", "tz": "Europe/Berlin"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == "days"
    assert body["zone"] == "Europe/Berlin"
    assert len(body["buckets"]) == 30
    assert body["grabbed"]["torrent"] == {"count": 1, "size_bytes": 7 * GB}
    assert body["grabbed"]["usenet"] == {"count": 0, "size_bytes": 0}
    assert body["imported"] == 1
    assert body["since"] is not None
    assert sum(bucket["grabbed"]["torrent"]["count"] for bucket in body["buckets"]) == 1


async def test_weeks_in_utc_without_parameters(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/stats/downloads")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == "weeks"
    assert body["zone"] == "UTC"
    assert len(body["buckets"]) == 12
    assert body["since"] is None


async def test_an_unknown_time_zone_or_period_is_refused(client: httpx.AsyncClient) -> None:
    for path in ("downloads", "requests", "watching"):
        for params in ({"tz": "Mars/Olympus"}, {"tz": "../etc/passwd"}, {"period": "years"}):
            response = await client.get(f"/api/v1/stats/{path}", params=params)
            assert response.status_code == 422, (path, params)


async def test_requests_and_watching_of_the_demo_world(
    app: FastAPI, settings: Settings, client: httpx.AsyncClient
) -> None:
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()

    requests = await client.get(
        "/api/v1/stats/requests", params={"period": "months", "tz": "Europe/Berlin"}
    )
    watching = await client.get("/api/v1/stats/watching", params={"period": "months"})

    assert requests.status_code == 200, requests.text
    body = requests.json()
    assert body["period"] == "months"
    assert body["zone"] == "Europe/Berlin"
    assert body["requests"] == sum(person["requests"] for person in body["people"]) > 0
    assert len(body["spread"]) == 6
    assert sum(body["spread"]) == body["measured"]
    assert watching.status_code == 200, watching.text
    body = watching.json()
    assert body["zone"] == "UTC"
    assert set(body["in_library"]) == {"movie", "series"}
    assert body["in_library"]["movie"] > 0
    # No names of accounts, only how many.
    assert "user_name" not in watching.text
    assert all(set(entry) >= {"plays", "people"} for entry in body["movies"] + body["series"])
