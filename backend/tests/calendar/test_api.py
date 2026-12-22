"""``GET /api/v1/calendar`` over the demo world."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.main import use_demo_adapters
from tests.sync.support import SyncWorld, sync_world

CALENDAR = "/api/v1/calendar"


@pytest.fixture
async def demo(app: FastAPI, settings: Settings) -> AsyncIterator[SyncWorld]:
    """Filmarr's rows from the demo world, and connections that talk to it."""
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    restore = use_demo_adapters()
    yield world
    restore()


def _period(**params: Any) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "start": (now - timedelta(days=20)).isoformat(),
        "end": (now + timedelta(days=40)).isoformat(),
        **params,
    }


@pytest.mark.usefixtures("demo")
async def test_the_calendar_has_films_and_episodes_with_their_state(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get(CALENDAR, params=_period())

    assert response.status_code == 200, response.text
    body = response.json()
    assert [service["kind"] for service in body["services"]] == ["radarr", "sonarr"]
    assert all(service["connected"] and service["error"] is None for service in body["services"])
    dune = next(entry for entry in body["entries"] if entry["name"] == "Dune: Part Two")
    assert dune["kind"] == "movie"
    assert dune["release"] == "digital"
    assert dune["state"] == "loading"
    assert dune["airs_at"] is None
    assert dune["date"] is not None
    assert dune["poster"] == f"/api/v1/titles/{dune['title_id']}/poster"
    slow_horses = [entry for entry in body["entries"] if entry["name"] == "Slow Horses"]
    assert slow_horses
    assert slow_horses[0]["kind"] == "series"
    assert slow_horses[0]["date"] is None
    assert slow_horses[0]["airs_at"] is not None
    assert slow_horses[0]["episodes"] == [
        {"season": 5, "number": 1, "name": "Episode 1", "state": "upcoming"}
    ]


@pytest.mark.usefixtures("demo")
async def test_only_films_asks_only_radarr(client: httpx.AsyncClient) -> None:
    response = await client.get(CALENDAR, params=_period(kind="movie"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert [service["kind"] for service in body["services"]] == ["radarr"]
    assert {entry["kind"] for entry in body["entries"]} == {"movie"}


async def test_without_connections_the_calendar_is_empty_and_says_why(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get(CALENDAR, params=_period())

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["entries"] == []
    assert [(service["kind"], service["connected"]) for service in body["services"]] == [
        ("radarr", False),
        ("sonarr", False),
    ]


async def test_the_period_must_be_short_and_in_order(client: httpx.AsyncClient) -> None:
    now = datetime.now(UTC)

    backwards = await client.get(
        CALENDAR, params={"start": now.isoformat(), "end": (now - timedelta(days=1)).isoformat()}
    )
    too_long = await client.get(
        CALENDAR, params={"start": now.isoformat(), "end": (now + timedelta(days=94)).isoformat()}
    )

    assert backwards.status_code == 422
    assert too_long.status_code == 422
