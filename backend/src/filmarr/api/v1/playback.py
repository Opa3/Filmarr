"""Who watches what, and when (FP-25): the history of playbacks, what runs now, the accounts
of Jellyfin and who watched a title. Admins only, like every route under ``/api``."""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from filmarr.api.deps import SessionDep
from filmarr.core.playback import queries
from filmarr.core.playback.queries import PlaybackQuery
from filmarr.db.base import utcnow
from filmarr.db.models.playback import Playback, PlaybackEnd

from ._titles import TitleOut, titles_out_by_id

router = APIRouter(prefix="/playback", tags=["playback"])

RECENT = timedelta(days=30)
"""What "lately" means for the accounts."""


class PlaybackOut(BaseModel):
    id: int
    user_id: str
    """The account in Jellyfin."""
    user_name: str
    """Its name now, or the name it had then if Jellyfin no longer lists it."""
    item_kind: Literal["movie", "episode"]
    name: str
    """The film, or the name of the episode."""
    year: int | None
    series_name: str | None
    season_number: int | None
    episode_number: int | None
    episode_number_end: int | None
    """For a double episode: the last one."""
    device: str | None
    client: str | None
    """The app."""
    method: str | None
    """``DirectPlay``, ``Remux``, ``DirectStream`` or ``Transcode`` (from the sessions)."""
    started_at: datetime
    start_known: bool
    """``False``: Filmarr saw it first while it ran, or knows it only from the last state."""
    ended_at: datetime | None
    """``None``: it runs now."""
    end: PlaybackEnd | None
    last_seen_at: datetime
    paused: bool
    position_seconds: int | None
    runtime_seconds: int | None
    progress: float | None
    """0 to 1."""
    completed: bool | None
    """Watched to the end. ``None``: not known (yet)."""
    sources: list[str]
    title: TitleOut | None
    """The film or the series in Filmarr; ``None`` while the sync does not know it."""


class PlaybackPage(BaseModel):
    items: list[PlaybackOut]
    total: int
    limit: int
    offset: int


class PersonOut(BaseModel):
    user_id: str
    name: str
    is_admin: bool
    is_disabled: bool
    gone: bool
    """Jellyfin no longer lists the account."""
    plays: int
    recent_plays: int
    """Playbacks since ``since`` (30 days by default)."""
    last_played_at: datetime | None
    watching: int
    """Playbacks that run now."""


class WatcherOut(BaseModel):
    user_id: str
    name: str
    plays: int
    last_at: datetime | None
    completed: bool
    """A film: watched to the end at least once."""
    episodes_played: int
    """A series: episodes watched to the end."""
    last_season: int | None
    last_episode: int | None
    progress: float | None
    watching: bool


async def _many(session: SessionDep, rows: list[Playback]) -> list[PlaybackOut]:
    titles = await titles_out_by_id(session, {row.title_id for row in rows if row.title_id})
    names = await queries.account_names(session)
    return [
        PlaybackOut(
            id=row.id,
            user_id=row.user_id,
            user_name=names.get(row.user_id) or row.user_name or row.user_id,
            item_kind="episode" if row.item_kind == "episode" else "movie",
            name=row.name,
            year=row.year,
            series_name=row.series_name,
            season_number=row.season_number,
            episode_number=row.episode_number,
            episode_number_end=row.episode_number_end,
            device=row.device,
            client=row.client,
            method=row.method,
            started_at=row.started_at,
            start_known=row.start_known,
            ended_at=row.ended_at,
            end=row.end,
            last_seen_at=row.last_seen_at,
            paused=row.paused,
            position_seconds=row.position_seconds,
            runtime_seconds=row.runtime_seconds,
            progress=row.progress,
            completed=row.completed,
            sources=list(row.sources),
            title=titles.get(row.title_id) if row.title_id else None,
        )
        for row in rows
    ]


@router.get("")
async def list_playbacks(
    session: SessionDep,
    user: Annotated[
        list[str] | None, Query(description="Accounts of Jellyfin (their ids); left out: all.")
    ] = None,
    kind: Literal["movie", "episode"] | None = None,
    title_id: int | None = None,
    since: Annotated[datetime | None, Query(description="Started at or after.")] = None,
    until: Annotated[datetime | None, Query(description="Started before.")] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    running: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlaybackPage:
    """The playbacks, the latest start first. ``q`` looks in the names of the film, the
    episode, the series and the account."""
    rows, total = await queries.find_playbacks(
        session,
        PlaybackQuery(
            user_ids=tuple(user or ()),
            item_kind=kind,
            title_id=title_id,
            since=since,
            until=until,
            search=q,
            running=running,
            limit=limit,
            offset=offset,
        ),
    )
    return PlaybackPage(items=await _many(session, rows), total=total, limit=limit, offset=offset)


@router.get("/now")
async def now_playing(session: SessionDep) -> list[PlaybackOut]:
    """What runs now, the latest start first. As fresh as the last look at the sessions (every
    30 seconds) or the last message of the webhook plugin."""
    return await _many(session, await queries.running_now(session))


@router.get("/people")
async def list_people(
    session: SessionDep,
    since: Annotated[
        datetime | None,
        Query(description="Where ``recent_plays`` starts counting; left out: 30 days ago."),
    ] = None,
) -> list[PersonOut]:
    """The accounts of Jellyfin, the one that watched last first; accounts that never watched
    come last."""
    found = await queries.people(session, since=since or utcnow() - RECENT)
    return [
        PersonOut(
            user_id=person.user_id,
            name=person.name,
            is_admin=person.is_admin,
            is_disabled=person.is_disabled,
            gone=person.gone,
            plays=person.plays,
            recent_plays=person.recent_plays,
            last_played_at=person.last_played_at,
            watching=person.watching,
        )
        for person in found
    ]


@router.get("/titles/{title_id}")
async def title_watchers(title_id: int, session: SessionDep) -> list[WatcherOut]:
    """Who watched a film or a series ("Gesehen von"), the latest first. Empty for a title
    nobody watched, and for one Filmarr does not know."""
    return [
        WatcherOut(
            user_id=watcher.user_id,
            name=watcher.name,
            plays=watcher.plays,
            last_at=watcher.last_at,
            completed=watcher.completed,
            episodes_played=watcher.episodes_played,
            last_season=watcher.last_season,
            last_episode=watcher.last_episode,
            progress=watcher.progress,
            watching=watcher.watching,
        )
        for watcher in await queries.title_watchers(session, title_id)
    ]
