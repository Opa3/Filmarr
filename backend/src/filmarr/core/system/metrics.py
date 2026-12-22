"""Prometheus metrics in the text format (docs/betrieb.md#überwachung, FP-18.3).

Counts and times come from the database; what the services say about themselves comes from the
last run of ``problems.services`` (``readings.py``), so a scrape asks no service. Labels name
kinds, states, sources and folders, never a title or a person: titles, requests and the
people behind them stay out on purpose.
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr import __version__
from filmarr.core.system.readings import Readings, spaces
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.jobs import Job, JobSchedule, JobStatus
from filmarr.db.models.problems import ACTIVE_STATES, Problem, ProblemKind
from filmarr.db.models.sync import SyncState

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
HEALTH_LEVELS = ("notice", "warning", "error")
"""Levels of the services' own health checks that count; ``ok`` lines say nothing."""

type Labels = Mapping[str, str]
type Sample = tuple[Labels, float]


@dataclass(frozen=True)
class Runtime:
    """What only the running application knows."""

    uptime_seconds: float
    live_connections: int
    readings: Readings | None
    """The last round of asking the services; ``None`` until the first one after the start."""
    last_backup_at: datetime | None
    """Time of the newest full backup in ``/config/backups``."""


async def render_metrics(
    session_factory: async_sessionmaker[AsyncSession], runtime: Runtime
) -> str:
    out = _Exposition()
    out.add("filmarr_info", "gauge", "Version of Filmarr.", [({"version": __version__}, 1)])
    out.add(
        "filmarr_uptime_seconds",
        "gauge",
        "Seconds since Filmarr started.",
        [({}, round(runtime.uptime_seconds, 1))],
    )
    out.add(
        "filmarr_live_connections",
        "gauge",
        "Open live connections of browser tabs.",
        [({}, runtime.live_connections)],
    )
    if runtime.last_backup_at is not None:
        out.add(
            "filmarr_last_backup_timestamp_seconds",
            "gauge",
            "Time of the newest full backup.",
            [({}, runtime.last_backup_at.timestamp())],
        )
    async with session_factory() as session:
        await _jobs(session, out)
        await _sync(session, out)
        await _problems(session, out)
        await _connections(session, out)
    if runtime.readings is not None:
        _services(runtime.readings, out)
    return out.text()


async def _jobs(session: AsyncSession, out: "_Exposition") -> None:
    rows = await session.execute(select(Job.status, func.count()).group_by(Job.status))
    counts = {str(status): int(count) for status, count in rows.all()}
    out.add(
        "filmarr_jobs",
        "gauge",
        "Background jobs by status. Finished jobs are purged after some days.",
        [({"status": status.value}, counts.get(status.value, 0)) for status in JobStatus],
    )
    failed = await session.execute(
        select(Job.kind, func.count()).where(Job.status == JobStatus.FAILED).group_by(Job.kind)
    )
    out.add(
        "filmarr_jobs_failed",
        "gauge",
        "Failed background jobs by kind, as long as they are kept.",
        [({"kind": kind}, count) for kind, count in failed.all()],
    )
    schedules = (await session.scalars(select(JobSchedule).order_by(JobSchedule.name))).all()
    out.add(
        "filmarr_schedule_enabled",
        "gauge",
        "Recurring jobs: 1 switched on, 0 off.",
        [({"schedule": schedule.name}, int(schedule.enabled)) for schedule in schedules],
    )
    out.add(
        "filmarr_schedule_last_run_timestamp_seconds",
        "gauge",
        "When a recurring job was last started.",
        [
            ({"schedule": schedule.name}, schedule.last_run_at.timestamp())
            for schedule in schedules
            if schedule.last_run_at is not None
        ],
    )


async def _sync(session: AsyncSession, out: "_Exposition") -> None:
    states = (await session.scalars(select(SyncState).order_by(SyncState.source))).all()
    out.add(
        "filmarr_sync_last_run_timestamp_seconds",
        "gauge",
        "When a source of the sync with the services was last read.",
        [
            ({"source": state.source}, state.last_run_at.timestamp())
            for state in states
            if state.last_run_at is not None
        ],
    )
    out.add(
        "filmarr_sync_last_ok_timestamp_seconds",
        "gauge",
        "When a source of the sync was last read without an error.",
        [
            ({"source": state.source}, state.last_ok_at.timestamp())
            for state in states
            if state.last_ok_at is not None
        ],
    )
    out.add(
        "filmarr_sync_failures",
        "gauge",
        "Failed reads of a source of the sync in a row (0: the last one went through).",
        [({"source": state.source}, state.failures) for state in states],
    )


async def _problems(session: AsyncSession, out: "_Exposition") -> None:
    rows = await session.execute(
        select(Problem.kind, Problem.state, func.count())
        .where(Problem.state.in_(ACTIVE_STATES))
        .group_by(Problem.kind, Problem.state)
    )
    counts = {(str(kind), str(state)): int(count) for kind, state, count in rows.all()}
    out.add(
        "filmarr_problems",
        "gauge",
        "Interventions (Eingriffe) that wait for a person, by kind: open now or put off.",
        [
            ({"kind": kind.value, "state": state.value}, counts.get((kind.value, state.value), 0))
            for kind in ProblemKind
            for state in ACTIVE_STATES
        ],
    )


async def _connections(session: AsyncSession, out: "_Exposition") -> None:
    connections = (
        await session.scalars(
            select(Connection).where(Connection.enabled.is_(True)).order_by(Connection.kind)
        )
    ).all()
    out.add(
        "filmarr_connection_up",
        "gauge",
        "Switched-on connections to the services: 1 if the last check went through.",
        [
            ({"service": connection.kind.value}, int(connection.state is ConnectionState.OK))
            for connection in connections
        ],
    )
    out.add(
        "filmarr_connection_state",
        "gauge",
        "What the last check of a connection found: 1 for its state, 0 for the others.",
        [
            (
                {"service": connection.kind.value, "state": state.value},
                int(connection.state is state),
            )
            for connection in connections
            for state in ConnectionState
        ],
    )
    out.add(
        "filmarr_connection_failures",
        "gauge",
        "Failed checks of a connection in a row.",
        [({"service": connection.kind.value}, connection.failures) for connection in connections],
    )
    out.add(
        "filmarr_connection_last_ok_timestamp_seconds",
        "gauge",
        "When a check of a connection last went through.",
        [
            ({"service": connection.kind.value}, connection.last_ok_at.timestamp())
            for connection in connections
            if connection.last_ok_at is not None
        ],
    )
    out.add(
        "filmarr_webhook_last_timestamp_seconds",
        "gauge",
        "When a service last sent a webhook.",
        [
            ({"service": connection.kind.value}, connection.last_webhook_at.timestamp())
            for connection in connections
            if connection.last_webhook_at is not None
        ],
    )


def _services(readings: Readings, out: "_Exposition") -> None:
    out.add(
        "filmarr_services_read_timestamp_seconds",
        "gauge",
        "When the services were last asked about their health and free space.",
        [({}, readings.at.timestamp())],
    )
    answered = [reading for reading in readings.services if reading.ok]
    out.add(
        "filmarr_service_answered",
        "gauge",
        "Services asked about their health and free space: 1 if they answered.",
        [({"service": reading.kind.value}, int(reading.ok)) for reading in readings.services],
    )
    health: list[Sample] = []
    for reading in answered:
        levels = [str(line.level) for line in reading.health] + ["warning"] * len(reading.issues)
        health.extend(
            ({"service": reading.kind.value, "level": level}, levels.count(level))
            for level in HEALTH_LEVELS
        )
    out.add(
        "filmarr_service_health_messages",
        "gauge",
        "Messages of the services' own health checks by level (Bazarr's count as warnings).",
        health,
    )
    free: list[Sample] = []
    total: list[Sample] = []
    for reading in answered:
        for space in spaces(reading):
            labels = {"service": reading.kind.value, "path": space.path or ""}
            if space.free_bytes is not None:
                free.append((labels, space.free_bytes))
            if space.total_bytes is not None:
                total.append((labels, space.total_bytes))
    out.add(
        "filmarr_disk_free_bytes",
        "gauge",
        "Free space of the root folders of Radarr and Sonarr and of the download clients' "
        "folders (path empty for a download client).",
        free,
    )
    out.add(
        "filmarr_disk_total_bytes",
        "gauge",
        "Size of the disk of a root folder or download folder, where the service names it.",
        total,
    )


class _Exposition:
    def __init__(self) -> None:
        self._lines: list[str] = []

    def add(self, name: str, kind: str, help_text: str, samples: Iterable[Sample]) -> None:
        self._lines.append(f"# HELP {name} {help_text}")
        self._lines.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            self._lines.append(f"{name}{_labels(labels)} {_number(value)}")

    def text(self) -> str:
        return "\n".join(self._lines) + "\n"


def _labels(labels: Labels) -> str:
    if not labels:
        return ""
    inner = ",".join(f'{key}="{_escape(value)}"' for key, value in labels.items())
    return "{" + inner + "}"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _number(value: float) -> str:
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    return repr(float(value))
