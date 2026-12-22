"""The track of a title: where it stands and how it got there (FP-11.7).

Steps, in this order: requested, approved, found, downloading, imported, in Jellyfin,
subtitles. A title added to Radarr or Sonarr without a request starts at "found" (the first two
steps are skipped). Series have a track per season with numbers ("12 of 20 episodes").

``compute_track`` is a pure function of the rows Filmarr holds about a title, so the pages, the
API and Hermes all see the same answer, and a test needs no database.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from filmarr.db.models.titles import (
    DownloadItem,
    LibraryItem,
    QueueItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
    TrackStage,
)

STAGES = tuple(TrackStage)


class StepState(StrEnum):
    DONE = "done"
    CURRENT = "current"
    """Filmarr or a service works on this step right now, or it waits for a person."""
    PENDING = "pending"
    SKIPPED = "skipped"
    """Does not apply: no request (added directly), no Bazarr connected."""
    FAILED = "failed"
    """Declined, or the step went wrong."""


class Problem(StrEnum):
    """Why a title is stuck. The pages and Hermes say it in their own words."""

    REQUEST_FAILED = "request_failed"
    """Seerr could not hand the request to Radarr or Sonarr."""
    IMPORT_BLOCKED = "import_blocked"
    """Radarr or Sonarr cannot import the download and waits for a person."""
    QUEUE_WARNING = "queue_warning"
    """Radarr or Sonarr report a warning for the download."""
    DOWNLOAD_FAILED = "download_failed"
    STALLED = "stalled"
    """A torrent gets no data: nobody has what is missing."""


_IMPORT_STATES = {"importPending", "importing", "importBlocked"}
_ACTIVE_DOWNLOAD = {"queued", "downloading", "stalled", "processing", "paused"}
_UPCOMING_MOVIE = {"tba", "announced", "inCinemas"}


@dataclass(frozen=True)
class TitleRows:
    """Everything Filmarr holds about one title."""

    instances: Sequence[TitleInstance] = ()
    requests: Sequence[TitleRequest] = ()
    queue: Sequence[QueueItem] = ()
    downloads: Sequence[DownloadItem] = ()
    library: Sequence[LibraryItem] = ()
    subtitles: Sequence[SubtitleState] = ()


@dataclass(frozen=True)
class Step:
    stage: TrackStage
    state: StepState
    at: datetime | None = None
    """When the step was reached, if Filmarr knows."""
    done: int | None = None
    """Series: episodes that went through this step."""
    total: int | None = None
    """Series: episodes that count."""


@dataclass(frozen=True)
class SeasonTrack:
    season_number: int
    status: TitleStatus
    monitored: bool
    episodes: int
    """Episodes that count (aired and monitored, or with a file), as Sonarr counts them."""
    files: int
    """Episodes whose file is there."""
    total: int
    """All episodes Sonarr knows, also future and unmonitored ones."""
    in_library: int
    """Episodes Jellyfin has."""
    downloading: int
    """Episodes in the queue."""
    subtitles_missing: int
    next_airing: datetime | None = None


@dataclass(frozen=True)
class Track:
    status: TitleStatus
    stage: TrackStage | None
    """The furthest step reached."""
    steps: tuple[Step, ...]
    progress: float | None = None
    problem: Problem | None = None
    problem_detail: str | None = None
    """The service's own words."""
    seasons: tuple[SeasonTrack, ...] = field(default=())


def _latest_request(requests: Sequence[TitleRequest]) -> TitleRequest | None:
    """The request that tells where the title stands: the newest one, but a declined one
    only if there is no other."""
    ordered = sorted(requests, key=lambda request: request.requested_at, reverse=True)
    for request in ordered:
        if request.status != "declined":
            return request
    return ordered[0] if ordered else None


def _progress(queue: Sequence[QueueItem], downloads: Sequence[DownloadItem]) -> float | None:
    """How far the downloads of the queue are, by bytes. The client's own number wins."""
    by_id = {download.download_id: download for download in downloads}
    total = 0
    done = 0.0
    seen: set[str] = set()
    for item in queue:
        key = item.download_id or f"queue:{item.id}"
        if key in seen:  # a season pack: one download, an entry per episode
            continue
        seen.add(key)
        download = by_id.get(item.download_id or "")
        size = (download.size_bytes if download else None) or item.size_bytes
        progress = download.progress if download else item.progress
        if size:
            total += size
            done += size * progress
    if not seen:
        return None
    if total:
        return round(done / total, 4)
    return round(max(item.progress for item in queue), 4)


def _problem(
    queue: Sequence[QueueItem],
    downloads: Sequence[DownloadItem],
    request: TitleRequest | None,
) -> tuple[Problem | None, str | None]:
    by_id = {download.download_id: download for download in downloads}
    for item in queue:
        detail = item.error or (item.messages[0] if item.messages else None)
        if item.tracked_state == "importBlocked":
            return Problem.IMPORT_BLOCKED, detail
        if item.tracked_status == "error" or item.status == "failed":
            return Problem.DOWNLOAD_FAILED, detail
        download = by_id.get(item.download_id or "")
        if download is not None and download.state == "error":
            return Problem.DOWNLOAD_FAILED, download.error
        if download is not None and download.state == "stalled":
            return Problem.STALLED, None
        if item.tracked_status == "warning" or item.status == "warning":
            return Problem.QUEUE_WARNING, detail
    if request is not None and request.status == "failed":
        return Problem.REQUEST_FAILED, None
    return None, None


def _seasons(
    instance: TitleInstance | None,
    rows: TitleRows,
    *,
    subtitles_known: bool,
) -> tuple[SeasonTrack, ...]:
    if instance is None:
        return ()
    library: dict[int, int] = {}
    for item in rows.library:
        for key, count in item.seasons.items():
            number = int(key)
            library[number] = max(library.get(number, 0), count)
    downloading: dict[int, int] = {}
    for queue_item in rows.queue:
        if queue_item.season_number is not None:
            downloading[queue_item.season_number] = downloading.get(queue_item.season_number, 0) + 1
    missing: dict[int, int] = {}
    for state in rows.subtitles:
        for key, count in state.seasons.items():
            missing[int(key)] = missing.get(int(key), 0) + count
    seasons: list[SeasonTrack] = []
    for raw in instance.seasons:
        number = int(raw.get("season", 0))
        monitored = bool(raw.get("monitored", False))
        files = int(raw.get("files", 0))
        if number == 0 and not monitored and not files:
            continue  # specials nobody asked for
        episodes = int(raw.get("episodes", 0))
        next_airing = _parse_time(raw.get("next_airing"))
        season = SeasonTrack(
            season_number=number,
            status=TitleStatus.WANTED,
            monitored=monitored,
            episodes=episodes,
            files=files,
            total=int(raw.get("total", 0)),
            in_library=library.get(number, 0),
            downloading=downloading.get(number, 0),
            subtitles_missing=missing.get(number, 0),
            next_airing=next_airing,
        )
        seasons.append(replace(season, status=_season_status(season, subtitles_known)))
    return tuple(seasons)


def _season_status(season: SeasonTrack, subtitles_known: bool) -> TitleStatus:
    if season.downloading:
        return TitleStatus.DOWNLOADING
    if season.episodes and season.files >= season.episodes:
        if season.in_library >= season.files:
            if subtitles_known and not season.subtitles_missing:
                return TitleStatus.COMPLETE
            return TitleStatus.AVAILABLE
        return TitleStatus.IMPORTED
    if season.files:
        return TitleStatus.PARTIAL
    if not season.episodes and season.next_airing is not None:
        return TitleStatus.UPCOMING
    return TitleStatus.WANTED if season.monitored else TitleStatus.UNMONITORED


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def compute_track(title: Title, rows: TitleRows, *, now: datetime, subtitles_known: bool) -> Track:
    """Where ``title`` stands. ``subtitles_known``: Bazarr is connected, so "nothing missing"
    means the subtitles are complete."""
    instance = rows.instances[0] if rows.instances else None
    request = _latest_request(rows.requests)
    in_library = bool(rows.library)
    is_series = title.kind is TitleKind.SERIES
    files = (
        (instance.episode_file_count if is_series else int(instance.has_file)) if instance else 0
    )
    has_files = files > 0
    importing = any(item.tracked_state in _IMPORT_STATES for item in rows.queue)
    subtitles_missing = any(state.missing for state in rows.subtitles)
    progress = _progress(rows.queue, rows.downloads)
    problem, detail = _problem(rows.queue, rows.downloads, request)
    seasons = _seasons(instance, rows, subtitles_known=subtitles_known) if is_series else ()

    # ----------------------------------------------------------------------- steps
    steps: list[Step] = []
    if request is None:
        steps.append(Step(TrackStage.REQUESTED, StepState.SKIPPED))
        steps.append(Step(TrackStage.APPROVED, StepState.SKIPPED))
    else:
        steps.append(Step(TrackStage.REQUESTED, StepState.DONE, request.requested_at))
        approved = {
            "pending": StepState.CURRENT,
            "declined": StepState.FAILED,
        }.get(request.status, StepState.DONE)
        steps.append(
            Step(
                TrackStage.APPROVED,
                approved,
                request.changed_at if approved is StepState.DONE else None,
            )
        )
    first_queued = min((item.first_seen_at for item in rows.queue), default=None)
    found_done = has_files or bool(rows.queue) or in_library
    searching = instance is not None and instance.monitored and instance.available is not False
    steps.append(
        Step(
            TrackStage.FOUND,
            StepState.DONE if found_done else StepState.CURRENT if searching else StepState.PENDING,
            first_queued,
        )
    )
    episodes = instance.episode_count if (instance and is_series) else None
    if rows.queue and not importing:
        downloading = StepState.CURRENT
    elif has_files or in_library or importing:
        downloading = StepState.DONE
    else:
        downloading = StepState.PENDING
    steps.append(Step(TrackStage.DOWNLOADING, downloading, first_queued))
    if importing:
        imported = StepState.CURRENT
    elif has_files or (in_library and instance is None):
        imported = StepState.DONE
    else:
        imported = StepState.PENDING
    steps.append(
        Step(
            TrackStage.IMPORTED,
            imported,
            instance.added_at if instance is not None and imported is StepState.DONE else None,
            done=files if is_series else None,
            total=episodes,
        )
    )
    library_count = max((item.episode_count for item in rows.library), default=0)
    if in_library:
        available = StepState.DONE
    elif has_files:
        available = StepState.CURRENT
    else:
        available = StepState.PENDING
    steps.append(
        Step(
            TrackStage.AVAILABLE,
            available,
            min((item.first_seen_at for item in rows.library), default=None),
            done=library_count if is_series else None,
            total=files if is_series else None,
        )
    )
    if not subtitles_known:
        subtitle_step = StepState.SKIPPED
    elif in_library and not subtitles_missing:
        subtitle_step = StepState.DONE
    elif in_library or (has_files and subtitles_missing):
        subtitle_step = StepState.CURRENT
    else:
        subtitle_step = StepState.PENDING
    # Reached when Bazarr first missed something; when they arrived Filmarr does not keep.
    missing_since = min(
        (
            state.first_seen_at
            for state in rows.subtitles
            if state.missing and state.first_seen_at is not None
        ),
        default=None,
    )
    steps.append(
        Step(
            TrackStage.SUBTITLES,
            subtitle_step,
            missing_since if subtitle_step is StepState.CURRENT else None,
        )
    )

    stage: TrackStage | None = None
    for step in steps:
        if step.state is StepState.DONE:
            stage = step.stage

    # ---------------------------------------------------------------------- status
    status = _status(
        title,
        instance,
        request,
        rows,
        seasons,
        now=now,
        importing=importing,
        subtitles_known=subtitles_known,
        subtitles_missing=subtitles_missing,
    )
    return Track(
        status=status,
        stage=stage,
        steps=tuple(steps),
        progress=progress if rows.queue else None,
        problem=problem,
        problem_detail=detail,
        seasons=seasons,
    )


def _status(
    title: Title,
    instance: TitleInstance | None,
    request: TitleRequest | None,
    rows: TitleRows,
    seasons: tuple[SeasonTrack, ...],
    *,
    now: datetime,
    importing: bool,
    subtitles_known: bool,
    subtitles_missing: bool,
) -> TitleStatus:
    in_library = bool(rows.library)
    if instance is None and request is None and not in_library:
        return TitleStatus.REMOVED
    if rows.queue:
        loading = [item for item in rows.queue if item.tracked_state not in _IMPORT_STATES]
        return TitleStatus.DOWNLOADING if loading or not importing else TitleStatus.IMPORTING
    complete = (
        TitleStatus.COMPLETE
        if subtitles_known and not subtitles_missing
        else (TitleStatus.AVAILABLE)
    )
    if title.kind is TitleKind.SERIES and instance is not None:
        counted = [season for season in seasons if season.monitored or season.files]
        if not instance.episode_file_count:
            if in_library:
                return complete
            if counted and all(season.status is TitleStatus.UPCOMING for season in counted):
                return TitleStatus.UPCOMING
            return TitleStatus.WANTED if instance.monitored else TitleStatus.UNMONITORED
        if instance.episode_count and instance.episode_file_count < instance.episode_count:
            return TitleStatus.PARTIAL
        if not in_library:
            return TitleStatus.IMPORTED
        library = max(item.episode_count for item in rows.library)
        return complete if library >= instance.episode_file_count else TitleStatus.AVAILABLE
    if instance is not None:
        if instance.has_file:
            return complete if in_library else TitleStatus.IMPORTED
        if in_library:
            return complete
        if not instance.monitored:
            return TitleStatus.UNMONITORED
        if instance.available is False or (
            instance.status in _UPCOMING_MOVIE
            and (instance.released_at is None or instance.released_at > now)
        ):
            return TitleStatus.UPCOMING
        return TitleStatus.WANTED
    if in_library:
        return complete
    if request is None:
        return TitleStatus.REMOVED
    # Seerr's words for the media of the request (``MediaStatus.DELETED``).
    if request.status in ("approved", "completed") and request.media_status == "deleted":
        return TitleStatus.REMOVED  # it was there and was deleted: nothing is coming
    return {
        "pending": TitleStatus.REQUESTED,
        "declined": TitleStatus.DECLINED,
    }.get(request.status, TitleStatus.APPROVED)
