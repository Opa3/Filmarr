""" "Nicht mehr angeschaut" over the API: ``/api/v1/playback/unwatched``."""

from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.core.playback.watcher import Watcher
from tests.sync.support import START, SyncWorld, sync_world

PLAYBACK = "/api/v1/playback"


@pytest.fixture
async def demo(app: FastAPI, settings: Settings) -> SyncWorld:
    """The demo world, synced once at its start and with its playbacks read."""
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    await Watcher(app.state.session_factory, world.services, clock=world.clock).tick()
    return world


async def _get(client: httpx.AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_not_watched_for_two_months_over_the_api(
    client: httpx.AsyncClient, demo: SyncWorld
) -> None:
    page = await _get(
        client,
        f"{PLAYBACK}/unwatched",
        not_since=(START - timedelta(days=60)).isoformat(),
        sort="watched",
        descending="false",
    )
    seasons = await _get(
        client, f"{PLAYBACK}/unwatched", never="true", per_season="true", kind="series"
    )
    requested = await _get(client, f"{PLAYBACK}/unwatched/requesters")

    names = [item["title"]["name"] for item in page["items"]]
    assert names[0] == "Shōgun"
    assert "Slow Horses" in names
    assert "Dark" not in names
    assert page["total_size_bytes"] == sum(item["size_bytes"] for item in page["items"])
    assert page["items"][0]["watched"] is False
    slow = next(item for item in page["items"] if item["title"]["name"] == "Slow Horses")
    assert slow["last_watched_by"] == "Anna"
    assert {(item["title"]["name"], item["season_number"]) for item in seasons["items"]} >= {
        ("Slow Horses", 2),
        ("Babylon Berlin", 2),
    }
    assert "Anna" in requested


async def test_the_list_says_when_what_was_watched_is_old(
    client: httpx.AsyncClient, demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("filmarr.api.v1.unwatched.utcnow", lambda: START + timedelta(days=1))
    current = await _get(client, f"{PLAYBACK}/unwatched")
    monkeypatch.setattr("filmarr.api.v1.unwatched.utcnow", lambda: START + timedelta(days=3))
    stale = await _get(client, f"{PLAYBACK}/unwatched")
    changed = await client.patch("/api/v1/settings/playback", json={"enabled": False})
    assert changed.status_code == 200, changed.text
    off = await _get(client, f"{PLAYBACK}/unwatched")

    assert [page["outdated"] for page in (current, stale, off)] == [None, "stale", "off"]
    assert stale["watched_read_at"] is not None
    assert off["items"], "the list stays, only with the hint"


async def test_a_wrong_filter_is_refused(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    response = await client.get(f"{PLAYBACK}/unwatched", params={"sort": "name"})

    assert response.status_code == 422
