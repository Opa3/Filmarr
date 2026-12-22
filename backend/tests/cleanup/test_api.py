"""Cleanup suggestions over the API: ``/api/v1/cleanup``."""

from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.core.cleanup.suggestions import GB
from filmarr.core.playback.watcher import Watcher
from tests.sync.support import START, SyncWorld, sync_world

CLEANUP = "/api/v1/cleanup"


@pytest.fixture
async def demo(app: FastAPI, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> SyncWorld:
    """The demo world, synced once, with its playbacks read; the API lives at its start."""
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    await Watcher(app.state.session_factory, world.services, clock=world.clock).tick()
    monkeypatch.setattr("filmarr.api.v1.cleanup.utcnow", lambda: START)
    return world


async def _get(client: httpx.AsyncClient, **params: Any) -> Any:
    response = await client.get(CLEANUP, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _names(page: Any) -> list[str]:
    return [item["title"]["name"] for item in page["items"]]


async def test_suggestions_with_reason_size_and_thresholds(
    client: httpx.AsyncClient, demo: SyncWorld
) -> None:
    page = await _get(client)

    assert _names(page) == ["Slow Horses", "Blade Runner 2049"]
    assert page["total"] == 2
    assert page["total_size_bytes"] == (72 + 52) * GB
    assert page["dismissed"] == 0
    assert page["rules"] == {
        "watched_months": 12,
        "never_months": 6,
        "large_bytes": 50 * GB,
        "large_months": 4,
        "seasons": True,
    }
    slow = page["items"][0]
    assert slow["rule"] == "large"
    assert slow["season_number"] is None
    assert slow["size_bytes"] == 72 * GB
    assert slow["last_watched_by"] == "Anna"
    assert slow["watched"] is True
    assert slow["dismissed_at"] is None
    assert slow["title"]["poster"].startswith("/api/v1/titles/")


async def test_nothing_is_suggested_from_old_watched_states(
    client: httpx.AsyncClient, demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = await client.patch("/api/v1/settings/playback", json={"enabled": False})
    assert changed.status_code == 200, changed.text

    off = await _get(client)
    await client.patch("/api/v1/settings/playback", json={"enabled": True})
    monkeypatch.setattr("filmarr.api.v1.cleanup.utcnow", lambda: START + timedelta(days=3))
    stale = await _get(client)

    assert (off["paused"], off["items"], off["total"]) == ("off", [], 0)
    assert (stale["paused"], stale["items"]) == ("stale", [])
    assert stale["watched_read_at"] is not None


async def test_the_settings_change_the_suggestions(
    client: httpx.AsyncClient, demo: SyncWorld
) -> None:
    changed = await client.patch(
        "/api/v1/settings/cleanup", json={"watched_months": 1, "never_months": 1}
    )
    assert changed.status_code == 200, changed.text

    page = await _get(client, limit=100)
    films = await _get(client, kind="movie")
    never = await _get(client, rule="never")

    assert "Shōgun" in _names(page)
    assert ("Dark", 1) in {(item["title"]["name"], item["season_number"]) for item in page["items"]}
    assert _names(films) == ["Blade Runner 2049", "Arrival"]
    assert _names(never) == ["Shōgun"]


async def test_pass_over_and_suggest_again(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    blade = next(
        item["title"]["id"]
        for item in (await _get(client))["items"]
        if item["title"]["name"] == "Blade Runner 2049"
    )

    passed = await client.post(f"{CLEANUP}/dismiss", json={"title_id": blade})
    shown = await _get(client)
    hidden = await _get(client, dismissed="true")
    restored = await client.post(f"{CLEANUP}/restore", json={"title_id": blade})
    again = await _get(client)

    assert passed.status_code == 204, passed.text
    assert _names(shown) == ["Slow Horses"]
    assert shown["dismissed"] == 1
    assert _names(hidden) == ["Blade Runner 2049"]
    assert hidden["items"][0]["dismissed_at"] is not None
    assert restored.status_code == 204
    assert _names(again) == ["Slow Horses", "Blade Runner 2049"]


async def test_what_is_not_suggested_cannot_be_passed_over(
    client: httpx.AsyncClient, demo: SyncWorld
) -> None:
    response = await client.post(f"{CLEANUP}/dismiss", json={"title_id": 9999, "season_number": 2})

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "not_suggested"


async def test_a_wrong_filter_is_refused(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    response = await client.get(CLEANUP, params={"rule": "old"})

    assert response.status_code == 422
