"""Deciding a waiting request from Filmarr's pages (FP-12.4): approve it, or decline it with a
reason. The work is done in ``core/requests/decide.py`` (shared with the interventions and
Hermes); this module only turns its errors into answers. ``api/v1/requests.py`` (the list)
belongs to the sync (FP-11).
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.auth import Principal
from filmarr.core.requests.decide import REASON_LENGTH, DecisionError, decide_request
from filmarr.integrations.portal.base import RefusalReason
from filmarr.jobs.handlers.sync import get_syncer, sync_soon

router = APIRouter(prefix="/requests", tags=["requests"])


class DeclineIn(BaseModel):
    reason: Annotated[str | None, Field(max_length=REASON_LENGTH)] = None
    """Why, for Filmarr's history. Seerr itself keeps no reason."""


class DecisionOut(BaseModel):
    id: int
    """The request in Filmarr."""
    status: str
    """What Seerr says now: ``approved``, ``declined``, ``pending``, ..."""
    message: str
    """What happened, in English, for the logs; the page says it in its own words."""


class DecisionProblem(BaseModel):
    """Why a decision did not go through, as ``detail`` of the error."""

    code: Literal["unknown_request", "gone", "no_seerr", "refused", "csrf", "auth", "unreachable"]
    """For the page, which says it in its own words. ``csrf``: Seerr's CSRF protection lets no
    other program change anything; ``refused``: Seerr said no (``reason``), mostly because the
    request no longer waits."""
    message: str
    """What Seerr or Filmarr said, in English, for the logs."""
    reason: RefusalReason | None = None


class _Problem(BaseModel):
    detail: DecisionProblem


_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": _Problem, "description": "Filmarr or Seerr knows no such request."},
    409: {
        "model": _Problem,
        "description": "No Seerr connection, or Seerr refuses (the request no longer waits).",
    },
    502: {
        "model": _Problem,
        "description": "Seerr cannot be reached or does not let Filmarr in (CSRF protection).",
    },
}


def _problem(
    status_code: int, code: str, message: str, reason: RefusalReason | None = None
) -> HTTPException:
    problem = DecisionProblem.model_validate({"code": code, "message": message, "reason": reason})
    return HTTPException(status_code, problem.model_dump(mode="json"))


@router.post("/{request_id}/approve", responses=_ERRORS)
async def approve(
    request_id: int, session: SessionDep, context: ContextDep, user: CurrentUserDep
) -> DecisionOut:
    """Approve a waiting request: Radarr or Sonarr get it from Seerr."""
    return await _decide(session, context, user, request_id, "approve", None)


@router.post("/{request_id}/decline", responses=_ERRORS)
async def decline(
    request_id: int,
    session: SessionDep,
    context: ContextDep,
    user: CurrentUserDep,
    body: DeclineIn | None = None,
) -> DecisionOut:
    """Decline a waiting request, with a reason for Filmarr's history."""
    reason = (body.reason or "").strip() if body else ""
    return await _decide(session, context, user, request_id, "decline", reason or None)


async def _decide(
    session: AsyncSession,
    context: AppContext,
    user: Principal,
    request_id: int,
    decision: Literal["approve", "decline"],
    reason: str | None,
) -> DecisionOut:
    try:
        decided = await decide_request(
            session,
            get_connections(context),
            request_id,
            decision,
            actor=user.actor,
            who=user.name,
            reason=reason,
        )
    except DecisionError as exc:
        raise _problem(_STATUS[exc.code], exc.code, str(exc), exc.reason) from exc
    # Anything else Seerr changed (the title handed to Radarr or Sonarr) comes with the sync.
    get_syncer(context).nudge(("seerr.requests",))
    await sync_soon(context)
    return DecisionOut(
        id=request_id,
        status=decided.status,
        message=f"request {decided.service_id} {decision}d",
    )


_STATUS = {
    "unknown_request": status.HTTP_404_NOT_FOUND,
    "gone": status.HTTP_404_NOT_FOUND,
    "no_seerr": status.HTTP_409_CONFLICT,
    "refused": status.HTTP_409_CONFLICT,
    "csrf": status.HTTP_502_BAD_GATEWAY,
    "auth": status.HTTP_502_BAD_GATEWAY,
    "unreachable": status.HTTP_502_BAD_GATEWAY,
}
