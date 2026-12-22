"""System page API: status, jobs, schedules, logs and the restart."""

import asyncio
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete

from filmarr import __version__, restart
from filmarr.config import Settings
from filmarr.core.system.readings import Readings, ServiceReading, get_readings
from filmarr.db.migrate import head_revision
from filmarr.db.models.connections import Connection
from filmarr.db.models.jobs import Job, JobStatus
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.download_clients.base import ClientOverview
from filmarr.integrations.managers.base import DiskSpace, HealthLevel, HealthMessage, RootFolder
from filmarr.integrations.subtitles.base import HealthIssue
from filmarr.jobs.handlers.maintenance import PURGE_KIND
from filmarr.logging import register_secret

GB = 1024**3


class _FakeServer:
    should_exit = False


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeServer]:
    """As if Filmarr ran with ``filmarr serve``: a restart sets ``should_exit``."""
    fake = _FakeServer()
    monkeypatch.setattr(restart, "DELAY_SECONDS", 0)
    restart.attach(fake)
    yield fake
    restart.attach(None)


async def test_healthz_reports_ok(anonymous_client: httpx.AsyncClient) -> None:
    response = await anonymous_client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_system_status(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/system/status")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "version",
        "db_revision",
        "started_at",
        "uptime_seconds",
        "can_restart",
        "pending_restore",
        "restored",
    }
    assert body["version"] == __version__
    assert body["db_revision"] == head_revision()
    assert body["uptime_seconds"] >= 0
    started = datetime.fromisoformat(body["started_at"])
    assert timedelta(0) <= datetime.now(UTC) - started < timedelta(minutes=1)
    assert body["can_restart"] is False
    assert body["pending_restore"] is None
    assert body["restored"] is None


async def test_openapi_is_served_under_api(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/openapi.json")

    assert response.status_code == 200
    assert "/api/v1/system/status" in response.json()["paths"]
    assert (await client.get("/api/docs")).status_code == 200


async def test_startup_creates_database_and_key(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    assert settings.database_path.is_file()
    assert settings.secret_key_path.is_file()


# ------------------------------------------------------------------------------------ jobs


async def test_jobs_list_cancel_and_retry(app: FastAPI, client: httpx.AsyncClient) -> None:
    job = await app.state.jobs.enqueue(PURGE_KIND, delay=timedelta(hours=1))

    listed = await client.get(
        "/api/v1/system/jobs", params={"status": "queued", "kind": PURGE_KIND}
    )
    assert [item["id"] for item in listed.json()] == [job.id]
    assert listed.json()[0]["kind"] == PURGE_KIND

    assert (await client.post(f"/api/v1/system/jobs/{job.id}/retry")).status_code == 409
    assert (await client.post(f"/api/v1/system/jobs/{job.id}/cancel")).status_code == 204
    assert (await client.post(f"/api/v1/system/jobs/{job.id}/cancel")).status_code == 409

    cancelled = await client.get(
        "/api/v1/system/jobs", params={"status": ["cancelled"], "kind": PURGE_KIND}
    )
    assert [item["id"] for item in cancelled.json()] == [job.id]

    retried = await client.post(f"/api/v1/system/jobs/{job.id}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] in (JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.SUCCEEDED)

    assert (await client.post("/api/v1/system/jobs/999/retry")).status_code == 404
    assert (await client.post("/api/v1/system/jobs/999/cancel")).status_code == 404


async def test_schedules(client: httpx.AsyncClient) -> None:
    listed = (await client.get("/api/v1/system/schedules")).json()
    names = [item["name"] for item in listed]
    assert names == sorted(names)
    assert {PURGE_KIND, "system.backup"} <= set(names)
    purge = next(item for item in listed if item["name"] == PURGE_KIND)
    assert purge["interval_seconds"] == 86400
    assert purge["enabled"] is True

    changed = await client.patch(f"/api/v1/system/schedules/{PURGE_KIND}", json={"enabled": False})
    assert changed.status_code == 200
    assert changed.json()["enabled"] is False

    run = await client.post(f"/api/v1/system/schedules/{PURGE_KIND}/run")
    assert run.status_code == 202
    assert run.json()["schedule_name"] == PURGE_KIND

    assert (await client.post("/api/v1/system/schedules/nope/run")).status_code == 404
    unknown = await client.patch("/api/v1/system/schedules/nope", json={"enabled": True})
    assert unknown.status_code == 404


# ------------------------------------------------------------------------------------ logs


async def test_logs_are_masked_and_filtered(client: httpx.AsyncClient) -> None:
    register_secret("very-secret-token")
    logging.getLogger("filmarr.test").warning("Token very-secret-token rejected")
    logging.getLogger("filmarr.test").info("Just so")

    warnings = (await client.get("/api/v1/system/logs", params={"level": "WARNING"})).json()
    assert warnings[-1]["message"] == "Token *** rejected"
    assert all(line["level"] in ("WARNING", "ERROR", "CRITICAL") for line in warnings)

    everything = (await client.get("/api/v1/system/logs")).json()
    assert everything[-1]["message"] == "Just so"
    assert everything[0]["message"].startswith("Starting Filmarr")
    newer = await client.get("/api/v1/system/logs", params={"after": everything[-1]["id"]})
    assert newer.json() == []
    assert not any(line["logger"] == "uvicorn.access" for line in everything)


async def test_the_api_key_is_masked_on_the_log_page(client: httpx.AsyncClient) -> None:
    # Whoever reads the log page is an admin, but a key shown there would end up in
    # screenshots and bug reports.
    key = client.headers["X-Api-Key"]
    logging.getLogger("filmarr.test").warning("request with key %s failed", key)

    lines = (await client.get("/api/v1/system/logs")).text

    assert key not in lines


# --------------------------------------------------------------------------------- restart


async def test_restart_needs_filmarr_serve(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/system/status")).json()["can_restart"] is False

    response = await client.post("/api/v1/system/restart")

    assert response.status_code == 409
    assert "Container" in response.json()["detail"]


async def test_restart_stops_the_server(
    client: httpx.AsyncClient, server: _FakeServer, anonymous_client: httpx.AsyncClient
) -> None:
    assert (await client.get("/api/v1/system/status")).json()["can_restart"] is True
    assert (await anonymous_client.post("/api/v1/system/restart")).status_code == 401

    response = await client.post("/api/v1/system/restart")

    assert response.status_code == 202
    assert response.json() == {"restarting": True}
    assert restart.requested()
    await asyncio.sleep(0.01)
    assert server.should_exit is True
    events = (await client.get("/api/v1/events", params={"event_type": "system.restart"})).json()
    assert [(event["actor"], event["message"]) for event in events] == [
        ("user:api", "Neustart durch api")
    ]


# -------------------------------------------------------------------- what services report


@pytest.fixture
async def stopped(app: FastAPI) -> FastAPI:
    """Without the job worker: the round at the start would ask services that are not there and
    replace the readings the test keeps."""
    await app.state.job_worker.stop()
    return app


async def _connection(app: FastAPI, kind: ServiceKind, *, enabled: bool = True) -> int:
    async with app.state.session_factory() as session:
        row = Connection(
            kind=kind,
            name=kind.value.capitalize(),
            base_url=f"http://{kind.value}:1234",
            public_url=f"https://{kind.value}.example" if kind is ServiceKind.RADARR else None,
            webhook_secret="-",
            enabled=enabled,
        )
        session.add(row)
        await session.commit()
        return row.id


def _config(kind: ServiceKind, connection_id: int) -> ConnectionConfig:
    public = f"https://{kind.value}.example" if kind is ServiceKind.RADARR else None
    return ConnectionConfig(
        id=connection_id,
        kind=kind,
        name=kind.value.capitalize(),
        base_url=f"http://{kind.value}:1234",
        public_url=public,
    )


async def test_service_reports_before_the_first_round(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/system/services")

    assert response.status_code == 200
    body = response.json()
    assert (body["read_at"], body["services"], body["low_space_gb"]) == (None, [], 50)


async def test_service_reports_show_health_and_space_as_read(
    stopped: FastAPI, client: httpx.AsyncClient
) -> None:
    app = stopped
    radarr = await _connection(app, ServiceKind.RADARR)
    bazarr = await _connection(app, ServiceKind.BAZARR)
    sabnzbd = await _connection(app, ServiceKind.SABNZBD)
    qbittorrent = await _connection(app, ServiceKind.QBITTORRENT)
    prowlarr = await _connection(app, ServiceKind.PROWLARR)
    gone = await _connection(app, ServiceKind.SONARR, enabled=False)
    at = datetime(2026, 12, 10, 18, 0, tzinfo=UTC)
    get_readings(app.state.context).keep(
        Readings(
            at=at,
            services=(
                ServiceReading(
                    ServiceKind.RADARR,
                    _config(ServiceKind.RADARR, radarr),
                    health=(
                        HealthMessage(
                            source="UpdateCheck",
                            level=HealthLevel.NOTICE,
                            message="New update is available",
                            wiki_url="https://wiki.servarr.com/radarr/system#new-update",
                        ),
                        HealthMessage(
                            source="Odd",
                            level=HealthLevel.ERROR,
                            message="Odd link",
                            wiki_url="javascript:alert(1)",
                        ),
                    ),
                    root_folders=(
                        RootFolder(id=1, path="/movies", accessible=True, free_bytes=20 * GB),
                        RootFolder(id=2, path="/gone", accessible=False),
                    ),
                    disks=(DiskSpace(path="/movies", free_bytes=20 * GB, total_bytes=100 * GB),),
                ),
                ServiceReading(
                    ServiceKind.BAZARR,
                    _config(ServiceKind.BAZARR, bazarr),
                    issues=(HealthIssue(subject="/movies", message="No access"),),
                ),
                ServiceReading(
                    ServiceKind.SABNZBD,
                    _config(ServiceKind.SABNZBD, sabnzbd),
                    client=ClientOverview(free_space_bytes=200 * GB, total_space_bytes=400 * GB),
                ),
                ServiceReading(
                    ServiceKind.QBITTORRENT,
                    _config(ServiceKind.QBITTORRENT, qbittorrent),
                    client=ClientOverview(),
                ),
                ServiceReading(
                    ServiceKind.PROWLARR,
                    _config(ServiceKind.PROWLARR, prowlarr),
                    error="Prowlarr: connection refused",
                ),
                ServiceReading(ServiceKind.SONARR, _config(ServiceKind.SONARR, gone)),
            ),
        )
    )

    body = (await client.get("/api/v1/system/services")).json()

    assert datetime.fromisoformat(body["read_at"]) == at
    assert body["checking"] is True  # the round at the start waits for the stopped worker
    reports = {report["kind"]: report for report in body["services"]}
    assert list(reports) == ["radarr", "bazarr", "sabnzbd", "qbittorrent", "prowlarr"]
    assert reports["radarr"]["link"] == "https://radarr.example/system/status"
    assert reports["radarr"]["health"] == [
        {
            "source": "UpdateCheck",
            "level": "notice",
            "message": "New update is available",
            "wiki_url": "https://wiki.servarr.com/radarr/system#new-update",
        },
        {"source": "Odd", "level": "error", "message": "Odd link", "wiki_url": None},
    ]
    assert reports["radarr"]["space"] == [
        {
            "path": "/movies",
            "free_bytes": 20 * GB,
            "total_bytes": 100 * GB,
            "accessible": True,
            "low": True,
        },
        {
            "path": "/gone",
            "free_bytes": None,
            "total_bytes": None,
            "accessible": False,
            "low": False,
        },
    ]
    assert reports["bazarr"]["health"] == [
        {"source": "/movies", "level": "warning", "message": "No access", "wiki_url": None}
    ]
    assert reports["sabnzbd"]["link"] == "http://sabnzbd:1234"
    assert reports["sabnzbd"]["space"] == [
        {
            "path": None,
            "free_bytes": 200 * GB,
            "total_bytes": 400 * GB,
            "accessible": True,
            "low": False,
        }
    ]
    assert reports["qbittorrent"]["space"] == []
    assert reports["prowlarr"]["error"] == "Prowlarr: connection refused"
    assert (reports["prowlarr"]["health"], reports["prowlarr"]["space"]) == ([], [])


async def test_checking_the_services_queues_one_round(
    stopped: FastAPI, client: httpx.AsyncClient
) -> None:
    async with stopped.state.session_factory() as session:
        await session.execute(delete(Job))
        await session.commit()
    assert (await client.get("/api/v1/system/services")).json()["checking"] is False

    first = await client.post("/api/v1/system/services/check")
    second = await client.post("/api/v1/system/services/check")

    assert (first.status_code, second.status_code) == (202, 202)
    queued = await stopped.state.jobs.list(kind="problems.services")
    assert len(queued) == 1
    assert (await client.get("/api/v1/system/services")).json()["checking"] is True
