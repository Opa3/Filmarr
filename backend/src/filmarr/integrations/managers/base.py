"""Interface for the media managers: Radarr (films) and Sonarr (series).

Both speak the same API dialect, so most of the interface is shared (``MediaManager``). What
only one of them knows is in ``MovieManager`` (Radarr) and ``SeriesManager`` (Sonarr).

Identifiers: every ``id`` is the service's own number and only means something inside that one
instance. Titles are matched across services by ``tmdb_id``, ``tvdb_id`` and ``imdb_id``,
downloads by ``download_id`` (compare without regard to case).

Words: enums carry the words of the service (``importBlocked``, ``downloadClientUnavailable``),
so a value can be looked up in its documentation. Where Radarr and Sonarr use different words
for the same thing (``movieFileDeleted`` and ``episodeFileDeleted``), one neutral word stands
for both (``fileDeleted``). Those enums say so.

Download links and magnet links are never part of a data type: they carry passkeys. The one
exception is ``Release.guid``, which the service needs back to load a release.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, SecretStr

from filmarr.integrations.base import ServiceAdapter, ServiceKind


class ManagerModel(BaseModel):
    """Base of all data types here: immutable, lists are tuples."""

    model_config = ConfigDict(frozen=True)


class Page[T](ManagerModel):
    """One page of a list the service hands out in pages. ``page`` starts at 1."""

    items: tuple[T, ...]
    page: int
    page_size: int
    total: int
    """How many entries there are on all pages together."""

    @property
    def has_more(self) -> bool:
        return self.page * self.page_size < self.total


async def collect_pages[T](
    fetch: Callable[[int], Awaitable[Page[T]]], *, max_pages: int = 50
) -> list[T]:
    """All entries of a paged call: ``await collect_pages(lambda n: radarr.queue(page=n))``.

    Stops after ``max_pages`` pages, so a list that grows while it is read cannot keep the
    caller busy forever.
    """
    items: list[T] = []
    for number in range(1, max_pages + 1):
        page = await fetch(number)
        items.extend(page.items)
        if not page.items or not page.has_more:
            break
    return items


# --------------------------------------------------------------------------- small parts


class Language(ManagerModel):
    id: int
    name: str
    """As the service calls it: ``German``, ``English``."""


class Quality(ManagerModel):
    """Quality of a release or file. Complete enough to be sent back for a manual import."""

    id: int
    name: str
    """``Bluray-1080p``, ``WEBDL-2160p``."""
    source: str | None = None
    """The service's word: ``bluray``, ``webdl`` (Radarr), ``web``, ``television`` (Sonarr)."""
    resolution: int | None = None
    """Lines: 720, 1080, 2160. ``None`` if the quality has none (``Unknown``)."""
    modifier: str | None = None
    """Radarr only: ``remux``, ``brdisk``, ``screener``, ... ``None`` stands for ``none``."""
    revision: int = 1
    """2 and above: a proper."""
    real: int = 0
    is_repack: bool = False


class DownloadProtocol(StrEnum):
    UNKNOWN = "unknown"
    USENET = "usenet"
    TORRENT = "torrent"


class Rejection(ManagerModel):
    """Why the service will not take a file or release on its own."""

    reason: str
    permanent: bool = True
    """``False``: it may pass later (a delay, a release that is not out yet)."""


# ---------------------------------------------------------------------------- the instance


class HealthLevel(StrEnum):
    OK = "ok"
    NOTICE = "notice"
    WARNING = "warning"
    ERROR = "error"


class HealthMessage(ManagerModel):
    """One line of the service's own health check (System → Status)."""

    source: str
    """Which check: ``IndexerStatusCheck``, ``RootFolderCheck``, ..."""
    level: HealthLevel
    message: str
    wiki_url: str | None = None


class DiskSpace(ManagerModel):
    path: str
    label: str | None = None
    free_bytes: int
    total_bytes: int


class RootFolder(ManagerModel):
    id: int
    path: str
    accessible: bool
    free_bytes: int | None = None
    total_bytes: int | None = None
    """Sonarr only."""


class QualityProfile(ManagerModel):
    id: int
    name: str
    upgrade_allowed: bool = False
    cutoff: str | None = None
    """Name of the quality (or group) up to which upgrades are fetched."""


class Tag(ManagerModel):
    id: int
    label: str


# ---------------------------------------------------------- profiles and custom formats


class QualityOption(ManagerModel):
    """One quality the service knows (``Bluray-1080p``): what a profile can allow."""

    id: int
    name: str
    source: str | None = None
    """The service's word: ``bluray``, ``webdl``, ``unknown`` (Radarr), ``television``, ``web``,
    ``televisionRaw`` (Sonarr)."""
    resolution: int | None = None
    """Lines: 480, 720, 1080, 2160. 0 or ``None``: the quality has none (``DVD`` in Radarr)."""
    modifier: str | None = None
    """Radarr only: ``remux``, ``brdisk``, ``screener``, ``rawhd``, ``regional``. ``None``
    stands for ``none``."""


class QualityStep(ManagerModel):
    """One rank of a quality profile. Qualities in the same step are equal: only the custom
    formats and the size tell them apart. Steps are listed from the worst to the best."""

    name: str
    quality_ids: tuple[int, ...]
    """``QualityOption.id`` of the qualities in this step. One: a plain quality, several: a
    group of the service."""


class FormatKind(StrEnum):
    """The kinds of condition Filmarr writes into a custom format. Both services use these
    names for them."""

    LANGUAGE = "LanguageSpecification"
    """Field ``value``: a ``Language.id``; ``exceptLanguage``: true for "any other"."""
    SIZE = "SizeSpecification"
    """Fields ``min`` and ``max`` in GB: met above ``min`` up to and including ``max``. The
    size is that of the whole release (a season pack counts as one)."""
    RELEASE_TYPE = "ReleaseTypeSpecification"
    """Sonarr only. Field ``value``: 1 single episode, 2 multi-episode, 3 season pack."""
    RESOLUTION = "ResolutionSpecification"
    """Field ``value``: the lines of the picture, 480, 720, 1080 or 2160 (what the quality of the
    release or of the file says)."""


class FormatCondition(ManagerModel):
    kind: FormatKind
    name: str
    fields: Mapping[str, int | float | bool]
    required: bool = False
    """All required conditions have to be met, of the others one is enough."""
    negate: bool = False


class CustomFormatDraft(ManagerModel):
    """A custom format as Filmarr wants it. It gives releases a score in the profile."""

    name: str
    conditions: tuple[FormatCondition, ...]


class CustomFormat(ManagerModel):
    id: int
    name: str


class ProfileDraft(ManagerModel):
    """A quality profile as Filmarr wants it. ``MediaManager.save_quality_profile`` turns it
    into what the service stores; qualities no step names are not allowed."""

    name: str
    upgrade_allowed: bool
    steps: tuple[QualityStep, ...]
    above_quality_ids: tuple[int, ...] = ()
    """Qualities that are not allowed but rank **above** every step (listed from the worst to
    the best). A file of such a quality counts as better than anything the profile allows, so
    the service neither replaces it nor looks for an upgrade. The others that no step names
    rank below the steps: a file of one of those counts as worse than any step."""
    cutoff: str
    """Name of the step up to which the service upgrades."""
    min_format_score: int = 0
    """A release whose custom formats add up to less is refused."""
    cutoff_format_score: int = 0
    """Upgrades go on until the custom formats add up to this."""
    min_upgrade_format_score: int = 1
    format_scores: Mapping[str, int] = {}
    """Score per custom format, by its name. Every other format scores 0."""
    any_language: bool = True
    """Radarr only: the profile itself asks for no language (the custom formats do)."""


class Saved(ManagerModel):
    """What ``save_custom_format`` and ``save_quality_profile`` did."""

    id: int
    created: bool
    changed: bool
    """``False``: the service held exactly this already, nothing was sent."""


class ManagerDownloadClient(ManagerModel):
    """A download client as it is entered in Radarr or Sonarr.

    ``category`` is how the instance marks its downloads in that client. With it the core tells
    which entries of the client belong to this instance. Credentials are never read.
    """

    id: int
    name: str
    implementation: str
    """The service's word: ``QBittorrent``, ``Sabnzbd``, ``Transmission``, ..."""
    kind: ServiceKind | None = None
    """``qbittorrent`` or ``sabnzbd``. ``None``: a client Filmarr has no adapter for."""
    protocol: DownloadProtocol = DownloadProtocol.UNKNOWN
    enabled: bool = True
    priority: int = 1
    host: str | None = None
    port: int | None = None
    use_ssl: bool = False
    url_base: str | None = None
    address: str | None = None
    """``http(s)://host:port/url_base`` as the instance reaches the client."""
    category: str | None = None
    post_import_category: str | None = None
    """qBittorrent only: the category a download gets after the import."""
    remove_completed: bool = False
    remove_failed: bool = False


# --------------------------------------------------------------------------------- titles


class MovieStatus(StrEnum):
    TBA = "tba"
    ANNOUNCED = "announced"
    IN_CINEMAS = "inCinemas"
    RELEASED = "released"
    DELETED = "deleted"


class MediaFile(ManagerModel):
    """The file of a film or of an episode."""

    id: int
    relative_path: str | None = None
    path: str | None = None
    size_bytes: int = 0
    added_at: datetime | None = None
    quality: Quality | None = None
    languages: tuple[Language, ...] = ()
    release_group: str | None = None
    resolution: str | None = None
    """From the file itself: ``1920x1080``."""
    duration_seconds: int | None = None
    """How long the file plays, from the file itself."""
    custom_format_score: int | None = None
    quality_cutoff_not_met: bool = False


class Movie(ManagerModel):
    id: int | None
    """Number in Radarr. ``None``: a search result that is not in the library."""
    tmdb_id: int | None = None
    imdb_id: str | None = None
    title: str
    original_title: str | None = None
    year: int | None = None
    monitored: bool = False
    status: MovieStatus = MovieStatus.TBA
    """How far the release is."""
    minimum_availability: MovieStatus | None = None
    is_available: bool = False
    """Released far enough for Radarr to search (see ``minimum_availability``)."""
    in_cinemas: datetime | None = None
    digital_release: datetime | None = None
    physical_release: datetime | None = None
    has_file: bool = False
    file: MediaFile | None = None
    size_on_disk_bytes: int = 0
    quality_profile_id: int | None = None
    path: str | None = None
    """Folder of the film."""
    root_folder_path: str | None = None
    added_at: datetime | None = None
    poster_url: str | None = None
    """Public address of the poster (TMDB), usable without a login."""
    tags: tuple[int, ...] = ()


class SeriesStatus(StrEnum):
    CONTINUING = "continuing"
    ENDED = "ended"
    UPCOMING = "upcoming"
    DELETED = "deleted"


class SeriesType(StrEnum):
    STANDARD = "standard"
    DAILY = "daily"
    ANIME = "anime"


class Season(ManagerModel):
    season_number: int
    """0 holds the specials."""
    monitored: bool = False
    episode_file_count: int = 0
    """Episodes with a file."""
    episode_count: int = 0
    """Episodes Sonarr wants: aired and monitored, or already there."""
    total_episode_count: int = 0
    """All episodes, also those that have not aired."""
    size_on_disk_bytes: int = 0
    next_airing: datetime | None = None
    previous_airing: datetime | None = None


class Series(ManagerModel):
    id: int | None
    """Number in Sonarr. ``None``: a search result that is not in the library."""
    tvdb_id: int | None = None
    tmdb_id: int | None = None
    """Only newer Sonarr versions know it."""
    imdb_id: str | None = None
    title: str
    title_slug: str | None = None
    """How Sonarr's web UI names the series in its address (``/series/<slug>``). Not to be
    derived from the title: Sonarr makes it unique by itself."""
    year: int | None = None
    status: SeriesStatus = SeriesStatus.CONTINUING
    series_type: SeriesType = SeriesType.STANDARD
    monitored: bool = False
    seasons: tuple[Season, ...] = ()
    episode_file_count: int = 0
    episode_count: int = 0
    total_episode_count: int = 0
    size_on_disk_bytes: int = 0
    next_airing: datetime | None = None
    previous_airing: datetime | None = None
    quality_profile_id: int | None = None
    path: str | None = None
    root_folder_path: str | None = None
    added_at: datetime | None = None
    poster_url: str | None = None
    tags: tuple[int, ...] = ()


class EpisodeFile(MediaFile):
    """A file of a series on disk. One file can hold more than one episode."""

    series_id: int
    season_number: int


class Episode(ManagerModel):
    id: int
    series_id: int
    tvdb_id: int | None = None
    season_number: int
    episode_number: int
    absolute_episode_number: int | None = None
    title: str | None = None
    air_date: date | None = None
    """Day of the broadcast where it airs."""
    air_date_utc: datetime | None = None
    has_file: bool = False
    monitored: bool = False
    file: MediaFile | None = None
    """Only if the call asked for the files."""
    series: Series | None = None
    """Only in lists across series (missing, cutoff, calendar)."""


# ---------------------------------------------------------------------------------- queue


class QueueStatus(StrEnum):
    """What the download itself does."""

    UNKNOWN = "unknown"
    QUEUED = "queued"
    PAUSED = "paused"
    DOWNLOADING = "downloading"
    COMPLETED = "completed"
    FAILED = "failed"
    WARNING = "warning"
    DELAY = "delay"
    """Held back by a delay profile, not handed to a client yet."""
    DOWNLOAD_CLIENT_UNAVAILABLE = "downloadClientUnavailable"
    FALLBACK = "fallback"


class TrackedDownloadState(StrEnum):
    """Where the service stands with a download it follows."""

    DOWNLOADING = "downloading"
    IMPORT_BLOCKED = "importBlocked"
    """Finished, but the service cannot import it on its own. Somebody has to decide."""
    IMPORT_PENDING = "importPending"
    IMPORTING = "importing"
    IMPORTED = "imported"
    FAILED_PENDING = "failedPending"
    FAILED = "failed"
    IGNORED = "ignored"


class TrackedDownloadStatus(StrEnum):
    """How the service rates the download."""

    OK = "ok"
    WARNING = "warning"
    ERROR = "error"


class StatusMessage(ManagerModel):
    """Why something is stuck: a title (mostly the file or release) and its lines."""

    title: str
    messages: tuple[str, ...] = ()


class QueueItem(ManagerModel):
    """One entry of the queue.

    Sonarr lists a download once per episode: a season pack shows up as several entries with the
    same ``download_id``. Entries the service cannot match to a title have no ``movie_id`` or
    ``series_id``.
    """

    id: int
    """Number of the entry in the queue, needed to remove it."""
    download_id: str | None = None
    """``None``: held back (``delay``) and not at a client yet."""
    title: str
    """Name of the release."""
    movie_id: int | None = None
    series_id: int | None = None
    season_number: int | None = None
    episode_id: int | None = None
    episode: Episode | None = None
    status: QueueStatus = QueueStatus.UNKNOWN
    tracked_state: TrackedDownloadState | None = None
    tracked_status: TrackedDownloadStatus | None = None
    status_messages: tuple[StatusMessage, ...] = ()
    error_message: str | None = None
    protocol: DownloadProtocol = DownloadProtocol.UNKNOWN
    download_client: str | None = None
    """Name of the client in the instance (``ManagerDownloadClient.name``)."""
    indexer: str | None = None
    quality: Quality | None = None
    languages: tuple[Language, ...] = ()
    custom_formats: tuple[str, ...] = ()
    custom_format_score: int = 0
    size_bytes: int = 0
    size_left_bytes: int = 0
    time_left: timedelta | None = None
    estimated_completion: datetime | None = None
    added_at: datetime | None = None
    output_path: str | None = None

    @property
    def progress(self) -> float:
        """Share that is downloaded, 0.0 to 1.0."""
        if self.size_bytes <= 0:
            return 0.0
        return min(1.0, max(0.0, 1.0 - self.size_left_bytes / self.size_bytes))


# -------------------------------------------------------------------------------- history


class HistoryEvent(StrEnum):
    """What happened. The words of the service, except where Radarr and Sonarr differ:
    ``fileDeleted`` (``movieFileDeleted``, ``episodeFileDeleted``), ``folderImported``
    (``movieFolderImported``, ``seriesFolderImported``) and ``fileRenamed``."""

    UNKNOWN = "unknown"
    GRABBED = "grabbed"
    """Sent to a download client."""
    IMPORTED = "downloadFolderImported"
    FAILED = "downloadFailed"
    IGNORED = "downloadIgnored"
    FILE_DELETED = "fileDeleted"
    FOLDER_IMPORTED = "folderImported"
    """Found in the library folder, not downloaded by the service."""
    FILE_RENAMED = "fileRenamed"


class HistoryRecord(ManagerModel):
    id: int
    event: HistoryEvent
    date: datetime
    download_id: str | None = None
    source_title: str | None = None
    """Name of the release."""
    movie_id: int | None = None
    series_id: int | None = None
    episode_id: int | None = None
    episode: Episode | None = None
    quality: Quality | None = None
    languages: tuple[Language, ...] = ()
    custom_format_score: int = 0
    quality_cutoff_not_met: bool = False
    indexer: str | None = None
    download_client: str | None = None
    protocol: DownloadProtocol | None = None
    release_group: str | None = None
    size_bytes: int | None = None
    reason: str | None = None
    """Why a file was deleted: ``Upgrade``, ``Manual``, ``MissingFromDisk``."""
    message: str | None = None
    """Why a download failed or was ignored."""
    dropped_path: str | None = None
    """Where the import took the file from."""
    imported_path: str | None = None
    file_id: int | None = None
    """An import: the file it became (``MediaFile.id``)."""


# ------------------------------------------------------------------------------- commands


class CommandStatus(StrEnum):
    QUEUED = "queued"
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"
    CANCELLED = "cancelled"
    ORPHANED = "orphaned"


class CommandResult(StrEnum):
    UNKNOWN = "unknown"
    SUCCESSFUL = "successful"
    UNSUCCESSFUL = "unsuccessful"
    INDETERMINATE = "indeterminate"


class Command(ManagerModel):
    """A task the service runs in the background (a search, an import)."""

    id: int
    name: str
    """``MoviesSearch``, ``EpisodeSearch``, ``ManualImport``, ..."""
    status: CommandStatus
    result: CommandResult = CommandResult.UNKNOWN
    message: str | None = None
    queued_at: datetime | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration: timedelta | None = None
    exception: str | None = None

    @property
    def finished(self) -> bool:
        return self.status not in (CommandStatus.QUEUED, CommandStatus.STARTED)


# ------------------------------------------------------------------------------- releases


class Release(ManagerModel):
    """One hit of the interactive search. ``guid`` and ``indexer_id`` together name it for
    ``grab``; the service remembers its hits for 30 minutes."""

    guid: str
    """Often an address, at some indexers one with a passkey in it: hand it back to ``grab``,
    never log it and never put it into the history."""
    indexer_id: int
    indexer: str | None = None
    title: str
    size_bytes: int = 0
    age: timedelta | None = None
    published_at: datetime | None = None
    protocol: DownloadProtocol = DownloadProtocol.UNKNOWN
    seeders: int | None = None
    leechers: int | None = None
    quality: Quality | None = None
    languages: tuple[Language, ...] = ()
    custom_formats: tuple[str, ...] = ()
    custom_format_score: int = 0
    release_group: str | None = None
    approved: bool = False
    """The service would take it on its own."""
    rejected: bool = False
    temporarily_rejected: bool = False
    rejections: tuple[str, ...] = ()
    download_allowed: bool = True
    """``False``: the service refuses to load it even on request."""
    movie_id: int | None = None
    """The film the service takes it for. ``None``: it could not tell."""
    series_id: int | None = None
    season_number: int | None = None
    episode_numbers: tuple[int, ...] = ()
    full_season: bool = False


# -------------------------------------------------------------------------- manual import


class ImportMode(StrEnum):
    AUTO = "auto"
    """As the download client is set up: copy or hardlink what still seeds, else move."""
    MOVE = "move"
    COPY = "copy"


class ImportChoice(ManagerModel):
    """One file and what to import it as. Built with ``ImportCandidate.choose``."""

    path: str
    folder_name: str | None = None
    download_id: str | None = None
    quality: Quality
    languages: tuple[Language, ...] = ()
    release_group: str | None = None
    indexer_flags: int = 0
    release_type: str | None = None
    movie_id: int | None = None
    """Radarr: the film."""
    series_id: int | None = None
    """Sonarr: the series."""
    episode_ids: tuple[int, ...] = ()
    """Sonarr: the episodes in this file."""


class ImportCandidate(ManagerModel):
    """A file of a finished download, with what the service takes it for and why it did not
    import it itself."""

    id: int
    path: str
    relative_path: str | None = None
    folder_name: str | None = None
    name: str | None = None
    size_bytes: int = 0
    download_id: str | None = None
    quality: Quality | None = None
    languages: tuple[Language, ...] = ()
    release_group: str | None = None
    custom_format_score: int = 0
    indexer_flags: int = 0
    release_type: str | None = None
    """Sonarr: ``singleEpisode``, ``multiEpisode``, ``seasonPack``."""
    rejections: tuple[Rejection, ...] = ()
    movie: Movie | None = None
    """Radarr: the film the file is taken for."""
    series: Series | None = None
    season_number: int | None = None
    episodes: tuple[Episode, ...] = ()

    def choose(
        self,
        *,
        movie_id: int | None = None,
        series_id: int | None = None,
        episode_ids: Sequence[int] | None = None,
        quality: Quality | None = None,
        languages: Sequence[Language] | None = None,
    ) -> ImportChoice:
        """This file with the mapping to import it with: what the service recognised, unless
        something else is given."""
        chosen_quality = quality or self.quality
        if chosen_quality is None:
            raise ValueError(f"{self.path}: no quality known, one has to be given")
        if movie_id is None and self.movie is not None:
            movie_id = self.movie.id
        if series_id is None and self.series is not None:
            series_id = self.series.id
        if episode_ids is None:
            episode_ids = [episode.id for episode in self.episodes]
        return ImportChoice(
            path=self.path,
            folder_name=self.folder_name,
            download_id=self.download_id,
            quality=chosen_quality,
            languages=tuple(languages) if languages is not None else self.languages,
            release_group=self.release_group,
            indexer_flags=self.indexer_flags,
            release_type=self.release_type,
            movie_id=movie_id,
            series_id=series_id,
            episode_ids=tuple(episode_ids),
        )


# ------------------------------------------------------------------------------ blocklist


class BlocklistEntry(ManagerModel):
    """A release the service will not grab again."""

    id: int
    source_title: str | None = None
    date: datetime | None = None
    movie_id: int | None = None
    series_id: int | None = None
    episode_ids: tuple[int, ...] = ()
    protocol: DownloadProtocol = DownloadProtocol.UNKNOWN
    indexer: str | None = None
    message: str | None = None
    quality: Quality | None = None
    languages: tuple[Language, ...] = ()


# ---------------------------------------------------------------------- adding a series


class SeriesMonitor(StrEnum):
    """Which episodes Sonarr monitors when a series is added."""

    ALL = "all"
    FUTURE = "future"
    MISSING = "missing"
    EXISTING = "existing"
    FIRST_SEASON = "firstSeason"
    LAST_SEASON = "lastSeason"
    PILOT = "pilot"
    RECENT = "recent"
    NONE = "none"


# ------------------------------------------------------------------------------- webhooks


class WebhookEventKind(StrEnum):
    """What a webhook reports. One set of words for both services: Radarr says ``MovieAdded``
    and Sonarr ``SeriesAdd``, here both are ``titleAdded``."""

    TEST = "test"
    GRAB = "grab"
    IMPORT = "import"
    """A file was imported (``Download``): one film, or one file of a series."""
    IMPORT_COMPLETE = "importComplete"
    """Sonarr only: every file of a download is imported."""
    RENAME = "rename"
    TITLE_ADDED = "titleAdded"
    TITLE_DELETED = "titleDeleted"
    FILE_DELETED = "fileDeleted"
    HEALTH = "health"
    HEALTH_RESTORED = "healthRestored"
    APPLICATION_UPDATE = "applicationUpdate"
    MANUAL_INTERACTION = "manualInteractionRequired"
    """A finished download that the service does not import by itself."""
    UNKNOWN = "unknown"


DEFAULT_WEBHOOK_EVENTS = frozenset(
    {
        WebhookEventKind.GRAB,
        WebhookEventKind.IMPORT,
        WebhookEventKind.IMPORT_COMPLETE,
        WebhookEventKind.TITLE_ADDED,
        WebhookEventKind.TITLE_DELETED,
        WebhookEventKind.FILE_DELETED,
        WebhookEventKind.HEALTH,
        WebhookEventKind.HEALTH_RESTORED,
        WebhookEventKind.MANUAL_INTERACTION,
    }
)
"""What Filmarr needs to hear to keep its picture of titles and downloads current."""


class WebhookEpisode(ManagerModel):
    """An episode as a webhook names it."""

    id: int
    season_number: int
    episode_number: int
    title: str | None = None
    air_date_utc: datetime | None = None


class WebhookEvent(ManagerModel):
    """What a service reports through its webhook, read by ``parse_webhook``.

    Which fields are filled depends on ``kind``. A test event carries an invented title; it is
    left out here, so nobody takes it for a real one.
    """

    kind: WebhookEventKind
    event_type: str
    """The word of the service (``Grab``, ``Download``, ``MovieDelete``)."""
    instance_name: str | None = None

    movie_id: int | None = None
    series_id: int | None = None
    tmdb_id: int | None = None
    tvdb_id: int | None = None
    imdb_id: str | None = None
    title: str | None = None
    year: int | None = None
    episodes: tuple[WebhookEpisode, ...] = ()

    download_id: str | None = None
    download_client: str | None = None
    release_title: str | None = None
    indexer: str | None = None
    quality: str | None = None
    """The name of the quality (``WEBDL-1080p``). Webhooks carry no more than that."""
    size_bytes: int | None = None
    is_upgrade: bool = False

    file_paths: tuple[str, ...] = ()
    """Where the imported or deleted files are (or were) in the library."""
    files_deleted: bool = False
    """With ``titleDeleted``: the files went with the title."""
    delete_reason: str | None = None

    tracked_status: TrackedDownloadStatus | None = None
    status_messages: tuple[StatusMessage, ...] = ()
    """With ``manualInteractionRequired``: why the download is not imported."""

    health_level: HealthLevel | None = None
    message: str | None = None
    wiki_url: str | None = None
    previous_version: str | None = None
    new_version: str | None = None


class WebhookSpec(ManagerModel):
    """A webhook Filmarr wants entered in a service.

    The service stores all of this and shows the address in its interface. A token belongs in
    ``password`` or ``headers``, not in the address.
    """

    name: str
    url: str
    username: str | None = None
    password: SecretStr | None = None
    """HTTP Basic credentials the service sends with every event."""
    headers: Mapping[str, SecretStr] = {}
    """Extra headers. Older versions of the services do not know them and leave them out."""
    events: frozenset[WebhookEventKind] = DEFAULT_WEBHOOK_EVENTS


class WebhookRegistration(ManagerModel):
    """A webhook as it is entered in a service. Password and header values stay behind."""

    id: int
    name: str
    url: str | None = None
    method: str = "POST"
    events: frozenset[WebhookEventKind] = frozenset()
    username: str | None = None
    has_password: bool = False
    header_names: tuple[str, ...] = ()


# ----------------------------------------------------------------------------- interfaces


class MediaManager(ServiceAdapter, Protocol):
    """What Radarr and Sonarr both do.

    Every method but ``status`` raises the errors of ``integrations/base.py``. When the service
    says why it refuses (a validation message, "try searching again"), the message of the
    ``IntegrationResponseError`` carries its words and ``status_code`` the HTTP status.
    """

    name: str
    """Name of the connection, as the person entered it."""

    # ------------------------------------------------------------------- the instance

    async def health(self) -> list[HealthMessage]:
        """The service's own health check. Empty: nothing to report."""
        ...

    async def disk_space(self) -> list[DiskSpace]: ...

    async def root_folders(self) -> list[RootFolder]: ...

    async def quality_profiles(self) -> list[QualityProfile]: ...

    async def tags(self) -> list[Tag]: ...

    async def languages(self) -> list[Language]:
        """The languages the service knows, with ``Any`` and ``Original`` where it has them."""
        ...

    async def quality_options(self) -> list[QualityOption]:
        """Every quality a profile could allow."""
        ...

    async def custom_formats(self) -> list[CustomFormat]: ...

    async def save_custom_format(self, draft: CustomFormatDraft) -> Saved:
        """Create the custom format of this name or change it to match ``draft``. Sends
        nothing when it matches already."""
        ...

    async def delete_custom_format(self, format_id: int) -> None: ...

    async def save_quality_profile(self, draft: ProfileDraft) -> Saved:
        """Create the profile of this name or change it to match ``draft``. The custom formats
        its scores name have to exist. Sends nothing when it matches already."""
        ...

    async def cap_quality_profile(self, profile_id: int, max_resolution: int) -> int:
        """The profile ``profile_id`` where it allows nothing above ``max_resolution``, else a
        copy of it that does not (made or brought up to date)."""
        ...

    async def rescan(self, title_id: int) -> None:
        """Read the folder of a film or series again."""
        ...

    async def set_file_quality(self, file_id: int, quality: Quality) -> None:
        """Change which quality the file of a film or episode counts as."""
        ...

    async def download_clients(self) -> list[ManagerDownloadClient]: ...

    # -------------------------------------------------------------------------- queue

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> Page[QueueItem]:
        """The queue, page by page. ``include_unknown``: also downloads the service cannot
        match to a title; they are stuck by definition."""
        ...

    async def remove_from_queue(
        self,
        queue_id: int,
        *,
        remove_from_client: bool,
        blocklist: bool,
        skip_redownload: bool,
        change_category: bool = False,
    ) -> None:
        """Take an entry out of the queue. Every switch has to be given, none has a default.

        ``remove_from_client``: also delete the download and its data in the client.
        ``blocklist``: never grab this release again. ``skip_redownload``: do not search for a
        replacement (without it the service searches again after a blocklisting).
        ``change_category``: instead of removing, move a torrent to the post-import category.
        """
        ...

    # ------------------------------------------------------------------------ history

    async def history(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        events: Sequence[HistoryEvent] = (),
        download_id: str | None = None,
    ) -> Page[HistoryRecord]:
        """The history, newest first. ``events``: only these. ``download_id``: one download."""
        ...

    async def history_since(
        self, since: datetime, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]:
        """Everything that happened at or after ``since``, in one answer."""
        ...

    async def mark_failed(self, grab_id: int) -> None:
        """Say that a download was no good although it was imported: its release goes on the
        blocklist, and the service looks for another one if it is set up to do so after a
        failed download. ``grab_id``: the entry ``GRABBED`` of the history. The entry of the
        import will not do: the service answers 200 and blocks nothing (Radarr 7.0)."""
        ...

    # ----------------------------------------------------------------------- commands

    async def search_missing(self) -> Command:
        """Search for everything that is monitored and missing."""
        ...

    async def search_cutoff_unmet(self) -> Command:
        """Search for better releases where the cutoff of the profile is not reached."""
        ...

    async def command(self, command_id: int) -> Command:
        """Where a command stands."""
        ...

    async def refresh_downloads(self) -> Command:
        """Look at the downloads in the clients again now and import what is finished, if
        nothing stands in the way (``RefreshMonitoredDownloads``, the refresh of the queue)."""
        ...

    # ----------------------------------------------------------------------- releases

    async def grab(
        self, guid: str, indexer_id: int, *, download_client_id: int | None = None
    ) -> None:
        """Send a hit of ``releases`` to a download client, also one the service rejected.

        The service forgets its hits after 30 minutes and then answers 404: search again.
        """
        ...

    # ------------------------------------------------------------------ manual import

    async def import_candidates(self, download_id: str) -> list[ImportCandidate]:
        """The files of a finished download and what the service takes them for."""
        ...

    async def manual_import(
        self, files: Sequence[ImportChoice], *, mode: ImportMode = ImportMode.AUTO
    ) -> Command:
        """Import files with the chosen mapping. Returns the command that does it."""
        ...

    # ---------------------------------------------------------------------- blocklist

    async def blocklist(self, *, page: int = 1, page_size: int = 50) -> Page[BlocklistEntry]:
        """The blocklist, newest first."""
        ...

    async def remove_from_blocklist(self, entry_ids: Sequence[int]) -> None: ...

    # ----------------------------------------------------------------------- webhooks

    async def webhooks(self) -> list[WebhookRegistration]:
        """The webhooks entered in the service, whoever entered them."""
        ...

    async def create_webhook(self, spec: WebhookSpec, *, test: bool = True) -> WebhookRegistration:
        """Enter a webhook. With ``test`` the service first sends a test event to the address
        and refuses the entry when nobody answers there."""
        ...

    async def delete_webhook(self, webhook_id: int) -> None: ...

    def parse_webhook(self, payload: Mapping[str, Any]) -> WebhookEvent:
        """Read the body of a webhook call of this kind of service. Needs no connection: the
        modules ``radarr`` and ``sonarr`` offer the same as a plain function."""
        ...


class MovieManager(MediaManager, Protocol):
    """Radarr."""

    async def movies(self) -> list[Movie]:
        """All films of the library. The API knows no pages for this."""
        ...

    async def movie(self, movie_id: int) -> Movie: ...

    async def movie_by_tmdb(self, tmdb_id: int) -> Movie | None:
        """The film in the library with this TMDB number, if there is one."""
        ...

    async def history_for_movie(
        self, movie_id: int, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]: ...

    async def missing(self, *, page: int = 1, page_size: int = 50) -> Page[Movie]:
        """Monitored films without a file."""
        ...

    async def cutoff_unmet(self, *, page: int = 1, page_size: int = 50) -> Page[Movie]:
        """Monitored films whose file is below the cutoff of their profile."""
        ...

    async def calendar(
        self, start: datetime, end: datetime, *, include_unmonitored: bool = False
    ) -> list[Movie]:
        """Films with a release (cinema, digital or physical) in the period."""
        ...

    async def search_movies(self, movie_ids: Sequence[int]) -> Command: ...

    async def releases(self, movie_id: int) -> list[Release]:
        """Interactive search: asks the indexers now, which can take a while."""
        ...

    async def grab(
        self,
        guid: str,
        indexer_id: int,
        *,
        download_client_id: int | None = None,
        movie_id: int | None = None,
    ) -> None:
        """``movie_id``: the film, for a hit Radarr could not match itself."""
        ...

    # ------------------------------------------------------------ adding and changing

    async def lookup(self, term: str) -> list[Movie]:
        """Films Radarr finds for a title, ``tmdb:<number>`` or ``imdb:<tt number>``. A hit
        with an ``id`` is in the library already."""
        ...

    async def add_movie(
        self,
        tmdb_id: int,
        *,
        quality_profile_id: int,
        root_folder_path: str,
        monitored: bool = True,
        minimum_availability: MovieStatus = MovieStatus.RELEASED,
        search: bool = False,
        tags: Sequence[int] = (),
    ) -> Movie:
        """Add a film to the library. ``search``: look for a release right away."""
        ...

    async def set_monitored(self, movie_ids: Sequence[int], *, monitored: bool) -> None: ...

    async def set_quality_profile(self, movie_ids: Sequence[int], profile_id: int) -> None:
        """Put these films on a quality profile."""
        ...

    async def delete_movie(
        self, movie_id: int, *, delete_files: bool, add_exclusion: bool = False
    ) -> None:
        """Take a film out of the library. ``delete_files`` has to be given: with it the
        folder of the film is deleted from disk. ``add_exclusion``: lists never add it again."""
        ...

    async def delete_movie_file(self, file_id: int) -> None:
        """Delete the file of a film from disk. The film stays in the library, without a file;
        while it is monitored, Radarr takes the next release it finds."""
        ...


class SeriesManager(MediaManager, Protocol):
    """Sonarr."""

    async def all_series(self) -> list[Series]:
        """All series of the library with the numbers per season, without episodes."""
        ...

    async def series(self, series_id: int) -> Series: ...

    async def series_by_tvdb(self, tvdb_id: int) -> Series | None:
        """The series in the library with this TVDB number, if there is one."""
        ...

    async def episodes(
        self, series_id: int, *, season_number: int | None = None, include_files: bool = False
    ) -> list[Episode]:
        """The episodes of one series or of one of its seasons."""
        ...

    async def episode_files(self, series_id: int) -> list[EpisodeFile]:
        """The files of a series on disk, each with its season."""
        ...

    async def history_for_series(
        self,
        series_id: int,
        *,
        season_number: int | None = None,
        event: HistoryEvent | None = None,
    ) -> list[HistoryRecord]: ...

    async def missing(self, *, page: int = 1, page_size: int = 50) -> Page[Episode]:
        """Monitored, aired episodes without a file, each with its series."""
        ...

    async def cutoff_unmet(self, *, page: int = 1, page_size: int = 50) -> Page[Episode]:
        """Monitored episodes whose file is below the cutoff, each with its series."""
        ...

    async def calendar(
        self, start: datetime, end: datetime, *, include_unmonitored: bool = False
    ) -> list[Episode]:
        """Episodes that air in the period, each with its series."""
        ...

    async def search_series(self, series_id: int) -> Command: ...

    async def search_season(self, series_id: int, season_number: int) -> Command: ...

    async def search_episodes(self, episode_ids: Sequence[int]) -> Command: ...

    async def releases(
        self,
        *,
        episode_id: int | None = None,
        series_id: int | None = None,
        season_number: int | None = None,
    ) -> list[Release]:
        """Interactive search for one episode (``episode_id``) or for a season
        (``series_id`` and ``season_number``). Asks the indexers now."""
        ...

    async def grab(
        self,
        guid: str,
        indexer_id: int,
        *,
        download_client_id: int | None = None,
        series_id: int | None = None,
        episode_id: int | None = None,
    ) -> None:
        """``series_id`` or ``episode_id``: for a hit Sonarr could not match itself."""
        ...

    # ------------------------------------------------------------ adding and changing

    async def lookup(self, term: str) -> list[Series]:
        """Series Sonarr finds for a title or ``tvdb:<number>``. A hit with an ``id`` is in
        the library already."""
        ...

    async def add_series(
        self,
        tvdb_id: int,
        *,
        quality_profile_id: int,
        root_folder_path: str,
        monitored: bool = True,
        monitor: SeriesMonitor = SeriesMonitor.ALL,
        series_type: SeriesType = SeriesType.STANDARD,
        season_folder: bool = True,
        search: bool = False,
        tags: Sequence[int] = (),
    ) -> Series:
        """Add a series to the library. ``monitor``: which episodes are monitored.
        ``search``: look for the missing episodes right away."""
        ...

    async def set_monitored(self, series_ids: Sequence[int], *, monitored: bool) -> None:
        """Monitor series or stop. The seasons and episodes keep their own switch."""
        ...

    async def set_quality_profile(self, series_ids: Sequence[int], profile_id: int) -> None:
        """Put these series on a quality profile."""
        ...

    async def set_episodes_monitored(
        self, episode_ids: Sequence[int], *, monitored: bool
    ) -> None: ...

    async def set_season_monitored(
        self, series_id: int, season_number: int, *, monitored: bool
    ) -> None:
        """Monitor one season with all its episodes, or stop."""
        ...

    async def delete_series(
        self, series_id: int, *, delete_files: bool, add_exclusion: bool = False
    ) -> None:
        """Take a series out of the library. ``delete_files`` has to be given: with it the
        folder of the series is deleted from disk. ``add_exclusion``: lists never add it again."""
        ...

    async def delete_episode_files(self, file_ids: Sequence[int]) -> None:
        """Delete these files from disk. The episodes stay in the library, without a file; to
        keep Sonarr from loading them again, stop monitoring them first."""
        ...
