"""The quality rules over the API: ``/api/v1/settings/quality`` and ``/api/v1/quality``."""

import asyncio
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.api.security import reader_may
from filmarr.api.v1 import quality as quality_api
from filmarr.core.quality.service import QualityRules
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.db.models.events import Event
from filmarr.db.models.jobs import Job
from filmarr.integrations.base import ServiceKind
from filmarr.jobs.handlers.sync import get_syncer
from tests.quality.fakes import FakeServices, server
from tests.quality.test_service import movie, show

QUALITY = "/api/v1/quality"
SETTINGS = "/api/v1/settings/quality"


@pytest.fixture
async def stopped(app: FastAPI) -> FastAPI:
    """No worker: the jobs the API queues stay in the table to be looked at."""
    await app.state.job_worker.stop()
    return app


@pytest.fixture
def services(stopped: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeServices:
    fake = FakeServices()
    rules = QualityRules(stopped.state.session_factory, fake)
    monkeypatch.setattr(quality_api, "get_quality", lambda context: rules)
    return fake


async def turn_on(client: httpx.AsyncClient, **values: Any) -> None:
    changed = await client.patch(SETTINGS, json={"enabled": True, **values})
    assert changed.status_code == 200, changed.text


# ------------------------------------------------------------------------------ settings


async def test_the_rules_are_off_and_hold_the_wishes_of_the_trial_by_default(
    client: httpx.AsyncClient,
) -> None:
    shown = await client.get(SETTINGS)

    assert shown.status_code == 200
    assert shown.json() == {
        "enabled": False,
        "min_resolution": 720,
        "max_resolution": 1080,
        "upgrades": True,
        "max_movie_gb": 15.0,
        "max_episode_gb": 4.0,
        "max_season_gb": 50.0,
        "audio_languages": ["de", "en"],
        "audio_original": True,
        "audio_required": True,
        "subtitle_languages": ["de", "en"],
        "subtitle_skip_if_audio": True,
    }


async def test_a_change_is_stored_and_read_back(app: FastAPI, client: httpx.AsyncClient) -> None:
    changed = await client.patch(
        SETTINGS,
        json={
            "enabled": True,
            "max_resolution": 2160,
            "max_movie_gb": 30,
            "audio_languages": [" EN ", "de"],
            "subtitle_languages": [],
        },
    )

    assert changed.status_code == 200, changed.text
    stored = app.state.settings_store.get(QualitySettings)
    assert stored.enabled
    assert stored.max_resolution == 2160
    assert stored.max_movie_gb == 30
    assert stored.audio_languages == ["en", "de"]
    assert stored.subtitle_languages == []


@pytest.mark.parametrize(
    "change",
    [
        {"max_resolution": 1000},
        {"min_resolution": 0},
        {"min_resolution": 1080, "max_resolution": 720},
        {"audio_languages": ["de", "xx"]},
        {"audio_languages": ["de", "de"]},
        {"audio_languages": ["de", "en", "fr", "es", "it"]},
        {"subtitle_languages": ["klingon"]},
        {"max_movie_gb": -1},
        {"max_episode_gb": 100000},
    ],
)
async def test_rules_that_make_no_sense_are_refused(
    client: httpx.AsyncClient, app: FastAPI, change: dict[str, Any]
) -> None:
    refused = await client.patch(SETTINGS, json=change)

    assert refused.status_code == 422, refused.text
    assert app.state.settings_store.get(QualitySettings) == QualitySettings()


# --------------------------------------------------------------------------------- status


async def test_the_status_of_a_fresh_installation(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    status = await client.get(QUALITY)

    assert status.status_code == 200, status.text
    assert status.json() == {
        "enabled": False,
        "services": [
            {
                "service": "radarr",
                "connected": True,
                "profile_id": None,
                "counts": None,
                "error": None,
            },
            {
                "service": "sonarr",
                "connected": True,
                "profile_id": None,
                "counts": None,
                "error": None,
            },
            {
                "service": "bazarr",
                "connected": True,
                "profile_id": None,
                "counts": None,
                "error": None,
            },
        ],
        "seerr": [],
        "seerr_error": None,
        "last": None,
    }


async def test_the_status_after_a_sync_with_seerr(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.seerr_fake.servers = [server(ServiceKind.RADARR, 3), server(ServiceKind.SONARR, 1)]
    await turn_on(client)
    await client.post(f"{QUALITY}/sync")

    status = (await client.get(QUALITY)).json()

    assert status["enabled"] is True
    assert [(s["service"], s["profile_id"]) for s in status["services"]] == [
        ("radarr", 3),
        ("sonarr", 3),
        ("bazarr", 2),
    ]
    assert status["seerr"] == [
        {"service": "radarr", "server": "Radarr", "default_profile_id": 3, "ok": True},
        {"service": "sonarr", "server": "Sonarr", "default_profile_id": 1, "ok": False},
    ]
    assert status["last"]["actor"].startswith("user:")
    assert [o["state"] for o in status["last"]["outcomes"]] == ["done", "done", "done"]


# ----------------------------------------------------------------------------------- sync


async def test_sync_while_the_rules_are_off_is_refused_and_touches_nothing(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    refused = await client.post(f"{QUALITY}/sync")

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "disabled"
    assert services.radarr_fake.calls == []


async def test_sync_writes_the_rules_and_says_what_each_service_did(
    app: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    await turn_on(client)

    first = await client.post(f"{QUALITY}/sync")
    again = await client.post(f"{QUALITY}/sync")

    assert first.status_code == 200, first.text
    body = first.json()
    assert body["actor"].startswith("user:")
    assert body["outcomes"][0] == {
        "service": "radarr",
        "state": "done",
        "profile_id": 3,
        "changed": ["formats", "profile"],
        "reason": None,
        "error": None,
    }
    assert [o["state"] for o in again.json()["outcomes"]] == ["unchanged"] * 3
    async with app.state.session_factory() as session:
        recorded = (await session.scalars(select(Event.event_type))).all()
    assert recorded.count("quality.synced") == 1


async def test_a_service_that_fails_does_not_make_the_call_fail(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.radarr_fake.down = True
    await turn_on(client)

    response = await client.post(f"{QUALITY}/sync")

    assert response.status_code == 200
    radarr = response.json()["outcomes"][0]
    assert (radarr["state"], radarr["error"]) == ("failed", "Radarr: not reachable")


# ------------------------------------------------------------------------------- apply


async def test_the_plan_says_how_many_titles_would_move(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.radarr_fake.titles = [movie(1, 1), movie(2, 2)]
    services.sonarr_fake.titles = [show(1, 1)]
    await turn_on(client)

    plan = await client.get(f"{QUALITY}/apply/plan")

    assert plan.status_code == 200, plan.text
    assert plan.json() == {
        "services": {
            "radarr": {
                "on_profile": 0,
                "total": 2,
                "to_move": 2,
                "by_profile": {"Any": 1, "HD-1080p": 1},
            },
            "sonarr": {"on_profile": 0, "total": 1, "to_move": 1, "by_profile": {"Any": 1}},
            "bazarr": {"on_profile": 0, "total": 0, "to_move": 0, "by_profile": {}},
        }
    }
    assert services.radarr_fake.calls == []


async def test_apply_moves_the_titles_and_has_the_sync_look_at_them_again(
    app: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.radarr_fake.titles = [movie(1, 1), movie(2, 2)]
    services.sonarr_fake.titles = [show(1, 1)]
    await turn_on(client)

    applied = await client.post(f"{QUALITY}/apply")

    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["moved"] == {"radarr": 2, "sonarr": 1, "bazarr": 0}
    assert body["failed"] == {}
    assert body["report"]["outcomes"][0]["state"] == "done"
    assert {title.quality_profile_id for title in services.radarr_fake.titles} == {3}
    assert get_syncer(app.state.context).nudged
    async with app.state.session_factory() as session:
        jobs = set((await session.scalars(select(Job.kind))).all())
        kinds = list((await session.scalars(select(Event.event_type))).all())
    assert "sync.now" in jobs
    assert "quality.applied" in kinds


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/sync"), ("GET", "/apply/plan"), ("POST", "/apply")],
)
async def test_every_call_that_needs_the_rules_says_so_when_they_are_off(
    client: httpx.AsyncClient, services: FakeServices, method: str, path: str
) -> None:
    refused = await client.request(method, f"{QUALITY}{path}")

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "disabled"


async def test_a_service_that_cannot_be_asked_for_the_plan_is_a_bad_gateway(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.sonarr_fake.down = True
    await turn_on(client)

    plan = await client.get(f"{QUALITY}/apply/plan")

    assert plan.status_code == 502
    assert plan.json()["detail"] == {"code": "unreachable", "message": "Sonarr: not reachable"}


async def test_nobody_but_an_admin_reaches_any_of_it(
    app: FastAPI, anonymous_client: httpx.AsyncClient
) -> None:
    unauthorised = [
        await anonymous_client.get(QUALITY),
        await anonymous_client.post(f"{QUALITY}/sync"),
        await anonymous_client.post(f"{QUALITY}/apply"),
        await anonymous_client.get(SETTINGS),
    ]

    assert [response.status_code for response in unauthorised] == [401, 401, 401, 401]
    # A reader is stopped by the list of what readers may reach (``READER_ROUTES``).
    assert not any(
        reader_may(method, path)
        for method, path in [
            ("GET", QUALITY),
            ("POST", f"{QUALITY}/sync"),
            ("GET", f"{QUALITY}/apply/plan"),
            ("POST", f"{QUALITY}/apply"),
            ("GET", SETTINGS),
            ("PATCH", SETTINGS),
        ]
    )


async def test_a_sync_or_apply_while_one_runs_is_a_conflict_named_busy(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    gate = asyncio.Event()
    services.radarr_fake.gate = gate
    await turn_on(client)
    running = asyncio.create_task(client.post(f"{QUALITY}/apply"))
    await services.radarr_fake.entered.wait()

    sync = await client.post(f"{QUALITY}/sync")
    apply = await client.post(f"{QUALITY}/apply")
    gate.set()
    finished = await running

    assert (sync.status_code, apply.status_code) == (409, 409)
    assert sync.json()["detail"]["code"] == apply.json()["detail"]["code"] == "busy"
    assert finished.status_code == 200


async def test_a_service_that_fails_while_moving_is_named_under_failed(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.sonarr_fake.down = True
    services.radarr_fake.titles = [movie(1, 1)]
    await turn_on(client)

    applied = await client.post(f"{QUALITY}/apply")

    assert applied.status_code == 200
    assert applied.json()["failed"] == {"sonarr": "Sonarr: not reachable"}
    assert applied.json()["moved"]["radarr"] == 1
