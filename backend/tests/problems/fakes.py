"""Radarr, Sonarr, Bazarr, Jellyfin and Prowlarr as plain objects for the actions and the
detection that asks the services: they remember what they were asked to do."""

from collections.abc import AsyncIterator, Collection, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

from pydantic import SecretStr

from filmarr.core.connections.state import CheckOutcome
from filmarr.db.models.connections import ConnectionState
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.download_clients.base import DownloadClient, UsenetClient
from filmarr.integrations.indexers.base import IndexerInfo, IndexerManager, IndexerTestResult
from filmarr.integrations.managers.base import (
    BlocklistEntry,
    Command,
    CommandStatus,
    DiskSpace,
    Episode,
    EpisodeFile,
    HealthMessage,
    HistoryEvent,
    HistoryRecord,
    ImportCandidate,
    ImportChoice,
    ImportMode,
    Movie,
    MovieManager,
    Page,
    QueueItem,
    Release,
    RootFolder,
    Series,
    SeriesManager,
)
from filmarr.integrations.mediaserver.base import LibraryScan, MediaServer, ScanResult
from filmarr.integrations.portal.base import PortalNotFoundError, RequestPortal
from filmarr.integrations.subtitles.base import HealthIssue, SubtitleCandidate, SubtitleManager

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def command(name: str) -> Command:
    return Command(id=1, name=name, status=CommandStatus.QUEUED)


@dataclass
class FakeManager:
    """Radarr or Sonarr."""

    name: str = "Radarr"
    entries: list[QueueItem] = field(default_factory=list)
    hits: list[Release] = field(default_factory=list)
    candidates: list[ImportCandidate] = field(default_factory=list)
    health_messages: list[HealthMessage] = field(default_factory=list)
    folders: list[RootFolder] = field(default_factory=list)
    disks: list[DiskSpace] = field(default_factory=list)
    grab_error: Exception | None = None
    films: dict[int, Movie] = field(default_factory=dict)
    shows: dict[int, Series] = field(default_factory=dict)
    files: list[EpisodeFile] = field(default_factory=list)
    listed_episodes: list[Episode] = field(default_factory=list)
    past: list[HistoryRecord] = field(default_factory=list)
    blocked: list[BlocklistEntry] = field(default_factory=list)
    calls: list[tuple[str, Any]] = field(default_factory=list)
    refuse: set[str] = field(default_factory=set)
    """Calls that answer HTTP 400."""

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> Page[QueueItem]:
        return Page(
            items=tuple(self.entries), page=page, page_size=page_size, total=len(self.entries)
        )

    async def remove_from_queue(
        self,
        queue_id: int,
        *,
        remove_from_client: bool,
        blocklist: bool,
        skip_redownload: bool,
        change_category: bool = False,
    ) -> None:
        self.calls.append(("remove", (queue_id, remove_from_client, blocklist, skip_redownload)))
        gone = next(entry for entry in self.entries if entry.id == queue_id)
        self.entries = [e for e in self.entries if e.download_id != gone.download_id]

    async def releases(
        self,
        movie_id: int | None = None,
        *,
        episode_id: int | None = None,
        series_id: int | None = None,
        season_number: int | None = None,
    ) -> list[Release]:
        self.calls.append(("releases", (movie_id, series_id, season_number)))
        return list(self.hits)

    async def grab(
        self,
        guid: str,
        indexer_id: int,
        *,
        download_client_id: int | None = None,
        movie_id: int | None = None,
        series_id: int | None = None,
        episode_id: int | None = None,
    ) -> None:
        if self.grab_error is not None:
            raise self.grab_error
        self.calls.append(("grab", (guid, indexer_id, movie_id, series_id)))

    async def import_candidates(self, download_id: str) -> list[ImportCandidate]:
        self.calls.append(("candidates", download_id))
        return list(self.candidates)

    async def manual_import(
        self, files: Sequence[ImportChoice], *, mode: ImportMode = ImportMode.AUTO
    ) -> Command:
        self.calls.append(("import", list(files)))
        return command("ManualImport")

    async def refresh_downloads(self) -> Command:
        self.calls.append(("refresh", None))
        return command("RefreshMonitoredDownloads")

    async def history_for_movie(
        self, movie_id: int, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]:
        return [record for record in self.past if record.movie_id == movie_id]

    async def history_for_series(
        self,
        series_id: int,
        *,
        season_number: int | None = None,
        event: HistoryEvent | None = None,
    ) -> list[HistoryRecord]:
        return [record for record in self.past if record.series_id == series_id]

    async def mark_failed(self, grab_id: int) -> None:
        self._refused("mark_failed")
        self.calls.append(("mark_failed", grab_id))

    async def blocklist(self, *, page: int = 1, page_size: int = 50) -> Page[BlocklistEntry]:
        self._refused("blocklist")
        self.calls.append(("blocklist", (page, page_size)))
        start = (page - 1) * page_size
        return Page(
            items=tuple(self.blocked[start : start + page_size]),
            page=page,
            page_size=page_size,
            total=len(self.blocked),
        )

    async def remove_from_blocklist(self, entry_ids: Sequence[int]) -> None:
        self.calls.append(("remove_from_blocklist", list(entry_ids)))
        self.blocked = [entry for entry in self.blocked if entry.id not in entry_ids]

    async def delete_movie_file(self, file_id: int) -> None:
        self._refused("delete_movie_file")
        self.calls.append(("delete_movie_file", file_id))

    async def search_episodes(self, episode_ids: Sequence[int]) -> Command:
        self._refused("search_episodes")
        self.calls.append(("search_episodes", list(episode_ids)))
        return command("EpisodeSearch")

    async def search_movies(self, movie_ids: Sequence[int]) -> Command:
        self.calls.append(("search_movies", list(movie_ids)))
        return command("MoviesSearch")

    async def search_season(self, series_id: int, season_number: int) -> Command:
        self.calls.append(("search_season", (series_id, season_number)))
        return command("SeasonSearch")

    async def search_series(self, series_id: int) -> Command:
        self.calls.append(("search_series", series_id))
        return command("SeriesSearch")

    async def health(self) -> list[HealthMessage]:
        return list(self.health_messages)

    async def root_folders(self) -> list[RootFolder]:
        return list(self.folders)

    async def movie(self, movie_id: int) -> Movie:
        if movie_id not in self.films:
            raise IntegrationResponseError("Radarr: not found (HTTP 404)", status_code=404)
        return self.films[movie_id]

    async def series(self, series_id: int) -> Series:
        if series_id not in self.shows:
            raise IntegrationResponseError("Sonarr: not found (HTTP 404)", status_code=404)
        return self.shows[series_id]

    async def delete_movie(
        self, movie_id: int, *, delete_files: bool, add_exclusion: bool = False
    ) -> None:
        self.calls.append(("delete_movie", (movie_id, delete_files, add_exclusion)))
        self.films.pop(movie_id, None)

    async def delete_series(
        self, series_id: int, *, delete_files: bool, add_exclusion: bool = False
    ) -> None:
        self.calls.append(("delete_series", (series_id, delete_files, add_exclusion)))
        self.shows.pop(series_id, None)

    async def episodes(
        self, series_id: int, *, season_number: int | None = None, include_files: bool = False
    ) -> list[Episode]:
        return [episode for episode in self.listed_episodes if episode.series_id == series_id]

    async def episode_files(self, series_id: int) -> list[EpisodeFile]:
        return [file for file in self.files if file.series_id == series_id]

    async def set_season_monitored(
        self, series_id: int, season_number: int, *, monitored: bool
    ) -> None:
        self._refused("set_season_monitored")
        self.calls.append(("set_season_monitored", (series_id, season_number, monitored)))

    async def delete_episode_files(self, file_ids: Sequence[int]) -> None:
        self._refused("delete_episode_files")
        self.calls.append(("delete_episode_files", list(file_ids)))
        self.files = [file for file in self.files if file.id not in file_ids]

    def _refused(self, call: str) -> None:
        if call in self.refuse:
            raise IntegrationResponseError(f"{self.name}: refused (HTTP 400)", status_code=400)

    async def disk_space(self) -> list[DiskSpace]:
        return list(self.disks)

    def made(self, call: str) -> list[Any]:
        return [args for name, args in self.calls if name == call]


@dataclass
class FakeBazarr:
    found: list[SubtitleCandidate] = field(default_factory=list)
    issues: list[HealthIssue] = field(default_factory=list)
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def search_movie(self, radarr_id: int, *, language: object = None) -> None:
        self.calls.append(("search_movie", radarr_id))

    async def search_series(self, sonarr_series_id: int) -> None:
        self.calls.append(("search_series", sonarr_series_id))

    async def find_movie_subtitles(self, radarr_id: int) -> tuple[SubtitleCandidate, ...]:
        return tuple(self.found)

    async def download_movie_subtitle(self, radarr_id: int, candidate: SubtitleCandidate) -> None:
        self.calls.append(("download", (radarr_id, candidate.handle)))

    async def health(self) -> tuple[HealthIssue, ...]:
        return tuple(self.issues)


@dataclass
class FakeJellyfin:
    """``state`` is what Jellyfin says about its scan; ``scan`` only sets it running."""

    scans: int = 0
    state: LibraryScan = field(default_factory=lambda: LibraryScan(running=False))
    silent: bool = False
    """It starts scans, but does not tell how they are doing."""

    async def scan(self, library_id: str | None = None) -> None:
        self.scans += 1
        self.state = self.state.model_copy(update={"running": True, "progress": 0.0})

    async def scan_state(self) -> LibraryScan:
        if self.silent:
            raise IntegrationResponseError("Jellyfin: no library scan among its tasks")
        return self.state

    def finish(self, at: datetime, result: ScanResult = ScanResult.COMPLETED) -> None:
        self.state = LibraryScan(running=False, finished_at=at, result=result)


@dataclass
class FakeProwlarr:
    listed: list[IndexerInfo] = field(default_factory=list)
    health_messages: list[HealthMessage] = field(default_factory=list)
    tested: list[int] = field(default_factory=list)
    passes: bool = True

    async def indexers(self) -> list[IndexerInfo]:
        return list(self.listed)

    async def health(self) -> list[HealthMessage]:
        return list(self.health_messages)

    async def test_indexer(self, indexer_id: int) -> IndexerTestResult | None:
        self.tested.append(indexer_id)
        if not any(indexer.id == indexer_id for indexer in self.listed):
            return None
        return IndexerTestResult(
            indexer_id=indexer_id,
            ok=self.passes,
            messages=() if self.passes else ("Unable to connect to indexer",),
        )


@dataclass
class FakeClient:
    """SABnzbd or qBittorrent, for stopping and starting every download at once."""

    loading: int = 2
    paused: int = 0
    error: Exception | None = None
    calls: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    async def pause_all(self, *, categories: Collection[str]) -> int:
        self.calls.append(("pause_all", tuple(categories)))
        if self.error is not None:
            raise self.error
        count, self.loading, self.paused = self.loading, 0, self.paused + self.loading
        return count

    async def resume_all(self, *, categories: Collection[str]) -> int:
        self.calls.append(("resume_all", tuple(categories)))
        if self.error is not None:
            raise self.error
        count, self.paused, self.loading = self.paused, 0, self.loading + self.paused
        return count


@dataclass
class FakePortal:
    """Seerr, for the reported problems. Deciding requests is tested against ``FakeSeerr``."""

    calls: list[tuple[str, Any]] = field(default_factory=list)
    gone: bool = False

    async def resolve_issue(self, issue_id: int, *, acting_user_id: int | None = None) -> None:
        self._there()
        self.calls.append(("resolve_issue", issue_id))

    async def comment_issue(
        self, issue_id: int, message: str, *, acting_user_id: int | None = None
    ) -> None:
        self._there()
        self.calls.append(("comment_issue", (issue_id, message)))

    def _there(self) -> None:
        if self.gone:
            raise PortalNotFoundError("Seerr: no such issue", status_code=404)


def config(kind: ServiceKind, connection_id: int = 1) -> ConnectionConfig:
    return ConnectionConfig(
        id=connection_id,
        kind=kind,
        name=kind.value.capitalize(),
        base_url=f"http://{kind.value}",
        api_key=SecretStr("not-a-real-key"),
    )


@dataclass
class FakeServices:
    """What ``Connections`` is to the actions."""

    radarr_fake: FakeManager = field(default_factory=FakeManager)
    sonarr_fake: FakeManager = field(default_factory=lambda: FakeManager(name="Sonarr"))
    bazarr_fake: FakeBazarr = field(default_factory=FakeBazarr)
    jellyfin_fake: FakeJellyfin = field(default_factory=FakeJellyfin)
    prowlarr_fake: FakeProwlarr = field(default_factory=FakeProwlarr)
    seerr_fake: FakePortal = field(default_factory=FakePortal)
    sabnzbd_switch: FakeClient = field(default_factory=FakeClient)
    qbittorrent_switch: FakeClient = field(default_factory=FakeClient)
    missing: set[ServiceKind] = field(default_factory=set)
    ids: dict[ServiceKind, int] = field(default_factory=dict)
    """The connection IDs, where the test stored connections; else 1."""
    checks: list[int] = field(default_factory=list)
    check_state: ConnectionState = ConnectionState.OK

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        return None if kind in self.missing else config(kind, self.ids.get(kind, 1))

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[Any]:
        fakes: dict[ServiceKind, Any] = {
            ServiceKind.RADARR: self.radarr_fake,
            ServiceKind.SONARR: self.sonarr_fake,
            ServiceKind.BAZARR: self.bazarr_fake,
            ServiceKind.PROWLARR: self.prowlarr_fake,
        }
        return _yield(fakes[config.kind])

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]:
        return _yield(cast(MovieManager, self.radarr_fake))

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]:
        return _yield(cast(SeriesManager, self.sonarr_fake))

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]:
        return _yield(cast(RequestPortal, self.seerr_fake))

    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]:
        return _yield(cast(MediaServer, self.jellyfin_fake))

    def bazarr(self) -> AbstractAsyncContextManager[SubtitleManager]:
        return _yield(cast(SubtitleManager, self.bazarr_fake))

    def prowlarr(self) -> AbstractAsyncContextManager[IndexerManager]:
        return _yield(cast(IndexerManager, self.prowlarr_fake))

    def sabnzbd(self) -> AbstractAsyncContextManager[UsenetClient]:
        return _yield(cast(UsenetClient, self.sabnzbd_switch))

    def qbittorrent(self) -> AbstractAsyncContextManager[DownloadClient]:
        return _yield(cast(DownloadClient, self.qbittorrent_switch))

    async def check_now(self, connection_id: int) -> tuple[ServiceStatus, CheckOutcome]:
        self.checks.append(connection_id)
        outcome = CheckOutcome(
            self.check_state, "" if self.check_state is ConnectionState.OK else "refused"
        )
        return ServiceStatus(ok=outcome.ok, message=outcome.message), outcome


@asynccontextmanager
async def _yield[T](value: T) -> AsyncIterator[T]:
    yield value
