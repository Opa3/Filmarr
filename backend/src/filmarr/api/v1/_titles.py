"""How titles, requests and downloads look in the answers of the API.

Shared by ``titles``, ``requests``, ``activity`` and ``overview``; the leading underscore keeps
this module out of the routers (``api/v1/__init__.py``).
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.people.names import PeopleNames
from filmarr.core.titles.queries import (
    EpisodeCount,
    QueueGroup,
    episode_counts,
    jellyfin_links,
    titles_by_id,
)
from filmarr.core.titles.track import Problem, SeasonTrack, Step, StepState
from filmarr.db.models.events import Event
from filmarr.db.models.titles import (
    DownloadItem,
    QueueItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
    TrackStage,
)

POSTER_PATH = "/api/v1/titles/{id}/poster"


class EpisodesOut(BaseModel):
    """Series: "12 of 20 episodes"."""

    files: int
    """Episodes whose file is there."""
    episodes: int
    """Episodes that count: aired and monitored, or with a file (as Sonarr counts them)."""


class TitleOut(BaseModel):
    """A film or a series, as lists show it."""

    id: int
    kind: TitleKind
    name: str
    original_name: str | None
    year: int | None
    tmdb_id: int | None
    tvdb_id: int | None
    imdb_id: str | None
    status: TitleStatus
    """Where it stands, in one word."""
    stage: TrackStage | None
    """The furthest step of its track."""
    progress: float | None
    """0 to 1 while it loads."""
    problem: Problem | None
    """Why it is stuck."""
    problem_detail: str | None
    """The service's own words about the problem."""
    status_changed_at: datetime
    episodes: EpisodesOut | None
    """Only for series."""
    jellyfin_url: str | None
    """The title in Jellyfin, once Jellyfin has it."""
    poster: str
    """The poster through Filmarr; add ``?size=small``, ``medium`` or ``large``. Always a
    picture: a placeholder where there is no poster."""


def title_out(
    title: Title, *, jellyfin_url: str | None = None, episodes: EpisodeCount | None = None
) -> TitleOut:
    return TitleOut(
        id=title.id,
        kind=title.kind,
        name=title.name,
        original_name=title.original_name,
        year=title.year,
        tmdb_id=title.tmdb_id,
        tvdb_id=title.tvdb_id,
        imdb_id=title.imdb_id,
        status=title.status,
        stage=title.stage,
        progress=title.progress,
        problem=_problem(title.problem),
        problem_detail=title.problem_detail,
        status_changed_at=title.status_changed_at,
        episodes=(
            EpisodesOut(files=episodes.files, episodes=episodes.episodes) if episodes else None
        ),
        jellyfin_url=jellyfin_url,
        poster=POSTER_PATH.format(id=title.id),
    )


async def titles_out(session: AsyncSession, titles: Sequence[Title]) -> list[TitleOut]:
    """Several titles at once, with their Jellyfin links and episode counts."""
    ids = [title.id for title in titles]
    links = await jellyfin_links(session, ids)
    counts = await episode_counts(session, ids)
    return [
        title_out(title, jellyfin_url=links.get(title.id), episodes=counts.get(title.id))
        for title in titles
    ]


async def titles_out_by_id(session: AsyncSession, title_ids: set[int]) -> dict[int, TitleOut]:
    titles = await titles_by_id(session, title_ids)
    return {title.id: title for title in await titles_out(session, list(titles.values()))}


def _problem(value: str | None) -> Problem | None:
    try:
        return Problem(value) if value else None
    except ValueError:  # pragma: no cover - only the track writes it
        return None


# --------------------------------------------------------------------------- the track


class StepOut(BaseModel):
    stage: TrackStage
    state: StepState
    at: datetime | None
    """When the step was reached, if Filmarr knows."""
    done: int | None
    """Series: episodes that went through this step."""
    total: int | None
    """Series: episodes that count."""


def step_out(step: Step) -> StepOut:
    return StepOut(stage=step.stage, state=step.state, at=step.at, done=step.done, total=step.total)


class SeasonOut(BaseModel):
    season_number: int
    """0 holds the specials."""
    status: TitleStatus
    monitored: bool
    episodes: int
    """Episodes that count: aired and monitored, or with a file."""
    files: int
    """Episodes whose file is there."""
    total: int
    """All episodes Sonarr knows, also future and unmonitored ones."""
    in_library: int
    """Episodes Jellyfin has."""
    downloading: int
    """Episodes in the queue."""
    subtitles_missing: int
    """Episodes Bazarr misses a subtitle for."""
    next_airing: datetime | None


def season_out(season: SeasonTrack) -> SeasonOut:
    return SeasonOut(
        season_number=season.season_number,
        status=season.status,
        monitored=season.monitored,
        episodes=season.episodes,
        files=season.files,
        total=season.total,
        in_library=season.in_library,
        downloading=season.downloading,
        subtitles_missing=season.subtitles_missing,
        next_airing=season.next_airing,
    )


# ---------------------------------------------------------------------- service rows


class InstanceOut(BaseModel):
    """The title in Radarr (film) or Sonarr (series)."""

    connection_id: int
    service_id: int
    """Its number in Radarr or Sonarr."""
    monitored: bool
    status: str | None
    """Radarr: ``tba``, ``announced``, ``inCinemas``, ``released``. Sonarr: ``continuing``,
    ``ended``, ``upcoming``."""
    quality_profile: str | None
    has_file: bool
    quality: str | None
    """Of the file of a film."""
    size_bytes: int
    slug: str | None
    """Series: its name in the addresses of Sonarr's web UI (``/series/<slug>``)."""
    released_at: datetime | None
    added_at: datetime | None
    file_added_at: datetime | None
    synced_at: datetime


def instance_out(instance: TitleInstance) -> InstanceOut:
    return InstanceOut(
        connection_id=instance.connection_id,
        service_id=instance.service_id,
        monitored=instance.monitored,
        status=instance.status,
        quality_profile=instance.quality_profile,
        has_file=instance.has_file,
        quality=instance.quality,
        size_bytes=instance.size_bytes,
        slug=instance.slug,
        released_at=instance.released_at,
        added_at=instance.added_at,
        file_added_at=instance.file_added_at,
        synced_at=instance.synced_at,
    )


class RequestOut(BaseModel):
    """A request in Seerr."""

    id: int
    connection_id: int
    service_id: int
    """Its number in Seerr."""
    status: str
    """``pending``, ``approved``, ``declined``, ``failed``, ``completed``."""
    media_status: str | None
    """What Seerr says about the title: ``pending``, ``processing``, ``partially_available``,
    ``available``, ..."""
    is_4k: bool
    seasons: list[int]
    """Series: the seasons asked for."""
    requested_by: str | None
    decided_by: str | None
    is_auto_request: bool
    """Seerr asked by itself (a watchlist)."""
    requested_at: datetime
    changed_at: datetime


def request_out(request: TitleRequest, names: PeopleNames | None = None) -> RequestOut:
    """``names``: show the person instead of the Seerr account where one is known."""
    return RequestOut(
        id=request.id,
        connection_id=request.connection_id,
        service_id=request.service_id,
        status=request.status,
        media_status=request.media_status,
        is_4k=request.is_4k,
        seasons=list(request.seasons or []),
        requested_by=names.requester(request.requested_by_id, request.requested_by_name)
        if names
        else request.requested_by_name,
        decided_by=request.decided_by_name,
        is_auto_request=request.is_auto_request,
        requested_at=request.requested_at,
        changed_at=request.changed_at,
    )


class EpisodeRef(BaseModel):
    season_number: int
    episode_number: int


class ClientDownloadOut(BaseModel):
    """The download as SABnzbd or qBittorrent see it."""

    connection_id: int
    name: str
    category: str
    state: str
    """``queued``, ``downloading``, ``paused``, ``stalled``, ``processing``, ``completed``,
    ``seeding``, ``failed``, ..."""
    client_state: str
    """The client's own word."""
    stage: str | None
    """SABnzbd after loading: ``verifying``, ``repairing``, ``extracting``, ..."""
    progress: float
    size_bytes: int | None
    remaining_bytes: int | None
    speed: int | None
    """Bytes per second."""
    eta_seconds: int | None
    error: str | None
    added_at: datetime | None
    completed_at: datetime | None


def client_download_out(download: DownloadItem) -> ClientDownloadOut:
    return ClientDownloadOut(
        connection_id=download.connection_id,
        name=download.name,
        category=download.category,
        state=download.state,
        client_state=download.client_state,
        stage=download.stage,
        progress=download.progress,
        size_bytes=download.size_bytes,
        remaining_bytes=download.remaining_bytes,
        speed=download.speed,
        eta_seconds=download.eta_seconds,
        error=download.error,
        added_at=download.added_at,
        completed_at=download.completed_at,
    )


class QueueOut(BaseModel):
    """One download in the queue of Radarr or Sonarr. A season pack is one download with an
    entry per episode."""

    key: str
    connection_id: int
    download_id: str | None
    """``None``: Radarr or Sonarr hold the release back (delay profile)."""
    release: str
    status: str
    """Of the download: ``queued``, ``downloading``, ``paused``, ``completed``, ``delay``,
    ``failed``, ``warning``, ..."""
    tracked_state: str | None
    """What Radarr or Sonarr do with it: ``downloading``, ``importPending``, ``importing``,
    ``importBlocked``, ``imported``, ``failedPending``, ``failed``."""
    tracked_status: str | None
    """``ok``, ``warning``, ``error``."""
    messages: list[str]
    """What Radarr or Sonarr say about it, such as why the import waits."""
    error: str | None
    protocol: str | None
    download_client: str | None
    indexer: str | None
    quality: str | None
    size_bytes: int
    size_left_bytes: int
    progress: float
    """0 to 1; the client's own number where Filmarr knows it."""
    estimated_completion: datetime | None
    added_at: datetime | None
    episodes: list[EpisodeRef]
    """Series: the episodes in this download."""
    client: ClientDownloadOut | None


def queue_out(group: QueueGroup) -> QueueOut:
    first = group.first
    messages: list[str] = []
    for entry in group.entries:
        messages += [message for message in entry.messages or [] if message not in messages]
    download = group.download
    progress = download.progress if download is not None else _queue_progress(group.entries)
    return QueueOut(
        key=group.key,
        connection_id=first.connection_id,
        download_id=first.download_id,
        release=first.release,
        status=first.status,
        tracked_state=first.tracked_state,
        tracked_status=first.tracked_status,
        messages=messages,
        error=first.error,
        protocol=first.protocol,
        download_client=first.download_client,
        indexer=first.indexer,
        quality=first.quality,
        size_bytes=first.size_bytes,
        size_left_bytes=first.size_left_bytes,
        progress=progress,
        estimated_completion=first.estimated_completion,
        added_at=first.added_at,
        episodes=sorted(
            (
                EpisodeRef(season_number=entry.season_number, episode_number=entry.episode_number)
                for entry in group.entries
                if entry.season_number is not None and entry.episode_number is not None
            ),
            key=lambda episode: (episode.season_number, episode.episode_number),
        ),
        client=client_download_out(download) if download is not None else None,
    )


def _queue_progress(entries: Sequence[QueueItem]) -> float:
    """Radarr and Sonarr give the size of the whole download on every entry of a pack."""
    first = entries[0]
    if first.size_bytes <= 0:
        return first.progress
    return max(0.0, min(1.0, 1 - first.size_left_bytes / first.size_bytes))


class SubtitlesOut(BaseModel):
    """What Bazarr misses."""

    missing: list[str]
    """Languages, such as ``de``, ``en``."""
    episodes_missing: int
    """Series: episodes that miss a subtitle."""
    seasons: dict[int, int]
    """Series: episodes that miss a subtitle, by season."""


def subtitles_out(states: Sequence[SubtitleState]) -> SubtitlesOut:
    missing: list[str] = []
    seasons: dict[int, int] = {}
    episodes = 0
    for state in states:
        missing += [language for language in state.missing or [] if language not in missing]
        episodes += state.episodes_missing
        for season, count in (state.seasons or {}).items():
            seasons[int(season)] = seasons.get(int(season), 0) + count
    return SubtitlesOut(missing=missing, episodes_missing=episodes, seasons=seasons)


# --------------------------------------------------------------------------- history


class HistoryOut(BaseModel):
    """Something that happened to a title (``title.*``, ``request.*``, ``download.*``,
    ``subtitles.*``)."""

    id: int
    occurred_at: datetime
    event_type: str
    message: str | None
    """German, ready to show."""
    data: dict[str, Any]
    """What the message says, as values (names, season and episode numbers, quality, ...)."""
    connection_id: int | None
    title_id: int | None
    title: TitleOut | None


def history_out(event: Event, title: TitleOut | None = None) -> HistoryOut:
    return HistoryOut(
        id=event.id,
        occurred_at=event.occurred_at,
        event_type=event.event_type,
        message=event.message,
        data=event.data or {},
        connection_id=event.connection_id,
        title_id=event.title_id,
        title=title,
    )


async def histories_out(session: AsyncSession, events: Sequence[Event]) -> list[HistoryOut]:
    titles = await titles_out_by_id(
        session, {event.title_id for event in events if event.title_id is not None}
    )
    return [
        history_out(event, titles.get(event.title_id) if event.title_id is not None else None)
        for event in events
    ]
