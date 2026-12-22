"""The jobs of the playbacks in the whole application: the webhook plugin of Jellyfin reports a
playback, ``playback.hook`` writes it down; with the history switched off nothing is kept."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.connections import get_connections
from filmarr.core.settings.sections.playback import PlaybackSettings
from filmarr.db.models.jobs import Job
from filmarr.db.models.playback import Playback, PlaybackEnd, PlaybackSource
from filmarr.integrations.base import ServiceKind
from filmarr.jobs.handlers.playback import HOOK
from tests.integrations.mediaserver.fake_jellyfin import API_KEY, MOVIE_DUNE_2, FakeJellyfin
from tests.support import job_done

FIXTURES = Path(__file__).parents[1] / "integrations" / "mediaserver" / "fixtures"


def _payload(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((FIXTURES / f"{name}.json").read_text())
    return loaded


async def _jellyfin(app: FastAPI, client: httpx.AsyncClient) -> str:
    """Connect Jellyfin (played by ``FakeJellyfin``), return the webhook secret.

    Nobody watches anything there and the log is empty, so whatever ``playback.watch`` finds
    while the test runs does not mix with what the webhook reports.
    """
    fake = FakeJellyfin()
    fake.sessions = []
    fake.activity = []
    fake.user_data = {}
    get_connections(app.state.context).use_transport(
        ServiceKind.JELLYFIN, httpx.MockTransport(fake)
    )
    created = await client.post(
        "/api/v1/connections",
        json={"kind": "jellyfin", "base_url": "http://jellyfin:8096", "api_key": API_KEY},
    )
    assert created.status_code == 201, created.text
    connection_id = created.json()["id"]
    webhook = (await client.get(f"/api/v1/connections/{connection_id}/webhook")).json()
    secret: str = webhook["password"]
    return secret


async def _hook_jobs(app: FastAPI) -> list[Job]:
    jobs: list[Job] = await app.state.context.jobs.list(kind=HOOK)
    return jobs


async def _send(anonymous_client: httpx.AsyncClient, secret: str, name: str) -> None:
    response = await anonymous_client.post(
        "/api/hooks/jellyfin",
        content=json.dumps(_payload(name)),
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert response.status_code == 204, response.text


async def _one_hook_job(app: FastAPI) -> Job:
    found: list[Job] = []

    async def look() -> None:
        while not found:
            found.extend(await _hook_jobs(app))
            await asyncio.sleep(0.005)

    await asyncio.wait_for(look(), timeout=5)
    assert len(found) == 1
    return await job_done(app.state.context.jobs, found[0].id)


async def _playbacks(app: FastAPI) -> list[Playback]:
    async with app.state.context.session_factory() as session:
        return list((await session.scalars(select(Playback))).all())


async def test_a_reported_stop_becomes_a_playback(
    app: FastAPI, client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    secret = await _jellyfin(app, client)

    await _send(anonymous_client, secret, "webhook_playback_stop")

    job = await _one_hook_job(app)
    assert job.result == {"recorded": True}
    rows = await _playbacks(app)
    assert len(rows) == 1
    assert rows[0].item_id == MOVIE_DUNE_2
    assert rows[0].user_name == "mara"
    assert rows[0].device == "Wohnzimmer TV"
    assert rows[0].end is PlaybackEnd.STOPPED
    assert rows[0].completed is True
    assert rows[0].sources == [PlaybackSource.WEBHOOK.value]


async def test_a_new_film_is_no_playback(
    app: FastAPI, client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    secret = await _jellyfin(app, client)

    await _send(anonymous_client, secret, "webhook_item_added_movie")
    await asyncio.sleep(0.05)

    assert await _hook_jobs(app) == []


async def test_with_the_history_switched_off_nothing_is_kept(
    app: FastAPI, client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    secret = await _jellyfin(app, client)
    await app.state.context.settings_store.update(PlaybackSettings, {"enabled": False})

    await _send(anonymous_client, secret, "webhook_playback_stop")

    job = await _one_hook_job(app)
    assert job.result == {"recorded": False, "reason": "history switched off"}
    assert await _playbacks(app) == []


async def test_the_settings_of_the_history(client: httpx.AsyncClient) -> None:
    shown = (await client.get("/api/v1/settings/playback")).json()
    assert shown == {"enabled": True, "keep_days": 365}

    changed = await client.patch("/api/v1/settings/playback", json={"keep_days": 90})
    assert changed.status_code == 200, changed.text
    refused = await client.patch("/api/v1/settings/playback", json={"keep_days": -1})
    assert refused.status_code == 422
    assert (await client.get("/api/v1/settings/playback")).json()["keep_days"] == 90
