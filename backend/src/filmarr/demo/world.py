"""A small, consistent world of films and series in different states (FP-24.1).

The same world answers as all eight services, so Filmarr runs without a single real one: for
tests, for pictures and for trying things out. It is built relative to the moment it starts and
moves on by itself for a few minutes, so that the sync has something to notice:

- "Poor Things" waits for approval. After 4 minutes it is approved and Radarr adds it.
- "Past Lives" is wanted. After 3 minutes Radarr grabs a release, which loads in qBittorrent.
- "Oppenheimer" loads in SABnzbd. After 6 minutes it is complete, after 7 imported, after 9 in
  Jellyfin with German subtitles missing, after 14 complete.
- Season 2 of "Severance" (episodes 5 to 10, one season pack) loads in SABnzbd. After 12
  minutes Sonarr imports it, after 13 the episodes are in Jellyfin.

Everything else stays as it is: a film and a season loading, a stuck import, a stalled torrent,
a failed download, a failed request, a series in parts, subtitles missing, an upcoming film,
and things Filmarr cannot match (a home video in Jellyfin, an old torrent no queue names, a
release Radarr could not match).

Seerr of the demo world also finds a few titles nobody has asked for yet. Requested (by the chat
agent or anybody else), each one goes its own way from the moment it is approved: it arrives,
its download fails, its import hangs, or nothing is ever found (``asked.py``).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from filmarr.integrations.base import ServiceKind
from filmarr.integrations.download_clients.base import (
    Download,
    DownloadProtocol,
    DownloadState,
    TorrentDetails,
    UsenetDetails,
)
from filmarr.integrations.managers.base import (
    DownloadProtocol as ManagerProtocol,
)
from filmarr.integrations.managers.base import (
    Episode,
    HistoryEvent,
    HistoryRecord,
    ManagerDownloadClient,
    MediaFile,
    Movie,
    MovieStatus,
    Quality,
    QueueItem,
    QueueStatus,
    Season,
    Series,
    SeriesStatus,
    StatusMessage,
    TrackedDownloadState,
    TrackedDownloadStatus,
)
from filmarr.integrations.mediaserver.base import MediaItem, MediaKind
from filmarr.integrations.portal.base import (
    MediaRequest,
    MediaStatus,
    PortalMedia,
    PortalUser,
    QualityState,
    RequestedSeason,
    RequestStatus,
    TitleKind,
)
from filmarr.integrations.subtitles.base import SubtitleLanguage, WantedEpisode, WantedMovie

from .asked import Stories, jellyfin_id

GB = 1024**3
PAST_LIVES_HASH = "c0ffee00d15ea5e0b1c2d3e4f5a6b7c8d9e0f1a2"
JELLYFIN_URL = "http://jellyfin.demo.invalid"

USERS = {
    1: PortalUser(
        id=1,
        display_name="Alex",
        email="alex@demo.invalid",
        jellyfin_username="alex",
        jellyfin_user_id=jellyfin_id("user:alex"),
        is_admin=True,
        can_request=True,
        auto_approve=True,
    ),
    2: PortalUser(
        id=2,
        display_name="Anna",
        email="anna@demo.invalid",
        jellyfin_username="anna",
        jellyfin_user_id=jellyfin_id("user:anna"),
        can_request=True,
    ),
    3: PortalUser(
        id=3,
        display_name="Ben",
        jellyfin_username="ben",
        jellyfin_user_id=jellyfin_id("user:ben"),
        can_request=True,
    ),
    4: PortalUser(id=4, display_name="Hermes", can_request=True, auto_approve=True),
}
"""Seerr's people. Alex, Anna and Ben sign in through Jellyfin (``watching.py`` has their
accounts), so FP-22 can suggest who belongs together."""

WEB_1080 = Quality(id=3, name="WEBDL-1080p", source="web", resolution=1080)
BLURAY_1080 = Quality(id=7, name="Bluray-1080p", source="bluray", resolution=1080)
BLURAY_2160 = Quality(id=19, name="Bluray-2160p", source="bluray", resolution=2160)
GERMAN = SubtitleLanguage(code="de", name="German", code3="ger")
ENGLISH_FORCED = SubtitleLanguage(code="en", name="English", code3="eng", forced=True)


SEERR_ONLY_NAMES: dict[tuple[TitleKind, int], tuple[str, int]] = {
    (TitleKind.MOVIE, 792307): ("Poor Things", 2023),
    (TitleKind.MOVIE, 929590): ("Civil War", 2024),
    (TitleKind.SERIES, 136315): ("The Bear", 2022),
    (TitleKind.SERIES, 70522): ("Babylon Berlin", 2017),
}
"""Titles only Seerr knows (requested, not in Radarr or Sonarr yet)."""


@dataclass(frozen=True)
class DemoMovie:
    radarr_id: int | None
    tmdb_id: int
    imdb_id: str
    title: str
    year: int
    has_file: bool = False
    quality: Quality | None = None
    size: int = 0
    in_jellyfin: bool = False
    monitored: bool = True
    status: MovieStatus = MovieStatus.RELEASED
    release: datetime | None = None
    """The digital release."""
    original_title: str | None = None
    cinema: datetime | None = None
    physical: datetime | None = None


@dataclass(frozen=True)
class DemoSeason:
    number: int
    episodes: int
    """Aired and monitored."""
    files: int
    total: int
    in_jellyfin: int
    monitored: bool = True
    next_airing: datetime | None = None


def episode_id(series_id: int, season: int, number: int) -> int:
    """The ID of an episode in the demo's Sonarr (and Bazarr)."""
    return series_id * 10_000 + season * 100 + number


@dataclass(frozen=True)
class DemoSeries:
    sonarr_id: int | None
    tvdb_id: int | None
    tmdb_id: int | None
    imdb_id: str | None
    title: str
    year: int
    seasons: tuple[DemoSeason, ...] = ()
    status: SeriesStatus = SeriesStatus.CONTINUING
    jellyfin_tmdb_only: bool = False
    """Jellyfin without the TVDB plugin: it knows the series only by TMDB."""
    last_aired: float = 7
    """Days before the start of the world when the last aired episode of its newest season
    aired. Older seasons aired a year earlier each."""


@dataclass
class DemoWorld:
    """The world at the time ``clock`` says. ``start`` is when it began to move."""

    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    start: datetime = field(default_factory=lambda: datetime.now(UTC))
    stories: Stories = field(init=False, repr=False)
    """What becomes of the titles somebody requests in the demo (``asked.py``)."""
    report_resolved: bool = field(default=False, init=False)
    report_answers: list[str] = field(default_factory=list, init=False)
    """What was answered to the one reported problem of the demo."""
    unblocked: set[tuple[bool, int]] = field(default_factory=set, init=False)
    """Entries that were taken off the blocklists: whether it was Sonarr's, and the ID there."""

    def __post_init__(self) -> None:
        self.stories = Stories(clock=lambda: self.now, users=USERS)

    @classmethod
    def at(cls, start: datetime, clock: Callable[[], datetime] | None = None) -> "DemoWorld":
        return cls(clock=clock or (lambda: start), start=start)

    # ------------------------------------------------------------------ the clock

    @property
    def now(self) -> datetime:
        return self.clock()

    def minutes(self) -> float:
        return (self.now - self.start).total_seconds() / 60

    def ago(self, **delta: float) -> datetime:
        return self.start - timedelta(**delta)

    def after(self, **delta: float) -> datetime:
        return self.start + timedelta(**delta)

    # ------------------------------------------------------------ what is scripted

    def poor_things_approved(self) -> bool:
        return self.minutes() >= 4

    def oppenheimer_progress(self) -> float:
        return min(0.87 + 0.13 * self.minutes() / 6, 1.0)

    def oppenheimer_imported(self) -> bool:
        return self.minutes() >= 7

    def oppenheimer_in_jellyfin(self) -> bool:
        return self.minutes() >= 9

    def oppenheimer_subtitles_missing(self) -> bool:
        return 9 <= self.minutes() < 14

    def past_lives_grabbed(self) -> bool:
        return self.minutes() >= 3

    def severance_progress(self) -> float:
        return min(0.35 + 0.65 * self.minutes() / 11, 1.0)

    def severance_imported(self) -> bool:
        return self.minutes() >= 12

    def severance_in_jellyfin(self) -> bool:
        return self.minutes() >= 13

    # -------------------------------------------------------------------- titles

    def movie_specs(self) -> list[DemoMovie]:
        imported = self.oppenheimer_imported()
        movies = [
            DemoMovie(1, 329865, "tt2543164", "Arrival", 2016, True, BLURAY_1080, 9 * GB, True),
            DemoMovie(
                2, 335984, "tt1856101", "Blade Runner 2049", 2017, True, BLURAY_2160, 52 * GB, True
            ),
            # Release days around the start for the calendar (FP-17), none in the 30 days after it.
            DemoMovie(3, 693134, "tt15239678", "Dune: Part Two", 2024, release=self.ago(days=3)),
            DemoMovie(
                4,
                872585,
                "tt15398776",
                "Oppenheimer",
                2023,
                has_file=imported,
                quality=BLURAY_1080 if imported else None,
                size=14 * GB if imported else 0,
                in_jellyfin=self.oppenheimer_in_jellyfin(),
                physical=self.ago(days=9),
            ),
            DemoMovie(
                6, 467244, "tt7160372", "The Zone of Interest", 2023, release=self.ago(days=15)
            ),
            DemoMovie(
                7,
                666277,
                "tt13238346",
                "Past Lives",
                2023,
                release=self.ago(days=12),
                physical=self.after(days=41),
            ),
            DemoMovie(8, 27205, "tt1375666", "Inception", 2010, True, BLURAY_1080, 11 * GB, True),
            DemoMovie(
                9,
                414906,
                "tt19850008",
                "The Batman Part II",
                2027,
                status=MovieStatus.ANNOUNCED,
                cinema=self.after(days=36),
                release=self.after(days=300),
            ),
            DemoMovie(
                11,
                976893,
                "tt27503384",
                "Perfect Days",
                2023,
                release=self.ago(days=6),
            ),
            DemoMovie(
                12,
                915935,
                "tt17009710",
                "Anatomy of a Fall",
                2023,
                original_title="Anatomie d'une chute",
            ),
        ]
        if self.poor_things_approved():
            movies.append(
                DemoMovie(
                    5,
                    792307,
                    "tt14230458",
                    "Poor Things",
                    2023,
                    cinema=self.ago(days=17),
                    release=self.after(days=45),
                )
            )
        return movies

    def series_specs(self) -> list[DemoSeries]:
        season_two = 10 if self.severance_imported() else 4
        in_jellyfin = 10 if self.severance_in_jellyfin() else 4
        return [
            DemoSeries(
                1,
                371980,
                95396,
                "tt11280740",
                "Severance",
                2022,
                (DemoSeason(1, 9, 9, 9, 9), DemoSeason(2, 10, season_two, 10, in_jellyfin)),
                last_aired=3,
            ),
            DemoSeries(
                2,
                334824,
                70523,
                "tt5753856",
                "Dark",
                2017,
                (
                    DemoSeason(1, 10, 10, 10, 10),
                    DemoSeason(2, 8, 8, 8, 8),
                    DemoSeason(3, 8, 8, 8, 8),
                ),
                status=SeriesStatus.ENDED,
                last_aired=2000,
            ),
            DemoSeries(
                3,
                392573,
                126308,
                "tt2788316",
                "Shōgun",
                2024,
                (DemoSeason(1, 10, 10, 10, 10),),
                last_aired=5,
            ),
            DemoSeries(
                5,
                360990,
                95480,
                "tt5875444",
                "Slow Horses",
                2022,
                (
                    DemoSeason(1, 6, 6, 6, 6),
                    DemoSeason(2, 6, 6, 6, 6),
                    DemoSeason(3, 6, 6, 6, 6),
                    DemoSeason(4, 6, 6, 6, 6),
                    DemoSeason(5, 0, 0, 6, 0, next_airing=self.after(days=5)),
                ),
                last_aired=320,
            ),
            # Sonarr knows it only by TVDB, Jellyfin only by TMDB: Seerr's request names both.
            DemoSeries(
                6,
                328634,
                None,
                None,
                "Babylon Berlin",
                2017,
                (DemoSeason(1, 8, 8, 8, 8), DemoSeason(2, 8, 8, 8, 8)),
                jellyfin_tmdb_only=True,
                last_aired=1,
            ),
        ]

    def movies(self) -> list[Movie]:
        found: list[Movie] = []
        for spec in self.movie_specs():
            file = (
                MediaFile(
                    id=spec.radarr_id or 0,
                    relative_path=f"{spec.title} ({spec.year}).mkv".replace(":", ""),
                    size_bytes=spec.size,
                    quality=spec.quality,
                    added_at=self.ago(days=20) if spec.radarr_id != 4 else self.after(minutes=7),
                )
                if spec.has_file
                else None
            )
            found.append(
                Movie(
                    id=spec.radarr_id,
                    tmdb_id=spec.tmdb_id,
                    imdb_id=spec.imdb_id,
                    title=spec.title,
                    original_title=spec.original_title,
                    year=spec.year,
                    monitored=spec.monitored,
                    status=spec.status,
                    is_available=spec.status is MovieStatus.RELEASED,
                    in_cinemas=spec.cinema,
                    digital_release=spec.release,
                    physical_release=spec.physical,
                    has_file=spec.has_file,
                    file=file,
                    size_on_disk_bytes=spec.size,
                    quality_profile_id=1,
                    path=f"/movies/{spec.title} ({spec.year})",
                    added_at=self.ago(days=30)
                    if spec.radarr_id not in (5,)
                    else self.after(minutes=4),
                )
            )
        return found

    def series(self) -> list[Series]:
        found: list[Series] = []
        for spec in self.series_specs():
            seasons = tuple(
                Season(
                    season_number=season.number,
                    monitored=season.monitored,
                    episode_file_count=season.files,
                    episode_count=season.episodes,
                    total_episode_count=season.total,
                    size_on_disk_bytes=season.files * 3 * GB,
                    next_airing=season.next_airing,
                )
                for season in spec.seasons
            )
            found.append(
                Series(
                    id=spec.sonarr_id,
                    tvdb_id=spec.tvdb_id,
                    tmdb_id=spec.tmdb_id,
                    imdb_id=spec.imdb_id,
                    title=spec.title,
                    title_slug=spec.title.lower().replace(" ", "-"),
                    year=spec.year,
                    status=spec.status,
                    monitored=True,
                    seasons=seasons,
                    episode_file_count=sum(season.files for season in spec.seasons),
                    episode_count=sum(season.episodes for season in spec.seasons),
                    total_episode_count=sum(season.total for season in spec.seasons),
                    size_on_disk_bytes=sum(season.files for season in spec.seasons) * 3 * GB,
                    next_airing=min(
                        (season.next_airing for season in spec.seasons if season.next_airing),
                        default=None,
                    ),
                    quality_profile_id=1,
                    path=f"/tv/{spec.title}",
                    added_at=self.ago(days=60),
                )
            )
        return found

    def episodes(self, series_id: int, season_number: int | None = None) -> list[Episode]:
        """The episodes of a series as Sonarr lists them: the first ones aired weekly and have
        their file (the newest season up to ``last_aired`` days before the start, each older
        season a year before the next), the rest air weekly from ``next_airing`` on (or have no
        date yet)."""
        spec = next((spec for spec in self.series_specs() if spec.sonarr_id == series_id), None)
        if spec is None:
            return []
        newest = max((season.number for season in spec.seasons if season.episodes), default=0)
        found: list[Episode] = []
        for season in spec.seasons:
            if season_number is not None and season.number != season_number:
                continue
            last = self.ago(days=spec.last_aired) - timedelta(weeks=52 * (newest - season.number))
            for number in range(1, season.total + 1):
                if number <= season.episodes:
                    aired: datetime | None = last - timedelta(weeks=season.episodes - number)
                elif season.next_airing is not None:
                    aired = season.next_airing + timedelta(weeks=number - season.episodes - 1)
                else:
                    aired = None
                found.append(
                    Episode(
                        id=episode_id(series_id, season.number, number),
                        series_id=series_id,
                        season_number=season.number,
                        episode_number=number,
                        title=f"Episode {number}",
                        air_date=aired.date() if aired else None,
                        air_date_utc=aired,
                        has_file=number <= season.files,
                        monitored=season.monitored,
                    )
                )
        return found

    # --------------------------------------------------------------------- queues

    def radarr_queue(self) -> list[QueueItem]:
        queue = [
            QueueItem(
                id=301,
                download_id="A3F5C2D19E7B44A0B1C2D3E4F5061728394A5B6C",
                title="Dune.Part.Two.2024.2160p.UHD.BluRay.x265-DEMO",
                movie_id=3,
                status=QueueStatus.DOWNLOADING,
                tracked_state=TrackedDownloadState.DOWNLOADING,
                tracked_status=TrackedDownloadStatus.OK,
                protocol=ManagerProtocol.TORRENT,
                download_client="qBittorrent",
                indexer="DemoTracker",
                quality=BLURAY_2160,
                size_bytes=58 * GB,
                size_left_bytes=int(58 * GB * 0.58),
                estimated_completion=self.after(minutes=95),
                added_at=self.ago(hours=2),
            ),
            QueueItem(
                id=306,
                download_id="0B9E7D11C2A34F5E6D7C8B9A0F1E2D3C4B5A6978",
                title="The.Zone.of.Interest.2023.1080p.BluRay.x264-DEMO",
                movie_id=6,
                status=QueueStatus.COMPLETED,
                tracked_state=TrackedDownloadState.IMPORT_BLOCKED,
                tracked_status=TrackedDownloadStatus.WARNING,
                status_messages=(
                    StatusMessage(
                        title="The.Zone.of.Interest.2023.1080p.BluRay.x264-DEMO",
                        messages=("No files found are eligible for import",),
                    ),
                ),
                protocol=ManagerProtocol.TORRENT,
                download_client="qBittorrent",
                indexer="DemoTracker",
                quality=BLURAY_1080,
                size_bytes=9 * GB,
                size_left_bytes=0,
                added_at=self.ago(hours=5),
            ),
            QueueItem(
                id=311,
                download_id="7C6B5A4938271605F4E3D2C1B0A9F8E7D6C5B4A3",
                title="Perfect.Days.2023.1080p.WEB-DL.DDP5.1-DEMO",
                movie_id=11,
                status=QueueStatus.DOWNLOADING,
                tracked_state=TrackedDownloadState.DOWNLOADING,
                tracked_status=TrackedDownloadStatus.OK,
                protocol=ManagerProtocol.TORRENT,
                download_client="qBittorrent",
                indexer="DemoTracker",
                quality=WEB_1080,
                size_bytes=6 * GB,
                size_left_bytes=int(6 * GB * 0.88),
                added_at=self.ago(hours=3),
            ),
            QueueItem(
                id=312,
                download_id="SABnzbd_nzo_anatomy",
                title="Anatomy.of.a.Fall.2023.1080p.BluRay.x264-DEMO",
                movie_id=12,
                status=QueueStatus.FAILED,
                tracked_state=TrackedDownloadState.FAILED_PENDING,
                tracked_status=TrackedDownloadStatus.ERROR,
                error_message="Unpacking failed, write error or disk is full?",
                protocol=ManagerProtocol.USENET,
                download_client="SABnzbd",
                indexer="DemoIndexer",
                quality=BLURAY_1080,
                size_bytes=10 * GB,
                size_left_bytes=0,
                added_at=self.ago(hours=1),
            ),
            QueueItem(
                id=399,
                download_id="SABnzbd_nzo_unknown",
                title="Some.Unknown.Film.2023.1080p.WEB.h264-DEMO",
                status=QueueStatus.COMPLETED,
                tracked_state=TrackedDownloadState.IMPORT_BLOCKED,
                tracked_status=TrackedDownloadStatus.WARNING,
                status_messages=(
                    StatusMessage(
                        title="Some.Unknown.Film.2023.1080p.WEB.h264-DEMO",
                        messages=("Unknown Movie",),
                    ),
                ),
                protocol=ManagerProtocol.USENET,
                download_client="SABnzbd",
                size_bytes=5 * GB,
                size_left_bytes=0,
                added_at=self.ago(days=1),
            ),
        ]
        if self.past_lives_grabbed():
            queue.append(
                QueueItem(
                    id=307,
                    download_id=PAST_LIVES_HASH.upper(),
                    title="Past.Lives.2023.1080p.WEB-DL.DDP5.1-DEMO",
                    movie_id=7,
                    status=QueueStatus.DOWNLOADING,
                    tracked_state=TrackedDownloadState.DOWNLOADING,
                    tracked_status=TrackedDownloadStatus.OK,
                    protocol=ManagerProtocol.TORRENT,
                    download_client="qBittorrent",
                    indexer="DemoTracker",
                    quality=WEB_1080,
                    size_bytes=7 * GB,
                    size_left_bytes=int(7 * GB * 0.95),
                    added_at=self.after(minutes=3),
                )
            )
        if not self.oppenheimer_imported():
            progress = self.oppenheimer_progress()
            complete = progress >= 1.0
            queue.append(
                QueueItem(
                    id=304,
                    download_id="SABnzbd_nzo_oppenheimer",
                    title="Oppenheimer.2023.1080p.BluRay.x264-DEMO",
                    movie_id=4,
                    status=QueueStatus.COMPLETED if complete else QueueStatus.DOWNLOADING,
                    tracked_state=TrackedDownloadState.IMPORT_PENDING
                    if complete
                    else TrackedDownloadState.DOWNLOADING,
                    tracked_status=TrackedDownloadStatus.OK,
                    protocol=ManagerProtocol.USENET,
                    download_client="SABnzbd",
                    indexer="DemoIndexer",
                    quality=BLURAY_1080,
                    size_bytes=14 * GB,
                    size_left_bytes=int(14 * GB * (1 - progress)),
                    estimated_completion=self.after(minutes=6),
                    added_at=self.ago(minutes=50),
                )
            )
        return queue

    def sonarr_queue(self) -> list[QueueItem]:
        if self.severance_imported():
            return []
        progress = self.severance_progress()
        return [
            QueueItem(
                id=500 + number,
                download_id="SABnzbd_nzo_severance_s02",
                title="Severance.S02.1080p.ATVP.WEB-DL.DDP5.1.H.264-DEMO",
                series_id=1,
                season_number=2,
                episode_id=1200 + number,
                episode=Episode(
                    id=1200 + number, series_id=1, season_number=2, episode_number=number
                ),
                status=QueueStatus.DOWNLOADING,
                tracked_state=TrackedDownloadState.DOWNLOADING,
                tracked_status=TrackedDownloadStatus.OK,
                protocol=ManagerProtocol.USENET,
                download_client="SABnzbd",
                indexer="DemoIndexer",
                quality=WEB_1080,
                size_bytes=24 * GB,
                size_left_bytes=int(24 * GB * (1 - progress)),
                estimated_completion=self.after(minutes=11),
                added_at=self.ago(minutes=40),
            )
            for number in range(5, 11)
        ]

    # -------------------------------------------------------------------- history

    def radarr_history(self) -> list[HistoryRecord]:
        records = [
            HistoryRecord(
                id=1001,
                event=HistoryEvent.GRABBED,
                date=self.ago(hours=2),
                movie_id=3,
                download_id="A3F5C2D19E7B44A0B1C2D3E4F5061728394A5B6C",
                source_title="Dune.Part.Two.2024.2160p.UHD.BluRay.x265-DEMO",
                quality=BLURAY_2160,
                indexer="DemoTracker",
                download_client="qBittorrent",
                protocol=ManagerProtocol.TORRENT,
                size_bytes=58 * GB,
            ),
            HistoryRecord(
                id=1002,
                event=HistoryEvent.GRABBED,
                date=self.ago(minutes=50),
                movie_id=4,
                download_id="SABnzbd_nzo_oppenheimer",
                source_title="Oppenheimer.2023.1080p.BluRay.x264-DEMO",
                quality=BLURAY_1080,
                indexer="DemoIndexer",
                download_client="SABnzbd",
                protocol=ManagerProtocol.USENET,
                size_bytes=14 * GB,
            ),
        ]
        if self.past_lives_grabbed():
            records.append(
                HistoryRecord(
                    id=1003,
                    event=HistoryEvent.GRABBED,
                    date=self.after(minutes=3),
                    movie_id=7,
                    download_id=PAST_LIVES_HASH.upper(),
                    source_title="Past.Lives.2023.1080p.WEB-DL.DDP5.1-DEMO",
                    quality=WEB_1080,
                    indexer="DemoTracker",
                    download_client="qBittorrent",
                    protocol=ManagerProtocol.TORRENT,
                    size_bytes=7 * GB,
                )
            )
        if self.oppenheimer_imported():
            records.append(
                HistoryRecord(
                    id=1010,
                    event=HistoryEvent.IMPORTED,
                    date=self.after(minutes=7),
                    movie_id=4,
                    download_id="SABnzbd_nzo_oppenheimer",
                    source_title="Oppenheimer.2023.1080p.BluRay.x264-DEMO",
                    quality=BLURAY_1080,
                    download_client="SABnzbd",
                    protocol=ManagerProtocol.USENET,
                )
            )
        return records

    def sonarr_history(self) -> list[HistoryRecord]:
        records = [
            HistoryRecord(
                id=2000 + number,
                event=HistoryEvent.GRABBED,
                date=self.ago(minutes=40),
                series_id=1,
                episode_id=1200 + number,
                episode=Episode(
                    id=1200 + number, series_id=1, season_number=2, episode_number=number
                ),
                download_id="SABnzbd_nzo_severance_s02",
                source_title="Severance.S02.1080p.ATVP.WEB-DL.DDP5.1.H.264-DEMO",
                quality=WEB_1080,
                indexer="DemoIndexer",
                download_client="SABnzbd",
                protocol=ManagerProtocol.USENET,
            )
            for number in range(5, 11)
        ]
        if self.severance_imported():
            # One entry per episode: the season pack is still one download.
            records += [
                HistoryRecord(
                    id=2100 + number,
                    event=HistoryEvent.IMPORTED,
                    date=self.after(minutes=12),
                    series_id=1,
                    episode_id=1200 + number,
                    episode=Episode(
                        id=1200 + number, series_id=1, season_number=2, episode_number=number
                    ),
                    download_id="SABnzbd_nzo_severance_s02",
                    source_title="Severance.S02.1080p.ATVP.WEB-DL.DDP5.1.H.264-DEMO",
                    quality=WEB_1080,
                    download_client="SABnzbd",
                    protocol=ManagerProtocol.USENET,
                )
                for number in range(5, 11)
            ]
        return records

    def download_clients(self, kind: ServiceKind) -> list[ManagerDownloadClient]:
        movies = kind is ServiceKind.RADARR
        return [
            ManagerDownloadClient(
                id=1,
                name="SABnzbd",
                implementation="Sabnzbd",
                kind=ServiceKind.SABNZBD,
                category="movies" if movies else "tv",
            ),
            ManagerDownloadClient(
                id=2,
                name="qBittorrent",
                implementation="QBittorrent",
                kind=ServiceKind.QBITTORRENT,
                category="radarr" if movies else "tv-sonarr",
            ),
        ]

    # ---------------------------------------------------------------------- Seerr

    def requests(self) -> list[MediaRequest]:
        def media(
            number: int,
            kind: TitleKind,
            tmdb: int,
            status: MediaStatus,
            *,
            tvdb: int | None = None,
            imdb: str | None = None,
            item: int | None = None,
        ) -> PortalMedia:
            return PortalMedia(
                id=number,
                kind=kind,
                tmdb_id=tmdb,
                tvdb_id=tvdb,
                imdb_id=imdb,
                standard=QualityState(status=status, server_id=0, server_item_id=item),
            )

        def request(
            number: int,
            kind: TitleKind,
            status: RequestStatus,
            portal: PortalMedia,
            by: int,
            created: datetime,
            *,
            decided: int | None = None,
            updated: datetime | None = None,
            seasons: tuple[int, ...] = (),
        ) -> MediaRequest:
            return MediaRequest(
                id=number,
                kind=kind,
                status=status,
                media=portal,
                seasons=tuple(
                    RequestedSeason(season_number=season, status=status) for season in seasons
                ),
                requested_by=USERS[by],
                decided_by=USERS[decided] if decided else None,
                created_at=created,
                updated_at=updated or created,
            )

        movie, series = TitleKind.MOVIE, TitleKind.SERIES
        poor_things = (
            request(
                5,
                movie,
                RequestStatus.APPROVED,
                media(5, movie, 792307, MediaStatus.PROCESSING, item=5),
                3,
                self.ago(minutes=20),
                decided=1,
                updated=self.after(minutes=4),
            )
            if self.poor_things_approved()
            else request(
                5,
                movie,
                RequestStatus.PENDING,
                media(5, movie, 792307, MediaStatus.PENDING),
                3,
                self.ago(minutes=20),
            )
        )
        oppenheimer_status = (
            MediaStatus.AVAILABLE if self.oppenheimer_in_jellyfin() else MediaStatus.PROCESSING
        )
        return [
            request(
                1,
                movie,
                RequestStatus.COMPLETED,
                media(1, movie, 329865, MediaStatus.AVAILABLE, item=1),
                2,
                self.ago(days=30),
                decided=1,
                updated=self.ago(days=29),
            ),
            request(
                3,
                movie,
                RequestStatus.APPROVED,
                media(3, movie, 693134, MediaStatus.PROCESSING, item=3),
                1,
                self.ago(hours=3),
                decided=1,
            ),
            request(
                4,
                movie,
                RequestStatus.APPROVED
                if oppenheimer_status is MediaStatus.PROCESSING
                else RequestStatus.COMPLETED,
                media(4, movie, 872585, oppenheimer_status, item=4),
                3,
                self.ago(hours=1),
                decided=1,
                updated=self.after(minutes=9)
                if self.oppenheimer_in_jellyfin()
                else self.ago(minutes=55),
            ),
            poor_things,
            request(
                7,
                movie,
                RequestStatus.APPROVED,
                media(7, movie, 666277, MediaStatus.PROCESSING, item=7),
                2,
                self.ago(days=2),
                decided=1,
            ),
            request(
                9,
                movie,
                RequestStatus.APPROVED,
                media(9, movie, 414906, MediaStatus.PROCESSING, item=9),
                1,
                self.ago(days=10),
                decided=1,
            ),
            request(
                10,
                movie,
                RequestStatus.FAILED,
                media(10, movie, 929590, MediaStatus.PENDING, imdb="tt17279496"),
                2,
                self.ago(hours=6),
                decided=1,
                updated=self.ago(hours=6),
            ),
            request(
                20,
                series,
                RequestStatus.COMPLETED if self.severance_in_jellyfin() else RequestStatus.APPROVED,
                media(
                    20,
                    series,
                    95396,
                    MediaStatus.AVAILABLE
                    if self.severance_in_jellyfin()
                    else MediaStatus.PARTIALLY_AVAILABLE,
                    tvdb=371980,
                    item=1,
                ),
                1,
                self.ago(hours=1),
                decided=1,
                updated=self.after(minutes=13) if self.severance_in_jellyfin() else None,
                seasons=(2,),
            ),
            request(
                21,
                series,
                RequestStatus.PENDING,
                media(21, series, 136315, MediaStatus.PENDING, tvdb=403245),
                2,
                self.ago(hours=4),
                seasons=(4,),
            ),
            request(
                22,
                series,
                RequestStatus.COMPLETED,
                media(22, series, 70522, MediaStatus.AVAILABLE, tvdb=328634, item=6),
                3,
                self.ago(days=50),
                decided=1,
                seasons=(1, 2),
            ),
        ]

    def seerr_name(self, kind: TitleKind, tmdb_id: int) -> tuple[str, int | None]:
        for spec in self.movie_specs():
            if kind is TitleKind.MOVIE and spec.tmdb_id == tmdb_id:
                return spec.title, spec.year
        for series in self.series_specs():
            if kind is TitleKind.SERIES and series.tmdb_id == tmdb_id:
                return series.title, series.year
        return SEERR_ONLY_NAMES.get((kind, tmdb_id), (f"Titel {tmdb_id}", None))

    # ------------------------------------------------------------------- Jellyfin

    def jellyfin_items(self) -> list[MediaItem]:
        items: list[MediaItem] = []
        for spec in self.movie_specs():
            if not spec.in_jellyfin:
                continue
            item_id = jellyfin_id(f"movie:{spec.tmdb_id}")
            added = self.after(minutes=9) if spec.radarr_id == 4 else self.ago(days=20)
            items.append(
                MediaItem(
                    id=item_id,
                    kind=MediaKind.MOVIE,
                    name=spec.title,
                    year=spec.year,
                    tmdb_id=spec.tmdb_id,
                    imdb_id=spec.imdb_id,
                    added_at=added,
                    url=f"{JELLYFIN_URL}/web/#/details?id={item_id}",
                )
            )
        items.append(
            MediaItem(
                id=jellyfin_id("home:sommerfest"),
                kind=MediaKind.MOVIE,
                name="Sommerfest 2019",
                year=2019,
                added_at=self.ago(days=200),
                url=f"{JELLYFIN_URL}/web/#/details?id={jellyfin_id('home:sommerfest')}",
            )
        )
        for series in self.series_specs():
            if not any(season.in_jellyfin for season in series.seasons):
                continue
            item_id = jellyfin_id(f"series:{series.tvdb_id}")
            items.append(
                MediaItem(
                    id=item_id,
                    kind=MediaKind.SERIES,
                    name=series.title,
                    year=series.year,
                    tmdb_id=70522 if series.jellyfin_tmdb_only else series.tmdb_id,
                    tvdb_id=None if series.jellyfin_tmdb_only else series.tvdb_id,
                    imdb_id=series.imdb_id,
                    added_at=self.ago(days=60),
                    url=f"{JELLYFIN_URL}/web/#/details?id={item_id}",
                )
            )
            for season in series.seasons:
                for number in range(1, season.in_jellyfin + 1):
                    items.append(
                        MediaItem(
                            id=jellyfin_id(f"episode:{series.tvdb_id}:{season.number}:{number}"),
                            kind=MediaKind.EPISODE,
                            name=f"Folge {number}",
                            series_id=item_id,
                            series_name=series.title,
                            season_number=season.number,
                            episode_number=number,
                            added_at=self._episode_added(series, season.number, number),
                        )
                    )
        return items

    def _episode_added(self, series: DemoSeries, season: int, episode: int) -> datetime:
        if series.sonarr_id == 1 and season == 2 and episode > 4:
            return self.after(minutes=13)  # the season pack of Severance
        return self.ago(days=60 - season - episode / 10)

    # --------------------------------------------------------------------- Bazarr

    def wanted_movies(self) -> list[WantedMovie]:
        wanted = [WantedMovie(radarr_id=2, title="Blade Runner 2049", missing=(GERMAN,))]
        if self.oppenheimer_subtitles_missing():
            wanted.append(WantedMovie(radarr_id=4, title="Oppenheimer", missing=(GERMAN,)))
        return wanted

    def wanted_episodes(self) -> list[WantedEpisode]:
        # Shōgun: the Japanese parts of four episodes lack English forced subtitles, two of
        # them German ones too (FP-16).
        return [
            WantedEpisode(
                sonarr_series_id=3,
                sonarr_episode_id=episode_id(3, 1, number),
                series_title="Shōgun",
                season=1,
                episode=number,
                episode_title=f"Episode {number}",
                missing=(GERMAN, ENGLISH_FORCED) if number in (3, 4) else (ENGLISH_FORCED,),
            )
            for number in (1, 2, 3, 4)
        ]

    # ----------------------------------------------------------- download clients

    def sabnzbd(self) -> list[Download]:
        progress = self.oppenheimer_progress()
        severance = self.severance_progress()
        downloads = [
            Download(
                download_id="SABnzbd_nzo_severance_s02",
                protocol=DownloadProtocol.USENET,
                name="Severance.S02.1080p.ATVP.WEB-DL.DDP5.1.H.264-DEMO",
                category="tv",
                state=DownloadState.COMPLETED if severance >= 1.0 else DownloadState.DOWNLOADING,
                client_state="Completed" if severance >= 1.0 else "Downloading",
                progress=severance,
                size_bytes=24 * GB,
                remaining_bytes=int(24 * GB * (1 - severance)),
                download_speed=None,
                eta=None if severance >= 1.0 else timedelta(minutes=11 - self.minutes()),
                added_at=self.ago(minutes=40),
                usenet=UsenetDetails(),
            ),
            Download(
                download_id="SABnzbd_nzo_anatomy",
                protocol=DownloadProtocol.USENET,
                name="Anatomy.of.a.Fall.2023.1080p.BluRay.x264-DEMO",
                category="movies",
                state=DownloadState.ERROR,
                client_state="Failed",
                progress=1.0,
                size_bytes=10 * GB,
                error="Unpacking failed, write error or disk is full?",
                added_at=self.ago(hours=1),
                usenet=UsenetDetails(can_retry=True),
            ),
            Download(
                download_id="SABnzbd_nzo_unknown",
                protocol=DownloadProtocol.USENET,
                name="Some.Unknown.Film.2023.1080p.WEB.h264-DEMO",
                category="movies",
                state=DownloadState.COMPLETED,
                client_state="Completed",
                progress=1.0,
                size_bytes=5 * GB,
                added_at=self.ago(days=1),
                usenet=UsenetDetails(),
            ),
            Download(
                download_id="SABnzbd_nzo_audiobook",
                protocol=DownloadProtocol.USENET,
                name="Some.Audiobook.2024.M4B",
                category="audiobooks",
                state=DownloadState.DOWNLOADING,
                client_state="Downloading",
                progress=0.5,
                size_bytes=GB,
                usenet=UsenetDetails(),
            ),
            Download(
                download_id="SABnzbd_nzo_oppenheimer",
                protocol=DownloadProtocol.USENET,
                name="Oppenheimer.2023.1080p.BluRay.x264-DEMO",
                category="movies",
                state=DownloadState.COMPLETED if progress >= 1.0 else DownloadState.DOWNLOADING,
                client_state="Completed" if progress >= 1.0 else "Downloading",
                progress=progress,
                size_bytes=14 * GB,
                remaining_bytes=int(14 * GB * (1 - progress)),
                added_at=self.ago(minutes=50),
                usenet=UsenetDetails(),
            ),
        ]
        return downloads

    def torrent_files(self, torrent: Download) -> list[str]:
        """The files of a torrent: one video file named like it."""
        return [f"{torrent.name}/{torrent.name}.mkv"]

    def qbittorrent(self) -> list[Download]:
        downloads = [
            Download(
                download_id="a3f5c2d19e7b44a0b1c2d3e4f5061728394a5b6c",
                protocol=DownloadProtocol.TORRENT,
                name="Dune.Part.Two.2024.2160p.UHD.BluRay.x265-DEMO",
                category="radarr",
                state=DownloadState.DOWNLOADING,
                client_state="downloading",
                progress=0.42,
                size_bytes=58 * GB,
                remaining_bytes=int(58 * GB * 0.58),
                download_speed=12 * 1024**2,
                eta=timedelta(minutes=95),
                added_at=self.ago(hours=2),
                torrent=TorrentDetails(seeders=14, seeders_total=88, leechers=3, availability=14.2),
            ),
            Download(
                download_id="0b9e7d11c2a34f5e6d7c8b9a0f1e2d3c4b5a6978",
                protocol=DownloadProtocol.TORRENT,
                name="The.Zone.of.Interest.2023.1080p.BluRay.x264-DEMO",
                category="radarr",
                state=DownloadState.SEEDING,
                client_state="uploading",
                progress=1.0,
                size_bytes=9 * GB,
                remaining_bytes=0,
                added_at=self.ago(hours=5),
                completed_at=self.ago(hours=4),
                torrent=TorrentDetails(ratio=0.8, seeders=20),
            ),
            Download(
                download_id="7c6b5a4938271605f4e3d2c1b0a9f8e7d6c5b4a3",
                protocol=DownloadProtocol.TORRENT,
                name="Perfect.Days.2023.1080p.WEB-DL.DDP5.1-DEMO",
                category="radarr",
                state=DownloadState.STALLED,
                client_state="stalledDL",
                progress=0.12,
                size_bytes=6 * GB,
                remaining_bytes=int(6 * GB * 0.88),
                download_speed=0,
                added_at=self.ago(hours=3),
                torrent=TorrentDetails(seeders=0, seeders_total=0, availability=0.4),
            ),
            Download(
                download_id="1f2e3d4c5b6a79881726354a5b6c7d8e9f0a1b2c",
                protocol=DownloadProtocol.TORRENT,
                name="Some.Old.Film.2019.1080p.BluRay.x264-DEMO",
                category="radarr",
                state=DownloadState.SEEDING,
                client_state="uploading",
                progress=1.0,
                size_bytes=8 * GB,
                remaining_bytes=0,
                added_at=self.ago(days=90),
                completed_at=self.ago(days=90),
                torrent=TorrentDetails(ratio=3.1),
            ),
            Download(
                download_id="9a8b7c6d5e4f30211203f4e5d6c7b8a9f0e1d2c3",
                protocol=DownloadProtocol.TORRENT,
                name="Some.Album.2024.FLAC",
                category="music",
                state=DownloadState.SEEDING,
                client_state="uploading",
                progress=1.0,
                size_bytes=GB // 2,
                torrent=TorrentDetails(ratio=1.2),
            ),
        ]
        if self.past_lives_grabbed():
            downloads.append(
                Download(
                    download_id=PAST_LIVES_HASH,
                    protocol=DownloadProtocol.TORRENT,
                    name="Past.Lives.2023.1080p.WEB-DL.DDP5.1-DEMO",
                    category="radarr",
                    state=DownloadState.DOWNLOADING,
                    client_state="downloading",
                    progress=0.05,
                    size_bytes=7 * GB,
                    remaining_bytes=int(7 * GB * 0.95),
                    download_speed=8 * 1024**2,
                    eta=timedelta(minutes=14),
                    added_at=self.after(minutes=3),
                    torrent=TorrentDetails(seeders=31, seeders_total=140, leechers=2),
                )
            )
        return downloads
