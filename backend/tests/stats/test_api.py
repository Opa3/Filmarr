"""``GET /api/v1/stats/library``, ``/downloads``, ``/requests`` and ``/watching``."""

from datetime import UTC, datetime, timedelta

import httpx
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.core.events import record
from filmarr.core.system.readings import Readings, ServiceReading, get_readings
from filmarr.core.titles.events import RELEASE_GRABBED, TITLE_IMPORTED
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import RootFolder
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


async def test_the_size_of_the_disks_comes_with_the_library(
    app: FastAPI, settings: Settings, client: httpx.AsyncClient
) -> None:
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    kept = get_readings(app.state.context)

    def root(kind: ServiceKind, total: int | None, error: str | None = None) -> ServiceReading:
        folder = RootFolder(
            id=1, path="/media", accessible=True, free_bytes=1024 * GB, total_bytes=total
        )
        return ServiceReading(kind, None, error=error, root_folders=(folder,))

    async def disks() -> list[int | None]:
        body = (await client.get("/api/v1/stats/library")).json()
        return [*(kind["disk_bytes"] for kind in body["kinds"]), body["disk_bytes"]]

    kept.latest = None
    assert await disks() == [None, None, None]

    now = datetime.now(UTC)
    radarr = root(ServiceKind.RADARR, 6000 * GB)
    kept.keep(Readings(at=now, services=(radarr, root(ServiceKind.SONARR, 4000 * GB))))
    assert await disks() == [6000 * GB, 4000 * GB, 10_000 * GB]

    kept.keep(Readings(at=now, services=(radarr, root(ServiceKind.SONARR, 6000 * GB))))
    assert await disks() == [6000 * GB, 6000 * GB, 6000 * GB]

    # Sonarr has series but names no disk: no share for both together.
    kept.keep(Readings(at=now, services=(radarr,), absent=frozenset({ServiceKind.SONARR})))
    assert await disks() == [6000 * GB, None, None]

    # Smaller than what lies on it: not the disk of the library.
    kept.keep(Readings(at=now, services=(root(ServiceKind.RADARR, 1), radarr)))
    assert (await disks())[0] is None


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
    assert body["outdated"] == "stale", "the demo world has read no watched states"
    assert set(body["in_library"]) == {"movie", "series"}
    assert body["in_library"]["movie"] > 0
    # No names of accounts, only how many.
    assert "user_name" not in watching.text
    assert all(set(entry) >= {"plays", "people"} for entry in body["movies"] + body["series"])


async def test_people_traffic_indexers_and_storage_of_the_demo_world(
    app: FastAPI, settings: Settings, client: httpx.AsyncClient
) -> None:
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()

    people = (await client.get("/api/v1/stats/people?period=months&tz=Europe/Berlin")).json()
    assert people["room"], "somebody asked for something that is there"
    assert people["methods"] == {"direct": 0, "audio": 0, "video": 0}
    assert people["viewers"] == []

    traffic = (await client.get("/api/v1/stats/traffic?period=days")).json()
    assert (len(traffic["buckets"]), traffic["downloaded"], traffic["since"]) == (30, 0, None)

    indexers = await client.get("/api/v1/stats/indexers")
    assert indexers.status_code == 200, indexers.text

    storage = (await client.get("/api/v1/stats/storage")).json()
    assert (len(storage["buckets"]), storage["used_bytes"], storage["days_to_full"]) == (
        12,
        None,
        None,
    )
