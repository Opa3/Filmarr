"""Quality rules (FP-21.4, ``docs/qualitaet.md``): the rules themselves are the settings section
``quality``; here is what Filmarr does with them.

* ``GET /quality`` where things stand: the profile in each service, how many titles are on it,
  what Seerr gives a new title.
* ``POST /quality/sync`` writes the rules to the services now (what the job does every six hours).
* ``GET /quality/apply/plan`` how many titles are not on the profile, as the services say now.
* ``POST /quality/apply`` writes the rules and puts every title onto the profile. The page asks
  before it calls this.
"""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, CurrentUserDep
from filmarr.core.quality.service import (
    Counts,
    Outcome,
    QualityError,
    Report,
    SeerrCheck,
    ServiceCheck,
)
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.jobs.handlers.quality import get_quality
from filmarr.jobs.handlers.sync import get_syncer, sync_soon

router = APIRouter(prefix="/quality", tags=["quality"])


class OutcomeOut(BaseModel):
    service: str
    """``radarr``, ``sonarr`` or ``bazarr``."""
    state: str
    """``done`` (something was written), ``unchanged``, ``skipped`` or ``failed``."""
    profile_id: int | None
    changed: list[str]
    """``formats``, ``profile``, ``removed`` (Radarr, Sonarr), ``languages``, ``default``
    (Bazarr)."""
    reason: str | None
    """``skipped``: ``no_connection`` or ``no_languages``."""
    error: str | None
    """``failed``: English, without credentials."""


class ReportOut(BaseModel):
    at: datetime
    actor: str
    outcomes: list[OutcomeOut]


class CountsOut(BaseModel):
    on_profile: int
    total: int
    to_move: int
    by_profile: dict[str, int]
    """The titles that are not on it, by the profile they are on now (empty name: none)."""


class ServiceOut(BaseModel):
    service: str
    connected: bool
    profile_id: int | None
    """The profile "Filmarr" in the service; ``None``: not there yet."""
    counts: CountsOut | None
    """From Filmarr's copy (Radarr, Sonarr) or from Bazarr itself."""
    error: str | None


class SeerrOut(BaseModel):
    service: str
    server: str
    default_profile_id: int | None
    ok: bool
    """Seerr gives new titles the profile "Filmarr"."""


class StatusOut(BaseModel):
    enabled: bool
    services: list[ServiceOut]
    seerr: list[SeerrOut]
    seerr_error: str | None
    last: ReportOut | None
    """The last time the rules were written, since the start of Filmarr."""


class PlanOut(BaseModel):
    services: dict[str, CountsOut]


class AppliedOut(BaseModel):
    report: ReportOut
    moved: dict[str, int]
    """Per service how many titles were put on the profile."""
    failed: dict[str, str]
    """A service that could not move its titles, with the reason (English)."""


class Failure(BaseModel):
    code: str
    """``disabled`` (the rules are off), ``unreachable`` (a service cannot be asked now)."""
    message: str
    """English, for the logs."""


class _Error(BaseModel):
    detail: Failure


_ERRORS: dict[int | str, dict[str, Any]] = {
    409: {
        "model": _Error,
        "description": "The quality rules are switched off (`disabled`), or a sync or apply is "
        "running already (`busy`).",
    },
    502: {"model": _Error, "description": "Radarr, Sonarr or Bazarr cannot be asked."},
}


def _error(exc: QualityError) -> HTTPException:
    code = status.HTTP_502_BAD_GATEWAY if exc.code == "unreachable" else status.HTTP_409_CONFLICT
    return HTTPException(code, {"code": exc.code, "message": str(exc)})


def _outcome(outcome: Outcome) -> OutcomeOut:
    return OutcomeOut(
        service=outcome.service.value,
        state=outcome.state,
        profile_id=outcome.profile_id,
        changed=list(outcome.changed),
        reason=outcome.reason,
        error=outcome.error,
    )


def _report(report: Report) -> ReportOut:
    return ReportOut(
        at=report.at, actor=report.actor, outcomes=[_outcome(entry) for entry in report.outcomes]
    )


def _counts(counts: Counts) -> CountsOut:
    return CountsOut(
        on_profile=counts.on_profile,
        total=counts.total,
        to_move=counts.to_move,
        by_profile=counts.by_profile,
    )


def _service(check: ServiceCheck) -> ServiceOut:
    return ServiceOut(
        service=check.service.value,
        connected=check.connected,
        profile_id=check.profile_id,
        counts=_counts(check.counts) if check.counts is not None else None,
        error=check.error,
    )


def _seerr(check: SeerrCheck) -> SeerrOut:
    return SeerrOut(
        service=check.service.value,
        server=check.server,
        default_profile_id=check.default_profile_id,
        ok=check.ok,
    )


@router.get("")
async def get_status(context: ContextDep) -> StatusOut:
    """Where things stand now. Asks Radarr, Sonarr, Bazarr and Seerr, so it takes a moment."""
    settings = context.settings_store.get(QualitySettings)
    found = await get_quality(context).status(settings)
    return StatusOut(
        enabled=found.enabled,
        services=[_service(entry) for entry in found.services],
        seerr=[_seerr(entry) for entry in found.seerr],
        seerr_error=found.seerr_error,
        last=_report(found.last) if found.last is not None else None,
    )


@router.post("/sync", responses=_ERRORS)
async def sync(context: ContextDep, user: CurrentUserDep) -> ReportOut:
    """Write the rules to Radarr, Sonarr and Bazarr now. Moves no title."""
    settings = context.settings_store.get(QualitySettings)
    try:
        report = await get_quality(context).sync(settings, actor=user.actor)
    except QualityError as exc:
        raise _error(exc) from exc
    return _report(report)


@router.get("/apply/plan", responses=_ERRORS)
async def plan_apply(context: ContextDep) -> PlanOut:
    """How many titles are not on the profile yet, per service. Changes nothing."""
    settings = context.settings_store.get(QualitySettings)
    try:
        found = await get_quality(context).plan(settings)
    except QualityError as exc:
        raise _error(exc) from exc
    return PlanOut(services={kind.value: _counts(counts) for kind, counts in found.items()})


@router.post("/apply", responses=_ERRORS)
async def apply(context: ContextDep, user: CurrentUserDep) -> AppliedOut:
    """Write the rules and put every title that is not on the profile onto it. History:
    ``quality.applied`` with what each title was on before. Changes no file and no monitoring."""
    settings = context.settings_store.get(QualitySettings)
    try:
        applied = await get_quality(context).apply(settings, actor=user.actor)
    except QualityError as exc:
        raise _error(exc) from exc
    if applied.sources:
        get_syncer(context).nudge(applied.sources)
        await sync_soon(context)
    return AppliedOut(
        report=_report(applied.report),
        moved={kind.value: number for kind, number in applied.moved.items()},
        failed={kind.value: message for kind, message in applied.failed.items()},
    )
