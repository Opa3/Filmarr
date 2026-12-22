"""``/api/v1/playback``: the history, what runs now, the accounts and "Gesehen von", read over
the demo world."""

from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.config import Settings
from filmarr.core.playback.watcher import Watcher
from filmarr.db.models.titles import Title
from filmarr.demo.watching import ALEX, ANNA, BEN, KIDS
from tests.sync.support import START, SyncWorld, sync_world

PLAYBACK = "/api/v1/playback"


@pytest.fixture
async def demo(app: FastAPI, settings: Settings) -> SyncWorld:
    """The demo world, synced once at its start and with its playbacks read. The job worker is
    stopped: nothing else runs."""
    await app.state.job_worker.stop()
    world = await sync_world(app.state.session_factory, settings.config_dir)
    await world.all_beats()
    await Watcher(app.state.session_factory, world.services, clock=world.clock).tick()
    return world


async def _get(client: httpx.AsyncClient, path: str, **params: Any) -> Any:
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _title_id(app: FastAPI, name: str) -> int:
    async with app.state.session_factory() as session:
        title_id: int | None = await session.scalar(select(Title.id).where(Title.name == name))
    assert title_id is not None
    return title_id


async def test_the_history_latest_first(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    page = await _get(client, PLAYBACK, limit=5)

    assert page["total"] > 40
    assert len(page["items"]) == 5
    starts = [item["started_at"] for item in page["items"]]
    assert starts == sorted(starts, reverse=True)
    first = page["items"][0]
    assert first["ended_at"] is None, "the latest start runs now"
    assert first["user_name"] == "Anna"
    assert first["series_name"] == "Severance"
    assert (first["season_number"], first["episode_number"]) == (2, 4)
    assert first["title"]["name"] == "Severance"
    assert first["title"]["kind"] == "series"
    assert first["device"]


async def test_the_history_filtered(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    films = await _get(client, PLAYBACK, kind="movie", limit=200)
    bens = await _get(client, PLAYBACK, user=BEN.id, limit=200)
    searched = await _get(client, PLAYBACK, q="incep")
    month = await _get(client, PLAYBACK, since=(START - timedelta(days=30)).isoformat(), limit=200)
    older = await _get(client, PLAYBACK, until=(START - timedelta(days=100)).isoformat(), limit=200)
    running = await _get(client, PLAYBACK, running=True)

    assert {item["item_kind"] for item in films["items"]} == {"movie"}
    assert {item["user_name"] for item in bens["items"]} == {"Ben"}
    assert {item["user_name"] for item in searched["items"]} == {"Anna", "Ben"}
    assert {item["name"] for item in searched["items"]} == {"Inception"}
    assert "Slow Horses" not in {item["series_name"] for item in month["items"]}
    assert "Slow Horses" in {item["series_name"] for item in older["items"]}
    assert running["total"] == 2


async def test_what_runs_now(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    now = await _get(client, f"{PLAYBACK}/now")

    assert [(item["user_name"], item["series_name"]) for item in now] == [
        ("Anna", "Severance"),
        ("Alex", "Dark"),
    ]
    assert all(0 < item["progress"] < 1 for item in now)
    assert all(item["ended_at"] is None for item in now)


async def test_the_people(client: httpx.AsyncClient, demo: SyncWorld) -> None:
    people = await _get(
        client, f"{PLAYBACK}/people", since=(START - timedelta(days=30)).isoformat()
    )

    by_id = {person["user_id"]: person for person in people}
    assert set(by_id) == {ALEX.id, ANNA.id, BEN.id, KIDS.id}
    assert people[-1]["name"] == "Kinder", "never watched: at the end"
    assert by_id[KIDS.id]["plays"] == 0
    assert by_id[KIDS.id]["last_played_at"] is None
    assert by_id[ALEX.id]["is_admin"] is True
    assert by_id[ALEX.id]["watching"] == 1
    assert by_id[ANNA.id]["watching"] == 1
    assert by_id[BEN.id]["watching"] == 0
    # Ben watched Inception twelve days ago; his "Babylon Berlin" is ten weeks old.
    assert by_id[BEN.id]["recent_plays"] == 1
    assert by_id[BEN.id]["plays"] > 1


async def test_who_watched_a_film(app: FastAPI, client: httpx.AsyncClient, demo: SyncWorld) -> None:
    inception = await _title_id(app, "Inception")

    watchers = await _get(client, f"{PLAYBACK}/titles/{inception}")

    assert [watcher["name"] for watcher in watchers] == ["Ben", "Anna"]
    ben, anna = watchers
    assert ben["completed"] is True
    assert anna["completed"] is False
    assert anna["progress"] < 0.5
    assert ben["episodes_played"] == anna["episodes_played"] == 0


async def test_who_watched_a_series(
    app: FastAPI, client: httpx.AsyncClient, demo: SyncWorld
) -> None:
    dark = await _title_id(app, "Dark")
    shogun = await _title_id(app, "Shōgun")

    watchers = await _get(client, f"{PLAYBACK}/titles/{dark}")
    nobody = await _get(client, f"{PLAYBACK}/titles/{shogun}")
    unknown = await _get(client, f"{PLAYBACK}/titles/999999")

    assert [watcher["name"] for watcher in watchers] == ["Alex"]
    alex = watchers[0]
    assert alex["watching"] is True
    assert (alex["last_season"], alex["last_episode"]) == (3, 5)
    assert alex["episodes_played"] == 10 + 8 + 4
    assert alex["completed"] is False
    assert nobody == []
    assert unknown == []
