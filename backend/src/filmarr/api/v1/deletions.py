"""Deleting a film or a series, only after a confirmation that says what goes (FP-14.8, see
``docs/eingriffe.md``).

Two calls: ``POST /deletions/plan`` asks Radarr or Sonarr what the title holds now and answers
with that and a code; ``POST /deletions`` with the same title, the same choice about the files
and that code deletes. The page shows the plan between the two (the second click).

With ``seasons`` only these seasons of a series go, always with their files: Sonarr stops
monitoring them and deletes their episode files (the cleanup page, ``docs/aufraeumen.md``).
"""

from datetime import datetime
from typing import Any, Self

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from filmarr.api.deps import ContextDep, CurrentUserDep
from filmarr.core.problems.deletion import DeletionError, Plan
from filmarr.db.models.titles import TitleKind
from filmarr.jobs.handlers.problems import follow_up, get_deletions

router = APIRouter(prefix="/deletions", tags=["deletions"])


class PlanIn(BaseModel):
    title_id: int = Field(ge=1)
    files: bool
    """Delete the folder of the title from disk as well. Without it Radarr or Sonarr only forget
    the title and the files stay."""
    seasons: list[int] = Field(default=[], max_length=200)
    """Series only: just these seasons go, with their files (``files`` has to be true). The
    series stays in Sonarr."""

    @model_validator(mode="after")
    def _seasons_with_files(self) -> Self:
        if self.seasons and not self.files:
            raise ValueError("seasons go only with their files")
        if any(number < 0 for number in self.seasons):
            raise ValueError("season numbers are 0 or more")
        return self


class DeleteIn(PlanIn):
    confirm: str = Field(min_length=1, max_length=64)
    """The code of the plan."""


class PlanOut(BaseModel):
    title_id: int
    name: str
    kind: TitleKind
    year: int | None
    service: str
    """``radarr`` or ``sonarr``."""
    files: bool
    path: str | None
    """The folder of the title."""
    size_bytes: int
    """On disk now."""
    file_count: int
    """Film: 1 with a file. Series: episodes with a file (of ``seasons``, if given)."""
    seasons: list[int]
    """Only these seasons go (sorted); empty: the whole title. ``size_bytes`` and
    ``file_count`` are theirs then."""
    confirm: str
    """For ``POST /deletions``, valid until ``expires_at``."""
    expires_at: datetime


class DeletedOut(BaseModel):
    title_id: int
    service: str
    files: bool
    seasons: list[int]


class DeletionFailure(BaseModel):
    code: str
    """``unknown_title``, ``not_managed``, ``unknown_season`` (Sonarr does not have the season,
    or the title is a film), ``no_connection``, ``confirm`` (no valid code: look
    again), ``changed`` (the title changed since the plan: look again), ``gone``, ``refused``,
    ``auth``, ``unreachable``."""
    message: str
    """English, for the logs."""


class _Error(BaseModel):
    detail: DeletionFailure


_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {
        "model": _Error,
        "description": "No such title or season, or Radarr or Sonarr do not have it.",
    },
    409: {"model": _Error, "description": "No valid confirmation, or the title changed."},
    502: {"model": _Error, "description": "Radarr or Sonarr cannot be reached or say no."},
}

_STATUS = {
    "unknown_title": status.HTTP_404_NOT_FOUND,
    "not_managed": status.HTTP_404_NOT_FOUND,
    "unknown_season": status.HTTP_404_NOT_FOUND,
    "confirm": status.HTTP_409_CONFLICT,
    "changed": status.HTTP_409_CONFLICT,
    "gone": status.HTTP_409_CONFLICT,
}
"""Everything else is 502."""


def _error(exc: DeletionError) -> HTTPException:
    body = DeletionFailure(code=exc.code, message=str(exc))
    return HTTPException(_STATUS.get(exc.code, status.HTTP_502_BAD_GATEWAY), body.model_dump())


def _plan_out(plan: Plan) -> PlanOut:
    return PlanOut(
        title_id=plan.title_id,
        name=plan.name,
        kind=plan.kind,
        year=plan.year,
        service=plan.service.value,
        files=plan.files,
        path=plan.path,
        size_bytes=plan.size_bytes,
        file_count=plan.file_count,
        seasons=list(plan.seasons),
        confirm=plan.confirm,
        expires_at=plan.expires_at,
    )


@router.post("/plan", responses=_ERRORS)
async def plan_deletion(body: PlanIn, context: ContextDep) -> PlanOut:
    """What deleting the title takes away now, as Radarr or Sonarr show it, with the code to
    confirm it. Deletes nothing."""
    try:
        plan = await get_deletions(context).plan(
            body.title_id, files=body.files, seasons=body.seasons
        )
    except DeletionError as exc:
        raise _error(exc) from exc
    return _plan_out(plan)


@router.post("", responses=_ERRORS)
async def delete_title(body: DeleteIn, context: ContextDep, user: CurrentUserDep) -> DeletedOut:
    """Delete what the plan with the code ``confirm`` said. It stands in the history as
    ``action.title_deleted`` (seasons: ``action.seasons_deleted``) with the login as actor."""
    try:
        deleted = await get_deletions(context).delete(
            body.title_id,
            files=body.files,
            confirm=body.confirm,
            actor=user.actor,
            who=user.name,
            seasons=body.seasons,
        )
    except DeletionError as exc:
        raise _error(exc) from exc
    await follow_up(context, deleted)
    return DeletedOut(
        title_id=deleted.plan.title_id,
        service=deleted.plan.service.value,
        files=body.files,
        seasons=list(deleted.plan.seasons),
    )
