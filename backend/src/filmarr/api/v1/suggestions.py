"""Suggestions of films and series (FP-23.1, ``docs/ki.md``): ask for them, and ask Seerr for
one with a click.

Asking queues the job ``ai.suggest``; the answer comes from ``GET /api/v1/ai/tasks/{id}``. The
history behind it is the viewing of the household, so this is for admins only, like the
playbacks.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.api.v1.ai import AiTaskOut, task_out
from filmarr.connections import get_connections
from filmarr.core.ai.suggestions import MAX_WISH, Scope
from filmarr.core.requests.create import RequestError, Result, request_title
from filmarr.core.settings.sections.suggestions import SuggestionsSettings
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.portal.base import TitleKind as PortalKind
from filmarr.jobs.handlers.suggestions import SUGGEST
from filmarr.jobs.handlers.sync import get_syncer

router = APIRouter(prefix="/suggestions", tags=["suggestions"])


class SuggestionsIn(BaseModel):
    scope: Scope = Scope.NEW
    """``new``: something to ask for. ``library``: something that is in Jellyfin already."""
    person_id: int | None = None
    """Whose taste (a person of ``/api/v1/people``). ``None``: everyone's."""
    user_id: Annotated[str | None, Field(max_length=64)] = None
    """Or whose taste as an account of Jellyfin (``user_id`` of ``/api/v1/playback/people``),
    which needs no person to be set up. Not together with ``person_id``."""
    kind: TitleKind | None = None
    """Only films or only series. ``None``: both."""
    wish: Annotated[str, Field(max_length=MAX_WISH)] = ""
    """A sentence about what they would like, in their own words."""

    @model_validator(mode="after")
    def _one_whose(self) -> "SuggestionsIn":
        if self.person_id is not None and self.user_id:
            raise ValueError("person_id and user_id cannot be used together")
        return self


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def ask(body: SuggestionsIn, context: ContextDep, user: CurrentUserDep) -> AiTaskOut:
    """Ask the model for suggestions. A second ask while one is running gives the running one."""
    if not context.settings_store.get(SuggestionsSettings).enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Die Vorschläge sind ausgeschaltet")
    job = await context.jobs.enqueue(
        SUGGEST,
        {**body.model_dump(mode="json"), "actor": user.actor},
        dedupe_key=f"{SUGGEST}:{user.name}",
    )
    return task_out(job)


class RequestIn(BaseModel):
    kind: TitleKind
    tmdb_id: Annotated[int, Field(ge=1)]
    person_id: int | None = None
    """On whose behalf: their account in Seerr counts, if they have one."""


class RequestOut(BaseModel):
    result: Result
    """``requested``, ``available`` (it is in Jellyfin), ``already_requested`` or
    ``nothing_to_request``."""
    title: str
    year: int | None
    request_id: int | None
    waiting: str | None
    """Why the request still waits for approval in Seerr, if the approval failed."""


_STATUS = {
    "no_seerr": status.HTTP_409_CONFLICT,
    "blocklisted": status.HTTP_409_CONFLICT,
    "refused": status.HTTP_409_CONFLICT,
    "unreachable": status.HTTP_502_BAD_GATEWAY,
}


@router.post("/request")
async def request(
    body: RequestIn, context: ContextDep, session: SessionDep, user: CurrentUserDep
) -> RequestOut:
    """Ask Seerr for a suggested title, in the name of the person if they have an account in
    Seerr. An admin asks, so it is approved at once."""
    try:
        created = await request_title(
            session,
            get_connections(context),
            kind=PortalKind(body.kind.value),
            tmdb_id=body.tmdb_id,
            person_id=body.person_id,
            actor=user.actor,
            who=user.name,
        )
    except RequestError as exc:
        raise HTTPException(_STATUS[exc.code], str(exc)) from exc
    if created.result == "requested":
        get_syncer(context).nudge(("seerr.requests",))
    return RequestOut(
        result=created.result,
        title=created.title,
        year=created.year,
        request_id=created.request_id,
        waiting=created.waiting,
    )
