"""What is loading right now and what happened (FP-11.9): the queues of Radarr and Sonarr
with the downloads in SABnzbd and qBittorrent, and the history of the titles."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from filmarr.api.deps import SessionDep
from filmarr.core.titles.events import EVENT_TYPES
from filmarr.core.titles.queries import queue_groups, title_events

from ._titles import HistoryOut, QueueOut, TitleOut, histories_out, queue_out, titles_out

router = APIRouter(prefix="/activity", tags=["activity"])


class QueueEntry(QueueOut):
    title: TitleOut | None
    """``None``: Radarr or Sonarr load something for no title they know."""


@router.get("/queue")
async def list_queue(session: SessionDep) -> list[QueueEntry]:
    """Everything in the queues, one entry per download (a season pack is one), oldest
    first. As fresh as the last fast beat of the sync (every 20 seconds while something
    loads)."""
    groups = await queue_groups(session)
    titles = {
        title.id: title
        for title in await titles_out(
            session, list({group.title.id: group.title for group in groups if group.title}.values())
        )
    }
    return [
        QueueEntry(
            **queue_out(group).model_dump(),
            title=titles.get(group.title.id) if group.title is not None else None,
        )
        for group in groups
    ]


@router.get("/history")
async def list_history(
    session: SessionDep,
    event_type: Annotated[
        list[str] | None,
        Query(alias="type", description="One or more of the events of titles; left out: all."),
    ] = None,
    title_id: int | None = None,
    since: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[HistoryOut]:
    """What happened to films and series, newest first: added, requested, found, loaded,
    failed, arrived in Jellyfin, subtitles complete, removed."""
    unknown = set(event_type or ()) - set(EVENT_TYPES)
    if unknown:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"not an event of titles: {', '.join(sorted(unknown))}",
        )
    events = await title_events(
        session,
        event_types=tuple(event_type or EVENT_TYPES),
        title_id=title_id,
        since=since,
        limit=limit,
        offset=offset,
    )
    return await histories_out(session, events)
