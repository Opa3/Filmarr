""" "Nicht mehr angeschaut" (FP-25): films, series and seasons nobody has watched for a while,
with the room they take. Nothing here deletes anything; the cleanup (FP-21) builds on it."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from filmarr.api.deps import SessionDep, SettingsStoreDep
from filmarr.core.playback.unwatched import (
    UnwatchedQuery,
    UnwatchedSort,
    find_unwatched,
    requesters,
)
from filmarr.core.playback.watcher import watched_outdated
from filmarr.core.settings.sections.playback import PlaybackSettings
from filmarr.db.base import utcnow
from filmarr.db.models.titles import TitleKind

from ._titles import TitleOut, titles_out_by_id

router = APIRouter(prefix="/playback/unwatched", tags=["playback"])


class UnwatchedOut(BaseModel):
    title: TitleOut
    season_number: int | None
    """Only per season; ``None``: the whole film or series."""
    size_bytes: int | None
    """``None``: not known yet (before the next sync)."""
    episodes: int | None
    """Episodes with a file, of the series or the season."""
    added_at: datetime | None
    watched: bool
    """Anybody (or the account asked for) ever started it."""
    last_watched_at: datetime | None
    """``None`` with ``watched``: Jellyfin did not say when."""
    last_watched_by: str | None
    requested_by: list[str]
    """Who asked for it in Seerr."""
    only_in_jellyfin: bool
    """Neither Radarr nor Sonarr have a file of it."""
    in_jellyfin: bool
    """``False`` with ``watched`` ``False``: Filmarr does not find it in Jellyfin, so whether
    it was watched is unknown."""


class UnwatchedPageOut(BaseModel):
    items: list[UnwatchedOut]
    total: int
    total_size_bytes: int
    """The room all matches take, not only this page."""
    outdated: Literal["off", "stale"] | None
    """Why what was watched may be missing: the playbacks are not written down (``off``), or
    what the accounts have watched was not read for two days (``stale``)."""
    watched_read_at: datetime | None
    """When Jellyfin's watched states were read last."""
    limit: int
    offset: int


@router.get("")
async def list_unwatched(
    session: SessionDep,
    store: SettingsStoreDep,
    not_since: Annotated[
        datetime | None, Query(description="Not watched at or after this moment, or never.")
    ] = None,
    never: Annotated[bool, Query(description="Only what was never watched.")] = False,
    by: Annotated[
        str | None,
        Query(description="Only the watching of this account of Jellyfin counts (its id)."),
    ] = None,
    kind: TitleKind | None = None,
    added_before: datetime | None = None,
    min_size: Annotated[int | None, Query(ge=0, description="Bytes.")] = None,
    requested_by: Annotated[
        str | None, Query(max_length=255, description="Name of the requester in Seerr.")
    ] = None,
    per_season: Annotated[bool, Query(description="Series as one row per season.")] = False,
    sort: UnwatchedSort = UnwatchedSort.SIZE,
    descending: bool = True,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UnwatchedPageOut:
    """Films and series with files that nobody (or the account in ``by``) has watched since
    ``not_since``, all filters combined. Watched means started; what Jellyfin knows from
    before Filmarr counts too. ``never`` leaves out what Filmarr does not find in Jellyfin:
    whether that was watched is unknown."""
    page = await find_unwatched(
        session,
        UnwatchedQuery(
            not_since=not_since,
            never=never,
            by=by or None,
            kind=kind,
            added_before=added_before,
            min_size=min_size,
            requested_by=requested_by or None,
            per_season=per_season,
            sort=sort,
            descending=descending,
            limit=limit,
            offset=offset,
        ),
    )
    titles = await titles_out_by_id(session, {row.title.id for row in page.items})
    outdated, read_at = await watched_outdated(
        session, enabled=store.get(PlaybackSettings).enabled, now=utcnow()
    )
    return UnwatchedPageOut(
        items=[
            UnwatchedOut(
                title=titles[row.title.id],
                season_number=row.season_number,
                size_bytes=row.size_bytes,
                episodes=row.episodes,
                added_at=row.added_at,
                watched=row.watched,
                last_watched_at=row.last_watched_at,
                last_watched_by=row.last_watched_by,
                requested_by=list(row.requested_by),
                only_in_jellyfin=row.only_in_jellyfin,
                in_jellyfin=row.in_jellyfin,
            )
            for row in page.items
        ],
        total=page.total,
        total_size_bytes=page.total_size_bytes,
        outdated=outdated,
        watched_read_at=read_at,
        limit=limit,
        offset=offset,
    )


@router.get("/requesters")
async def list_requesters(session: SessionDep) -> list[str]:
    """Everyone who asked for something in Seerr, for the filter "angefragt von"."""
    return await requesters(session)
