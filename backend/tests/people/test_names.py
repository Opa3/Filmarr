"""Requests and playbacks show the person, once an account belongs to one: over the demo world,
where Seerr's Anna (id 2) and Jellyfin's Anna are the same person."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.core.playback.watcher import Watcher
from filmarr.demo.watching import ANNA
from tests.sync.support import SyncWorld, sync_world


@pytest.fixture
async def demo(app: FastAPI, settings: Settings) -> SyncWorld:
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    await Watcher(app.state.session_factory, world.services, clock=world.clock).tick()
    return world


async def _get(client: httpx.AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _anna(client: httpx.AsyncClient) -> None:
    created = await client.post(
        "/api/v1/people",
        json={
            "name": "Anna Schmidt",
            "accounts": [{"kind": "seerr", "key": "2"}, {"kind": "jellyfin", "key": ANNA.id}],
        },
    )
    assert created.status_code == 201, created.text


async def test_requests_name_the_person_and_filter_by_it(
    client: httpx.AsyncClient, demo: SyncWorld
) -> None:
    before = await _get(client, "/api/v1/requests", requested_by="Anna")
    await _anna(client)

    after = await _get(client, "/api/v1/requests", requested_by="Anna Schmidt")
    title = await _get(client, f"/api/v1/titles/{after['items'][0]['title']['id']}")

    assert before["total"] > 0
    assert after["total"] == before["total"]
    assert {item["requested_by"] for item in after["items"]} == {"Anna Schmidt"}
    assert "Anna Schmidt" in {request["requested_by"] for request in title["requests"]}
    still = await _get(client, "/api/v1/requests", requested_by="Anna")
    assert still["total"] == before["total"], "Seerr's name still finds them"


async def test_playbacks_name_the_person(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    await _anna(client)

    page = await _get(client, "/api/v1/playback", user=ANNA.id, limit=5)
    people = await _get(client, "/api/v1/playback/people")

    assert page["items"]
    assert {item["user_name"] for item in page["items"]} == {"Anna Schmidt"}
    names = {person["user_id"]: person["name"] for person in people}
    assert names[ANNA.id] == "Anna Schmidt"
