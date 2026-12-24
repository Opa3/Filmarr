"""System information, the services' own reports, jobs, schedules, logs, backups with upload
and restore, and restart."""

import asyncio
import logging
import time
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi import status as http_status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr import __version__, restart
from filmarr.api import backup_upload
from filmarr.api.deps import (
    ContextDep,
    CurrentUserDep,
    FreshLogin,
    JobsDep,
    SessionDep,
    SettingsDep,
    SettingsStoreDep,
)
from filmarr.backup import (
    BackupError,
    BackupInfo,
    BackupInUseError,
    BackupKind,
    StartRestore,
    cancel_restore,
    create_backup,
    delete_backup,
    find_backup,
    list_backups,
    pending_restore,
    schedule_restore,
)
from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.events import record
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import ServiceReading, get_readings, spaces
from filmarr.core.system.setup_check import CheckStatus, SetupChecker, SetupReport
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection
from filmarr.db.models.jobs import Job, JobSchedule, JobStatus
from filmarr.integrations.base import ServiceKind
from filmarr.jobs.handlers.problems import SERVICES, ask_services_soon
from filmarr.jobs.queue import ACTIVE_STATUSES
from filmarr.jobs.registry import JobRegistry, RecurringJob
from filmarr.logbuffer import LogBuffer

router = APIRouter(prefix="/system", tags=["system"])


class PendingOut(BaseModel):
    backup: str
    requested_at: datetime | None


class RestoredOut(BaseModel):
    backup: str
    safety_backup: str | None
    """The state before the restore, to go back."""
    error: str | None
    """Why it did not happen; Filmarr then started with the state it had."""
    at: datetime
    """This start."""


class SystemStatus(BaseModel):
    version: str
    db_revision: str
    started_at: datetime
    uptime_seconds: int
    can_restart: bool = False
    """Filmarr can restart itself (``POST /system/restart``)."""
    pending_restore: PendingOut | None = None
    """A backup marked to be restored at the next start."""
    restored: RestoredOut | None = None
    """A marked restore ran at this start, or failed."""


@router.get("/status")
async def status(request: Request, settings: SettingsDep) -> SystemStatus:
    state = request.app.state
    outcome: StartRestore | None = getattr(state, "restore_outcome", None)
    pending = await asyncio.to_thread(pending_restore, settings)
    return SystemStatus(
        version=__version__,
        db_revision=state.db_revision,
        started_at=state.started_at_time,
        uptime_seconds=int(time.monotonic() - state.started_at),
        can_restart=restart.available(),
        pending_restore=PendingOut(backup=pending.backup, requested_at=pending.requested_at)
        if pending
        else None,
        restored=RestoredOut(
            backup=outcome.backup,
            safety_backup=outcome.safety_backup,
            error=outcome.error,
            at=state.started_at_time,
        )
        if outcome
        else None,
    )


class RestartOut(BaseModel):
    restarting: bool = True


@router.post("/restart", status_code=http_status.HTTP_202_ACCEPTED)
async def restart_now(session: SessionDep, user: CurrentUserDep) -> RestartOut:
    """Stop and start Filmarr again, in the same container. A marked restore runs at that
    start. 409 if this process cannot restart itself (not started with ``filmarr serve``): then
    restart the container."""
    if not restart.available():
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            "Filmarr kann sich hier nicht selbst neu starten; bitte den Container neu starten",
        )
    record(session, "system.restart", f"Neustart durch {user.name}", actor=user.actor)
    await session.commit()
    restart.request()
    return RestartOut()


# --- What the services report ---------------------------------------------------------------

type HealthLevelOut = Literal["ok", "notice", "warning", "error"]

_STATUS_PAGES = {
    ServiceKind.RADARR: "/system/status",
    ServiceKind.SONARR: "/system/status",
    ServiceKind.PROWLARR: "/system/status",
    ServiceKind.BAZARR: "/system/status",
}
"""Where a service shows its own health, below its address."""


class HealthLineOut(BaseModel):
    source: str
    """The service's name of the check (``UpdateCheck``) or, at Bazarr, what it is about."""
    level: HealthLevelOut
    """Bazarr gives none: its reports count as ``warning``."""
    message: str
    """The service's own words."""
    wiki_url: str | None = None
    """The service's help on this check, where it names one."""


class SpaceOut(BaseModel):
    path: str | None
    """A root folder; ``None`` for a download client, which names no folder."""
    free_bytes: int | None
    total_bytes: int | None
    """Size of the disk. Unknown for qBittorrent and when the service does not say."""
    accessible: bool = True
    """The service can reach the root folder."""
    low: bool = False
    """Less free than the setting of the interventions allows (``disk_free_min_gb``)."""


class ServiceReportOut(BaseModel):
    kind: ServiceKind
    connection_id: int | None
    name: str | None
    """``None`` if the stored credentials could not be read."""
    link: str | None
    """The service's own page about its state, or its address."""
    error: str | None = None
    """Why it could not be asked. Then ``health`` and ``space`` are empty."""
    health: list[HealthLineOut] = []
    space: list[SpaceOut] = []


class ServicesOut(BaseModel):
    read_at: datetime | None
    """When the services were last asked. ``None``: not yet since the start."""
    checking: bool
    """A round of asking is queued or running."""
    low_space_gb: int
    """From this free space on a disk counts as low (0: never)."""
    services: list[ServiceReportOut]
    """Radarr, Sonarr, Prowlarr, Bazarr, SABnzbd, qBittorrent, as far as they are connected."""


def _web_link(url: str | None) -> str | None:
    """Only links a browser can open safely: a service could send anything."""
    if url and url.startswith(("https://", "http://")):
        return url
    return None


def _report(reading: ServiceReading, low_bytes: int) -> ServiceReportOut:
    config = reading.config
    link = None
    if config is not None:
        link = config.link_url.rstrip("/") + _STATUS_PAGES.get(reading.kind, "")
    report = ServiceReportOut(
        kind=reading.kind,
        connection_id=config.id if config else None,
        name=config.name if config else None,
        link=_web_link(link),
        error=reading.error,
    )
    if reading.error is not None:
        return report

    def low(free: int | None) -> bool:
        return bool(low_bytes) and free is not None and free < low_bytes

    report.health = [
        HealthLineOut(
            source=line.source,
            level=line.level.value,
            message=line.message,
            wiki_url=_web_link(line.wiki_url),
        )
        for line in reading.health
    ] + [
        HealthLineOut(source=issue.subject, level="warning", message=issue.message)
        for issue in reading.issues
    ]
    report.space = [
        SpaceOut(
            path=space.path,
            free_bytes=space.free_bytes,
            total_bytes=space.total_bytes,
            accessible=space.accessible,
            low=low(space.free_bytes),
        )
        for space in spaces(reading)
    ]
    return report


@router.get("/services")
async def service_reports(
    context: ContextDep, session: SessionDep, settings_store: SettingsStoreDep
) -> ServicesOut:
    """What the services report about themselves: health checks of Radarr, Sonarr, Prowlarr and
    Bazarr, free space of the root folders and the download clients. As the job
    ``problems.services`` read it last (every ten minutes); asks no service itself."""
    latest = get_readings(context).latest
    active = set(
        (await session.scalars(select(Connection.id).where(Connection.enabled.is_(True)))).all()
    )
    checking = (
        await session.scalar(
            select(Job.id).where(Job.kind == SERVICES, Job.status.in_(ACTIVE_STATUSES)).limit(1)
        )
    ) is not None
    low_gb = settings_store.get(ProblemSettings).disk_free_min_gb
    reports = [
        _report(reading, low_gb * 1024**3)
        for reading in (latest.services if latest else ())
        # A connection removed or switched off since the last round is not shown any more.
        if reading.config is None or reading.config.id in active
    ]
    return ServicesOut(
        read_at=latest.at if latest else None,
        checking=checking,
        low_space_gb=low_gb,
        services=reports,
    )


class CheckStarted(BaseModel):
    checking: bool = True


@router.post("/services/check", status_code=http_status.HTTP_202_ACCEPTED)
async def check_services(context: ContextDep) -> CheckStarted:
    """Ask the services now instead of at the next round. Also looks for interventions."""
    await ask_services_soon(context)
    return CheckStarted()


# --- Check of the set-up -------------------------------------------------------------------


def _build_setup_checker(context: AppContext) -> SetupChecker:
    return SetupChecker(get_connections(context), context.settings_store)


def _setup_checker(context: ContextDep) -> SetupChecker:
    return context.service(_build_setup_checker)


SetupCheckerDep = Annotated[SetupChecker, Depends(_setup_checker)]


class FindingOut(BaseModel):
    id: str
    """Stable: ``connection.radarr``, ``category.radarr.qbittorrent.unmatched``,
    ``path.root.radarr``, ..."""
    area: Literal["connections", "categories", "paths"]
    subject: str
    """What the line is about."""
    status: CheckStatus
    message: str
    """German sentence, shown as it is."""
    hint: str | None
    """What to do about it."""
    link: str | None
    """Page of the web UI where it can be fixed."""
    examples: list[str]
    """Names of some of the downloads or folders concerned."""


class SetupCheckOut(BaseModel):
    status: CheckStatus
    """The worst result: ``ok``, ``warning`` or ``error``."""
    checked_at: datetime
    findings: list[FindingOut]


def _setup_out(report: SetupReport) -> SetupCheckOut:
    return SetupCheckOut(
        status=report.status,
        checked_at=report.checked_at,
        findings=[
            FindingOut(
                id=finding.id,
                area=finding.area.value,
                subject=finding.subject,
                status=finding.status,
                message=finding.message,
                hint=finding.hint,
                link=finding.link,
                examples=list(finding.examples),
            )
            for finding in report.findings
        ],
    )


@router.get("/setup-check")
async def last_setup_check(checker: SetupCheckerDep) -> SetupCheckOut | None:
    """The result of the last set-up check since the start, or ``null``. Asks nobody."""
    report = checker.latest
    return _setup_out(report) if report is not None else None


@router.post("/setup-check")
async def run_setup_check(checker: SetupCheckerDep) -> SetupCheckOut:
    """Check the whole set-up now: connections, categories of the download clients, folders
    (``docs/betrieb.md#einrichtung-prüfen``). Takes up to a minute. Changes nothing."""
    return _setup_out(await checker.run())


# --- Backups -------------------------------------------------------------------------------


class BackupOut(BaseModel):
    name: str
    kind: BackupKind
    """``full``: database and key (contains the credentials). ``database``: copy taken before
    a migration, without the key."""
    label: str
    size: int
    created_at: datetime
    version: str | None
    revision: str | None
    has_key: bool


def _out(backup: BackupInfo) -> BackupOut:
    return BackupOut(
        name=backup.name,
        kind=backup.kind,
        label=backup.label,
        size=backup.size,
        created_at=backup.created_at,
        version=backup.version,
        revision=backup.revision,
        has_key=backup.has_key,
    )


def _not_found(exc: BackupError) -> HTTPException:
    return HTTPException(http_status.HTTP_404_NOT_FOUND, str(exc))


@router.get("/backups")
async def backups(settings: SettingsDep) -> list[BackupOut]:
    """Backups in ``/config/backups``, newest first."""
    return [_out(backup) for backup in await asyncio.to_thread(list_backups, settings)]


@router.post("/backups", status_code=http_status.HTTP_201_CREATED)
async def backup_now(settings: SettingsDep, session: SessionDep, user: CurrentUserDep) -> BackupOut:
    """Full backup now (database and key)."""
    backup = await asyncio.to_thread(create_backup, settings, label="manual")
    record(
        session,
        "system.backup",
        f"Sicherung angelegt: {backup.name}",
        actor=user.actor,
        data={"backup": backup.name},
    )
    await session.commit()
    return _out(backup)


@router.get("/backups/{name}", response_class=FileResponse)
async def download_backup(name: str, settings: SettingsDep) -> FileResponse:
    """The file itself. A full backup contains the key, so it decrypts the stored credentials."""
    try:
        path = find_backup(settings, name)
    except BackupError as exc:
        raise _not_found(exc) from exc
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@router.delete("/backups/{name}", status_code=http_status.HTTP_204_NO_CONTENT)
async def remove_backup(
    name: str, settings: SettingsDep, session: SessionDep, user: CurrentUserDep
) -> None:
    """409 for the backup marked to be restored at the next start."""
    try:
        await asyncio.to_thread(delete_backup, settings, name)
    except BackupInUseError as exc:
        raise HTTPException(http_status.HTTP_409_CONFLICT, str(exc)) from exc
    except BackupError as exc:
        raise _not_found(exc) from exc
    record(
        session,
        "system.backup_deleted",
        f"Sicherung gelöscht: {name}",
        actor=user.actor,
        data={"backup": name},
    )
    await session.commit()


@router.post(
    "/backups/upload",
    status_code=http_status.HTTP_201_CREATED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_backup(
    request: Request, settings: SettingsDep, session: SessionDep, user: CurrentUserDep
) -> BackupOut:
    """Upload a full backup, from this Filmarr or another one (a move).

    The file is the request body; header ``X-Backup-Filename`` (percent-encoded) only names it
    in messages. Checked as a restore will check it (manifest, version, database revision,
    database undamaged) and kept as backup ``uploaded``; restoring it is a second step. 422 for
    a file that is no backup or is damaged, 409 for a backup of a newer version, 413 above 2 GB.
    """
    backup = await backup_upload.store(request, settings)
    record(
        session,
        "system.backup_uploaded",
        f"Sicherung hochgeladen: {backup.name}",
        actor=user.actor,
        data={"backup": backup.name, "version": backup.version},
    )
    await session.commit()
    return _out(backup)


class RestorePlanned(BaseModel):
    backup: str
    restarting: bool
    """Filmarr restarts now and restores at that start. ``False``: it restores at the next start,
    a restart of the container is needed."""


@router.post(
    "/backups/{name}/restore",
    status_code=http_status.HTTP_202_ACCEPTED,
    dependencies=[FreshLogin],
)
async def restore_at_next_start(
    name: str,
    settings: SettingsDep,
    session: SessionDep,
    user: CurrentUserDep,
    restart_now: Annotated[bool, Query(alias="restart")] = False,
) -> RestorePlanned:
    """Restore this backup at the next start, before the migrations; the current state is
    backed up first. ``restart=true`` restarts Filmarr right away if it can.

    404 for an unknown backup, 409 for one this version cannot use (newer version, damaged).
    """
    try:
        find_backup(settings, name)
    except BackupError as exc:
        raise _not_found(exc) from exc
    try:
        backup = await asyncio.to_thread(schedule_restore, settings, name)
    except BackupError as exc:  # a newer version's or a damaged one
        raise HTTPException(http_status.HTTP_409_CONFLICT, str(exc)) from exc
    record(
        session,
        "system.restore_planned",
        f"Wiederherstellung von {backup.name} für den nächsten Start vorgemerkt",
        actor=user.actor,
        data={"backup": backup.name},
    )
    await session.commit()
    restarting = restart_now and restart.request()
    return RestorePlanned(backup=backup.name, restarting=restarting)


@router.delete("/restore", status_code=http_status.HTTP_204_NO_CONTENT)
async def cancel_planned_restore(
    settings: SettingsDep, session: SessionDep, user: CurrentUserDep
) -> None:
    """Forget a marked restore. 404 if none is marked."""
    pending = await asyncio.to_thread(pending_restore, settings)
    if pending is None or not await asyncio.to_thread(cancel_restore, settings):
        raise HTTPException(
            http_status.HTTP_404_NOT_FOUND, "Es ist keine Wiederherstellung vorgemerkt"
        )
    record(
        session,
        "system.restore_cancelled",
        f"Vorgemerkte Wiederherstellung von {pending.backup} verworfen",
        actor=user.actor,
        data={"backup": pending.backup},
    )
    await session.commit()


# --- Jobs ----------------------------------------------------------------------------------


class JobOut(BaseModel):
    id: int
    kind: str
    status: JobStatus
    attempts: int
    max_attempts: int
    run_at: datetime
    """Earliest start; in the future for delayed jobs and retries."""
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    schedule_name: str | None
    last_error: str | None
    payload: dict[str, Any]
    result: dict[str, Any] | None


def _job_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        kind=job.kind,
        status=job.status,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        run_at=job.run_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        created_at=job.created_at,
        schedule_name=job.schedule_name,
        last_error=job.last_error,
        payload=dict(job.payload or {}),
        result=dict(job.result) if job.result is not None else None,
    )


@router.get("/jobs")
async def list_jobs(
    jobs: JobsDep,
    status: Annotated[list[JobStatus] | None, Query()] = None,
    kind: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[JobOut]:
    """Background jobs, newest first. Finished jobs are purged after some days."""
    found = await jobs.list(status=status or None, kind=kind, limit=limit, offset=offset)
    return [_job_out(job) for job in found]


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: int, jobs: JobsDep) -> JobOut:
    """Queue a failed or cancelled job again, with all attempts. 409 for other states."""
    job = await jobs.retry(job_id)
    if job is None:
        if await jobs.get(job_id) is None:
            raise HTTPException(http_status.HTTP_404_NOT_FOUND, "Aufgabe nicht gefunden")
        raise HTTPException(
            http_status.HTTP_409_CONFLICT,
            "Nur fehlgeschlagene oder abgebrochene Aufgaben lassen sich wiederholen",
        )
    return _job_out(job)


@router.post("/jobs/{job_id}/cancel", status_code=http_status.HTTP_204_NO_CONTENT)
async def cancel_job(job_id: int, jobs: JobsDep) -> None:
    """Cancel a queued or running job. 409 if it has finished already."""
    if await jobs.cancel(job_id):
        return
    if await jobs.get(job_id) is None:
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, "Aufgabe nicht gefunden")
    raise HTTPException(http_status.HTTP_409_CONFLICT, "Die Aufgabe ist schon beendet")


# --- Schedules -----------------------------------------------------------------------------


class ScheduleOut(BaseModel):
    name: str
    kind: str
    interval_seconds: int
    enabled: bool
    next_run_at: datetime | None
    """``None`` until the job worker has seen the schedule once."""
    last_run_at: datetime | None
    active: bool
    """A run of this schedule is queued or running."""


class ScheduleChange(BaseModel):
    enabled: bool


async def _schedules(request: Request, session: AsyncSession) -> list[ScheduleOut]:
    registry: JobRegistry = request.app.state.job_registry
    rows = {row.name: row for row in (await session.scalars(select(JobSchedule))).all()}
    active = set(
        (
            await session.scalars(
                select(Job.schedule_name).where(
                    Job.schedule_name.is_not(None), Job.status.in_(ACTIVE_STATUSES)
                )
            )
        ).all()
    )
    result = []
    for recurring in sorted(registry.recurring, key=lambda item: item.name):
        row = rows.get(recurring.name)
        interval = (
            row.interval_override_seconds
            if row is not None and row.interval_override_seconds
            else int(recurring.interval.total_seconds())
        )
        result.append(
            ScheduleOut(
                name=recurring.name,
                kind=recurring.kind,
                interval_seconds=interval,
                enabled=row.enabled if row is not None else True,
                next_run_at=row.next_run_at if row is not None else None,
                last_run_at=row.last_run_at if row is not None else None,
                active=recurring.name in active,
            )
        )
    return result


def _recurring(request: Request, name: str) -> RecurringJob:
    registry: JobRegistry = request.app.state.job_registry
    for recurring in registry.recurring:
        if recurring.name == name:
            return recurring
    raise HTTPException(http_status.HTTP_404_NOT_FOUND, "Wiederkehrende Aufgabe nicht gefunden")


@router.get("/schedules")
async def list_schedules(request: Request, session: SessionDep) -> list[ScheduleOut]:
    """Recurring jobs with interval, last and next run."""
    return await _schedules(request, session)


@router.patch("/schedules/{name}")
async def change_schedule(
    name: str, change: ScheduleChange, request: Request, session: SessionDep
) -> ScheduleOut:
    """Switch a recurring job off or on. Switched off, it runs only on request."""
    recurring = _recurring(request, name)
    row = await session.get(JobSchedule, name)
    if row is None:
        row = JobSchedule(name=name, next_run_at=utcnow() + recurring.interval)
        session.add(row)
    row.enabled = change.enabled
    await session.commit()
    return next(item for item in await _schedules(request, session) if item.name == name)


@router.post("/schedules/{name}/run", status_code=http_status.HTTP_202_ACCEPTED)
async def run_schedule(name: str, request: Request, jobs: JobsDep) -> JobOut:
    """Run a recurring job now. If a run is queued or running, that one is returned."""
    recurring = _recurring(request, name)
    job = await jobs.enqueue(
        recurring.kind,
        recurring.payload,
        dedupe_key=f"schedule:{recurring.name}",
        schedule_name=recurring.name,
    )
    return _job_out(job)


# --- Logs ----------------------------------------------------------------------------------


def _logs(request: Request) -> LogBuffer:
    logs: LogBuffer = request.app.state.logs
    return logs


LogsDep = Annotated[LogBuffer, Depends(_logs)]


class LogLineOut(BaseModel):
    id: int
    time: datetime
    level: str
    logger: str
    message: str
    exception: str | None


@router.get("/logs")
async def recent_logs(
    logs: LogsDep,
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO",
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[LogLineOut]:
    """The newest log lines since the start, oldest first, secrets masked. ``after``: only
    lines with a higher ``id``. Requests themselves (uvicorn.access) are left out."""
    lines = logs.lines(min_level=logging.getLevelNamesMapping()[level], after=after, limit=limit)
    return [
        LogLineOut(
            id=line.id,
            time=line.time,
            level=line.level,
            logger=line.logger,
            message=line.message,
            exception=line.exception,
        )
        for line in lines
    ]
