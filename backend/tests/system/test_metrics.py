"""``/metrics`` for Prometheus (FP-18.3): only with the API key, no titles and no people."""

from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI

from filmarr.api.security import SESSION_COOKIE
from filmarr.backup import create_backup
from filmarr.core.auth import AuthMethod, Principal, Role
from filmarr.core.system.metrics import CONTENT_TYPE, _Exposition
from filmarr.core.system.readings import Readings, ServiceReading, get_readings
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.jobs import Job, JobStatus
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.sync import SyncState
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.download_clients.base import ClientOverview
from filmarr.integrations.managers.base import DiskSpace, HealthLevel, HealthMessage, RootFolder
from filmarr.integrations.subtitles.base import HealthIssue

GB = 1024**3
AT = datetime(2026, 12, 10, 18, 0, tzinfo=UTC)


@pytest.fixture
async def stopped(app: FastAPI) -> FastAPI:
    """Without the job worker: no job of the start changes the counts under the test."""
    await app.state.job_worker.stop()
    return app


async def _key(app: FastAPI) -> str:
    key: str = await app.state.auth.create_api_key()
    return key


async def test_metrics_need_the_api_key(app: FastAPI, anonymous_client: httpx.AsyncClient) -> None:
    key = await _key(app)

    nothing = await anonymous_client.get("/metrics")
    wrong = await anonymous_client.get("/metrics", headers={"Authorization": "Bearer nope"})
    wrong_header = await anonymous_client.get("/metrics", headers={"X-Api-Key": "nope"})
    bearer = await anonymous_client.get("/metrics", headers={"Authorization": f"Bearer {key}"})
    header = await anonymous_client.get("/metrics", headers={"X-Api-Key": key})

    assert (nothing.status_code, wrong.status_code, wrong_header.status_code) == (401, 401, 401)
    assert nothing.headers["www-authenticate"] == "Bearer"
    assert "filmarr_" not in nothing.text
    assert (bearer.status_code, header.status_code) == (200, 200)
    assert bearer.headers["content-type"] == CONTENT_TYPE
    assert "# TYPE filmarr_info gauge" in bearer.text


async def test_a_login_opens_no_metrics(app: FastAPI, anonymous_client: httpx.AsyncClient) -> None:
    auth = app.state.auth
    admin = auth.issue_session(Principal(name="mara", method=AuthMethod.LOCAL, role=Role.ADMIN))
    anonymous_client.cookies.set(SESSION_COOKIE, auth.encode_session(admin))

    assert (await anonymous_client.get("/api/v1/system/status")).status_code == 200
    assert (await anonymous_client.get("/metrics")).status_code == 401


async def test_metrics_count_jobs_sync_problems_and_connections(
    stopped: FastAPI, client: httpx.AsyncClient
) -> None:
    app = stopped
    async with app.state.session_factory() as session:
        session.add_all(
            [
                Job(kind="sync.radarr", status=JobStatus.FAILED, last_error="Dune: timeout"),
                Job(kind="sync.radarr", status=JobStatus.FAILED),
                Job(kind="system.backup", status=JobStatus.SUCCEEDED),
                SyncState(
                    source="radarr.queue",
                    last_run_at=AT,
                    last_ok_at=AT.replace(hour=17),
                    failures=2,
                    last_error="refused",
                ),
                Problem(
                    key="stalled:1",
                    kind=ProblemKind.STALLED,
                    state=ProblemState.OPEN,
                    detail="Dune: Part Two hängt",
                ),
                Problem(
                    key="approval:7",
                    kind=ProblemKind.APPROVAL,
                    state=ProblemState.SNOOZED,
                    detail="Wunsch von Anna Beispiel",
                    decided_by="Anna Beispiel",
                ),
                Problem(key="stalled:2", kind=ProblemKind.STALLED, state=ProblemState.RESOLVED),
                Connection(
                    kind=ServiceKind.RADARR,
                    name="Radarr bei Anna",
                    base_url="http://radarr:7878",
                    webhook_secret="-",
                    state=ConnectionState.OK,
                    last_ok_at=AT,
                    last_webhook_at=AT,
                ),
                Connection(
                    kind=ServiceKind.SONARR,
                    name="Sonarr",
                    base_url="http://sonarr:8989",
                    webhook_secret="-",
                    state=ConnectionState.DOWN,
                    failures=3,
                ),
                Connection(
                    kind=ServiceKind.BAZARR,
                    name="Bazarr",
                    base_url="http://bazarr:6767",
                    webhook_secret="-",
                    enabled=False,
                ),
            ]
        )
        await session.commit()

    text = (await client.get("/metrics")).text

    assert 'filmarr_jobs{status="failed"} 2' in text
    assert 'filmarr_jobs{status="running"} 0' in text
    assert 'filmarr_jobs_failed{kind="sync.radarr"} 2' in text
    assert f'filmarr_sync_last_run_timestamp_seconds{{source="radarr.queue"}} {AT.timestamp()}' in (
        text
    )
    assert 'filmarr_sync_failures{source="radarr.queue"} 2' in text
    assert 'filmarr_problems{kind="stalled",state="open"} 1' in text
    assert 'filmarr_problems{kind="approval",state="snoozed"} 1' in text
    assert 'filmarr_problems{kind="not_found",state="open"} 0' in text
    assert 'state="resolved"' not in text
    assert 'filmarr_connection_up{service="radarr"} 1' in text
    assert 'filmarr_connection_up{service="sonarr"} 0' in text
    assert 'filmarr_connection_state{service="sonarr",state="down"} 1' in text
    assert 'filmarr_connection_state{service="sonarr",state="ok"} 0' in text
    assert 'filmarr_connection_failures{service="sonarr"} 3' in text
    assert f'filmarr_webhook_last_timestamp_seconds{{service="radarr"}} {AT.timestamp()}' in text
    assert 'service="bazarr"' not in text  # switched off
    # No titles, no people, no names given to connections, no errors in the words of a service.
    for private in ("Dune", "Anna", "Beispiel", "Radarr bei", "timeout", "refused"):
        assert private not in text


async def test_metrics_show_what_the_services_said_last(
    stopped: FastAPI, client: httpx.AsyncClient
) -> None:
    app = stopped

    def config(kind: ServiceKind) -> ConnectionConfig:
        return ConnectionConfig(id=1, kind=kind, name="x", base_url=f"http://{kind.value}")

    before = (await client.get("/metrics")).text
    get_readings(app.state.context).keep(
        Readings(
            at=AT,
            services=(
                ServiceReading(
                    ServiceKind.RADARR,
                    config(ServiceKind.RADARR),
                    health=(
                        HealthMessage(source="a", level=HealthLevel.NOTICE, message="Update"),
                        HealthMessage(source="b", level=HealthLevel.ERROR, message="Dune fehlt"),
                        HealthMessage(source="c", level=HealthLevel.ERROR, message="x"),
                    ),
                    root_folders=(RootFolder(id=1, path="/movies", accessible=True),),
                    disks=(DiskSpace(path="/", free_bytes=20 * GB, total_bytes=100 * GB),),
                ),
                ServiceReading(
                    ServiceKind.BAZARR,
                    config(ServiceKind.BAZARR),
                    issues=(HealthIssue(subject="/movies", message="No access"),),
                ),
                ServiceReading(
                    ServiceKind.SABNZBD,
                    config(ServiceKind.SABNZBD),
                    client=ClientOverview(free_space_bytes=5 * GB, total_space_bytes=10 * GB),
                ),
                ServiceReading(ServiceKind.SONARR, config(ServiceKind.SONARR), error="timed out"),
            ),
        )
    )

    text = (await client.get("/metrics")).text

    assert "filmarr_services_read_timestamp_seconds" not in before
    assert f"filmarr_services_read_timestamp_seconds {AT.timestamp()}" in text
    assert 'filmarr_service_answered{service="sonarr"} 0' in text
    assert 'filmarr_service_answered{service="radarr"} 1' in text
    assert 'filmarr_service_health_messages{service="radarr",level="error"} 2' in text
    assert 'filmarr_service_health_messages{service="radarr",level="notice"} 1' in text
    assert 'filmarr_service_health_messages{service="bazarr",level="warning"} 1' in text
    assert f'filmarr_disk_free_bytes{{service="radarr",path="/movies"}} {20 * GB}' in text
    assert f'filmarr_disk_total_bytes{{service="radarr",path="/movies"}} {100 * GB}' in text
    assert f'filmarr_disk_free_bytes{{service="sabnzbd",path=""}} {5 * GB}' in text
    assert "Dune" not in text
    assert "timed out" not in text


async def test_metrics_know_the_newest_full_backup(
    stopped: FastAPI, client: httpx.AsyncClient
) -> None:
    assert "filmarr_last_backup_timestamp_seconds" not in (await client.get("/metrics")).text

    backup = create_backup(stopped.state.settings, label="manual")
    text = (await client.get("/metrics")).text

    assert f"filmarr_last_backup_timestamp_seconds {backup.created_at.timestamp()}" in text


def test_label_values_are_escaped() -> None:
    out = _Exposition()
    out.add("x", "gauge", "Help.", [({"path": 'a"b\\c\nd'}, 1), ({}, 0.5)])

    assert out.text() == '# HELP x Help.\n# TYPE x gauge\nx{path="a\\"b\\\\c\\nd"} 1\nx 0.5\n'
