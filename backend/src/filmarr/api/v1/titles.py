"""Films and series: the list, one title with its track and history, its poster, its
episodes, and "sync now" (FP-11.9, FP-11.10). See ``docs/abgleich.md``."""

import logging
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select

from filmarr.api.deps import ContextDep, SessionDep
from filmarr.connections import NoConnectionError, get_connections
from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.people.names import people_names
from filmarr.core.sync import SOURCES
from filmarr.core.titles.posters import PosterCache, PosterSize, placeholder
from filmarr.core.titles.queries import (
    TitleQuery,
    TitleSort,
    episode_counts,
    find_titles,
    group_queue,
    title_view,
    unmatched,
)
from filmarr.db.base import utcnow
from filmarr.db.models.titles import QueueItem, Title, TitleInstance, TitleKind, TitleStatus
from filmarr.integrations.base import IntegrationError, IntegrationResponseError, ServiceKind
from filmarr.integrations.images.base import IMAGE_TYPES
from filmarr.jobs.handlers.sync import get_syncer, sync_soon

from ._titles import (
    HistoryOut,
    InstanceOut,
    QueueOut,
    RequestOut,
    SeasonOut,
    StepOut,
    SubtitlesOut,
    TitleOut,
    history_out,
    instance_out,
    queue_out,
    request_out,
    season_out,
    step_out,
    subtitles_out,
    title_out,
    titles_out,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/titles", tags=["titles"])

POSTER_MAX_AGE = 86_400
"""Seconds the browser keeps a poster."""
PLACEHOLDER_MAX_AGE = 300
"""Seconds the browser keeps a placeholder: the poster may come with the next sync."""
_MEDIA_TYPES = {extension: content_type for content_type, extension in IMAGE_TYPES.items()}


class TitlePage(BaseModel):
    items: list[TitleOut]
    total: int
    """Titles that match, on all pages."""
    limit: int
    offset: int


@router.get("")
async def list_titles(
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=200, description="Part of the name.")] = None,
    kind: TitleKind | None = None,
    title_status: Annotated[
        list[TitleStatus] | None,
        Query(alias="status", description="One or more; left out: all but ``removed``."),
    ] = None,
    problem: Annotated[
        bool | None, Query(description="``true``: only stuck titles, ``false``: none of them.")
    ] = None,
    tmdb_id: int | None = None,
    tvdb_id: int | None = None,
    imdb_id: Annotated[str | None, Query(max_length=20)] = None,
    include_removed: bool = False,
    sort: TitleSort = TitleSort.NAME,
    descending: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TitlePage:
    """One page of the films and series Filmarr knows from Radarr, Sonarr, Seerr and
    Jellyfin."""
    titles, total = await find_titles(
        session,
        TitleQuery(
            text=q,
            kind=kind,
            statuses=tuple(title_status or ()),
            problem=problem,
            tmdb_id=tmdb_id,
            tvdb_id=tvdb_id,
            imdb_id=imdb_id,
            include_removed=include_removed,
            sort=sort,
            descending=descending,
            limit=limit,
            offset=offset,
        ),
    )
    return TitlePage(
        items=await titles_out(session, titles), total=total, limit=limit, offset=offset
    )


# --------------------------------------------------------------------------- unmatched


class UnmatchedQueueOut(BaseModel):
    connection_id: int
    release: str
    status: str
    tracked_state: str | None
    messages: list[str]


class UnmatchedDownloadOut(BaseModel):
    connection_id: int
    name: str
    category: str
    state: str
    progress: float


class UnmatchedLibraryOut(BaseModel):
    connection_id: int
    kind: TitleKind
    name: str
    year: int | None
    tmdb_id: int | None
    tvdb_id: int | None
    imdb_id: str | None
    url: str | None


class UnmatchedSubtitlesOut(BaseModel):
    connection_id: int
    kind: TitleKind
    name: str
    missing: list[str]


class UnmatchedOut(BaseModel):
    """What Filmarr could not match to a film or series, so that it does not vanish."""

    queue: list[UnmatchedQueueOut]
    """In the queue of Radarr or Sonarr, but for no title they know (an unknown download)."""
    downloads: list[UnmatchedDownloadOut]
    """In SABnzbd or qBittorrent in a category of Radarr or Sonarr, not in their queue."""
    library: list[UnmatchedLibraryOut]
    """In Jellyfin, but neither Radarr nor Sonarr nor Seerr know it by its IDs."""
    subtitles: list[UnmatchedSubtitlesOut]


@router.get("/unmatched")
async def list_unmatched(session: SessionDep) -> UnmatchedOut:
    found = await unmatched(session)
    return UnmatchedOut(
        queue=[
            UnmatchedQueueOut(
                connection_id=row.connection_id,
                release=row.release,
                status=row.status,
                tracked_state=row.tracked_state,
                messages=list(row.messages or []),
            )
            for row in found.queue
        ],
        downloads=[
            UnmatchedDownloadOut(
                connection_id=row.connection_id,
                name=row.name,
                category=row.category,
                state=row.state,
                progress=row.progress,
            )
            for row in found.downloads
        ],
        library=[
            UnmatchedLibraryOut(
                connection_id=row.connection_id,
                kind=row.kind,
                name=row.name,
                year=row.year,
                tmdb_id=row.tmdb_id,
                tvdb_id=row.tvdb_id,
                imdb_id=row.imdb_id,
                url=row.url,
            )
            for row in found.library
        ],
        subtitles=[
            UnmatchedSubtitlesOut(
                connection_id=row.connection_id,
                kind=row.kind,
                name=row.name,
                missing=list(row.missing or []),
            )
            for row in found.subtitles
        ],
    )


# ------------------------------------------------------------------------ sync now


class SyncStarted(BaseModel):
    job_id: int
    """The job ``sync.now``; it runs a few seconds later."""


@router.post("/sync", status_code=status.HTTP_202_ACCEPTED)
async def sync_everything(context: ContextDep) -> SyncStarted:
    """Ask every service now, whether its turn has come or not."""
    get_syncer(context).nudge(SOURCES)
    return SyncStarted(job_id=await sync_soon(context))


# ----------------------------------------------------------------------- one title


class TitleDetail(TitleOut):
    """A title with everything Filmarr holds about it. Status, step, progress and problem
    are worked out afresh, not read from the list."""

    steps: list[StepOut]
    """The track: requested, approved, found, downloading, imported, available, subtitles."""
    seasons: list[SeasonOut]
    """Series: the counts of each season."""
    instances: list[InstanceOut]
    requests: list[RequestOut]
    """Newest first."""
    queue: list[QueueOut]
    subtitles: SubtitlesOut | None
    """``None``: no Bazarr connected, or it misses nothing."""
    timeline: list[HistoryOut]
    """What happened to it, newest first."""


async def _title(session: SessionDep, title_id: int) -> Title:
    title = await session.get(Title, title_id)
    if title is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no title {title_id}")
    return title


@router.get("/{title_id}")
async def get_title(
    title_id: int,
    session: SessionDep,
    context: ContextDep,
    timeline: Annotated[int, Query(ge=0, le=500, description="Entries of the history.")] = 50,
) -> TitleDetail:
    view = await title_view(
        session,
        title_id,
        now=utcnow(),
        subtitles_known=await _bazarr_connected(context),
        timeline_limit=timeline,
    )
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no title {title_id}")
    title, rows, track = view.title, view.rows, view.track
    counts = await episode_counts(session, [title.id])
    names = await people_names(session)
    summary = title_out(title, jellyfin_url=view.jellyfin_url, episodes=counts.get(title.id))
    summary = summary.model_copy(
        update={
            "status": track.status,
            "stage": track.stage,
            "progress": track.progress,
            "problem": track.problem,
            "problem_detail": track.problem_detail,
        }
    )
    groups = group_queue(
        sorted(rows.queue, key=lambda entry: (entry.added_at is None, entry.added_at, entry.id)),
        rows.downloads,
        {title.id: title},
    )
    return TitleDetail(
        **summary.model_dump(),
        steps=[step_out(step) for step in track.steps],
        seasons=[season_out(season) for season in track.seasons],
        instances=[instance_out(instance) for instance in rows.instances],
        requests=[
            request_out(request, names)
            for request in sorted(rows.requests, key=lambda row: row.requested_at, reverse=True)
        ],
        queue=[queue_out(group) for group in groups],
        subtitles=subtitles_out(rows.subtitles) if rows.subtitles else None,
        timeline=[history_out(event) for event in view.timeline],
    )


async def _bazarr_connected(context: ContextDep) -> bool:
    try:
        return await get_connections(context).config(ServiceKind.BAZARR) is not None
    except UnreadableCredentialsError:
        return False


def _manager_kind(title: Title) -> ServiceKind:
    return ServiceKind.RADARR if title.kind is TitleKind.MOVIE else ServiceKind.SONARR


@router.post("/{title_id}/sync", status_code=status.HTTP_202_ACCEPTED)
async def sync_title(title_id: int, session: SessionDep, context: ContextDep) -> SyncStarted:
    """Look at this title in every service now: Radarr or Sonarr, its queue and history,
    the downloads, Seerr and the newest in Jellyfin."""
    title = await _title(session, title_id)
    manager = _manager_kind(title)
    service_ids = (
        await session.scalars(
            select(TitleInstance.service_id).where(TitleInstance.title_id == title.id)
        )
    ).all()
    get_syncer(context).nudge(
        (
            f"{manager.value}.queue",
            f"{manager.value}.history",
            "sabnzbd.downloads",
            "qbittorrent.downloads",
            "seerr.requests",
            "jellyfin.recent",
        ),
        {manager: service_ids} if service_ids else None,
    )
    return SyncStarted(job_id=await sync_soon(context))


# --------------------------------------------------------------------------- poster


def _posters(request: Request) -> PosterCache:
    cache: PosterCache = request.app.state.posters
    return cache


@router.get(
    "/{title_id}/poster",
    response_class=Response,
    responses={
        200: {
            "content": {"image/jpeg": {}, "image/png": {}, "image/webp": {}, "image/svg+xml": {}},
            "description": "The poster, or a placeholder (SVG) where there is none.",
        }
    },
)
async def get_poster(
    title_id: int, request: Request, session: SessionDep, size: PosterSize = PosterSize.MEDIUM
) -> Response:
    """The poster of the title from Filmarr's store under ``/config/posters``, fetched from
    TMDB (or TheTVDB, fanart.tv) the first time it is asked for."""
    title = await _title(session, title_id)
    name, year, poster_url = title.name, title.year, title.poster_url
    await session.close()  # not needed while the picture is fetched
    path = await _posters(request).get(poster_url, size)
    if path is None:
        return Response(
            placeholder(name, year),
            media_type="image/svg+xml",
            headers={"Cache-Control": f"private, max-age={PLACEHOLDER_MAX_AGE}"},
        )
    return FileResponse(
        path,
        media_type=_MEDIA_TYPES.get(path.suffix.lstrip("."), "application/octet-stream"),
        headers={"Cache-Control": f"private, max-age={POSTER_MAX_AGE}"},
    )


# ------------------------------------------------------------------------- episodes


class EpisodeOut(BaseModel):
    season_number: int
    episode_number: int
    name: str | None
    air_date: date | None
    """Day of the broadcast where it airs."""
    aired_at: datetime | None
    monitored: bool
    has_file: bool
    downloading: bool
    """In the queue of Sonarr right now."""


@router.get("/{title_id}/episodes")
async def list_episodes(
    title_id: int,
    session: SessionDep,
    context: ContextDep,
    season: Annotated[int | None, Query(ge=0, description="Only this season.")] = None,
) -> list[EpisodeOut]:
    """The episodes of a series, asked from Sonarr right now: Filmarr keeps only the counts
    of each season."""
    title = await _title(session, title_id)
    if title.kind is not TitleKind.SERIES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "only series have episodes")
    instance = await session.scalar(
        select(TitleInstance).where(TitleInstance.title_id == title.id).limit(1)
    )
    if instance is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sonarr does not know this series")
    series_id = instance.service_id
    loading = {
        (entry.season_number, entry.episode_number)
        for entry in (
            await session.scalars(select(QueueItem).where(QueueItem.title_id == title.id))
        ).all()
    }
    await session.close()
    try:
        async with get_connections(context).sonarr() as sonarr:
            episodes = await sonarr.episodes(series_id, season_number=season)
    except NoConnectionError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, "no active Sonarr connection") from error
    except IntegrationResponseError as error:
        if error.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "Sonarr does not know this series any more"
            ) from error
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    except (IntegrationError, UnreadableCredentialsError) as error:
        logger.info("Episodes not read from Sonarr: %s", error)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    return [
        EpisodeOut(
            season_number=episode.season_number,
            episode_number=episode.episode_number,
            name=episode.title,
            air_date=episode.air_date,
            aired_at=episode.air_date_utc,
            monitored=episode.monitored,
            has_file=episode.has_file,
            downloading=(episode.season_number, episode.episode_number) in loading,
        )
        for episode in sorted(
            episodes, key=lambda episode: (episode.season_number, episode.episode_number)
        )
    ]
