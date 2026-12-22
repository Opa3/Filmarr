"""Requests from Seerr with the titles they are for (FP-11.9). Seerr stays the place to ask
and to decide; Filmarr shows where each request stands."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from filmarr.api.deps import SessionDep
from filmarr.core.people.names import people_names
from filmarr.core.titles.queries import RequestFilter, find_requests
from filmarr.db.models.titles import TitleKind

from ._titles import RequestOut, TitleOut, request_out, titles_out

router = APIRouter(prefix="/requests", tags=["requests"])


class RequestEntry(RequestOut):
    title: TitleOut
    """The title with its status, progress, problem and Jellyfin link."""


class RequestPage(BaseModel):
    items: list[RequestEntry]
    total: int
    limit: int
    offset: int


@router.get("")
async def list_requests(
    session: SessionDep,
    only: Annotated[
        RequestFilter,
        Query(
            description=(
                "``open``: waiting for approval, or approved and not in Jellyfin yet. "
                "``waiting``: waiting for approval. ``working``: approved, on its way, nothing "
                "stuck. ``there``: in Jellyfin. ``problem``: failed, or its title is stuck. "
                "``all``: every request."
            )
        ),
    ] = RequestFilter.ALL,
    kind: TitleKind | None = None,
    requested_by: Annotated[str | None, Query(max_length=255)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RequestPage:
    """Requests, newest first."""
    rows, total = await find_requests(
        session, only=only, kind=kind, requested_by=requested_by, limit=limit, offset=offset
    )
    titles = {
        title.id: title
        for title in await titles_out(
            session, list({title.id: title for _, title in rows}.values())
        )
    }
    names = await people_names(session)
    return RequestPage(
        items=[
            RequestEntry(**request_out(request, names).model_dump(), title=titles[title.id])
            for request, title in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
