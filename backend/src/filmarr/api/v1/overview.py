"""The numbers of the start page (FP-11.9): titles by status, what is stuck, what waits,
what loads, how the sync with each service goes, and what arrived last."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from filmarr.api.deps import SessionDep
from filmarr.core.titles.queries import overview, queue_groups
from filmarr.db.models.titles import TitleKind, TitleStatus

from ._titles import HistoryOut, histories_out

router = APIRouter(prefix="/overview", tags=["overview"])


class SourceOut(BaseModel):
    """One source of the sync, such as ``radarr.queue`` or ``jellyfin.library``."""

    source: str
    connection_id: int | None
    last_run_at: datetime | None
    last_ok_at: datetime | None
    next_run_at: datetime | None
    failures: int
    """Failures in a row; the pause before the next try grows with them."""
    last_error: str | None


class OverviewOut(BaseModel):
    titles: dict[TitleKind, dict[TitleStatus, int]]
    """Films and series by status, without removed ones."""
    problems: dict[str, int]
    """Stuck titles by problem: ``request_failed``, ``import_blocked``, ``queue_warning``,
    ``download_failed``, ``stalled``."""
    requests_pending: int
    """Requests waiting for a decision in Seerr."""
    downloads: int
    """Downloads in the queues of Radarr and Sonarr (a season pack counts once)."""
    unmatched: dict[str, int]
    """Rows Filmarr could not match to a title, by ``queue``, ``downloads``, ``library``,
    ``subtitles``."""
    sources: list[SourceOut]
    recent: list[HistoryOut]
    """What arrived in Jellyfin last, newest first."""


@router.get("")
async def get_overview(session: SessionDep) -> OverviewOut:
    found = await overview(session)
    return OverviewOut(
        titles=found.statuses,
        problems=found.problems,
        requests_pending=found.requests_pending,
        downloads=len(await queue_groups(session)),
        unmatched=found.unmatched,
        sources=[
            SourceOut(
                source=state.source,
                connection_id=state.connection_id,
                last_run_at=state.last_run_at,
                last_ok_at=state.last_ok_at,
                next_run_at=state.next_run_at,
                failures=state.failures,
                last_error=state.last_error,
            )
            for state in found.sources
        ],
        recent=await histories_out(session, found.recent),
    )
