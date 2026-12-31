"""Radarr, Sonarr, Tdarr, qBittorrent and Jellyfin as plain objects for the converting: they
keep a small world and note what they were asked to change."""

from collections.abc import AsyncIterator, Collection, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.download_clients.base import (
    Download,
    DownloadClient,
    DownloadProtocol,
    DownloadState,
    TorrentDetails,
)
from filmarr.integrations.managers.base import (
    Episode,
    EpisodeFile,
    HistoryEvent,
    HistoryRecord,
    MediaFile,
    Movie,
    MovieManager,
    Page,
    Quality,
    QueueItem,
    RootFolder,
    Series,
    SeriesManager,
)
from filmarr.integrations.mediaserver.base import LibraryScan, MediaServer
from filmarr.integrations.transcoder.base import (
    ConvertOptions,
    FileProgress,
    FileState,
    MediaSummary,
    Transcoder,
    TranscoderSetup,
)

GIB = 1024**3
REMUX_4K = Quality(id=31, name="Remux-2160p", source="bluray", resolution=2160, modifier="remux")
WEB_1080 = Quality(id=3, name="WEBDL-1080p", source="webdl", resolution=1080)
HASH = "A" * 40


def media_file(
    file_id: int,
    path: str,
    *,
    size: int = 60 * GIB,
    uhd: bool = True,
    seconds: int | None = None,
) -> MediaFile:
    return MediaFile(
        id=file_id,
        path=path,
        size_bytes=size,
        duration_seconds=seconds,
        quality=REMUX_4K if uhd else WEB_1080,
        resolution="3840x2160" if uhd else "1920x1080",
        added_at=datetime(2026, 12, 1, tzinfo=UTC),
    )


def movie(movie_id: int = 1, *, uhd: bool = True, title: str = "Dune") -> Movie:
    path = f"/data/movies/{title}/{title}.mkv"
    return Movie(
        id=movie_id,
        title=title,
        monitored=True,
        has_file=True,
        quality_profile_id=5,
        path=f"/data/movies/{title}",
        root_folder_path="/data/movies",
        file=media_file(movie_id * 10, path, uhd=uhd),
    )


def large_film(movie_id: int = 1, *, title: str = "Dune") -> Movie:
    """A 1080p film of two hours and 24 GB: 12 GB an hour."""
    film = movie(movie_id, uhd=False, title=title)
    assert film.file is not None
    file = film.file.model_copy(update={"size_bytes": 24 * GIB, "duration_seconds": 7200})
    return film.model_copy(update={"file": file})


def summary(width: int = 3840, height: int = 1600, size: int = 60 * GIB, **values: Any) -> Any:
    fields: dict[str, Any] = {
        "path": "/data/movies/Dune/Dune.mkv",
        "size_bytes": size,
        "duration": 9000.0,
        "width": width,
        "height": height,
        "video_codec": "hevc",
        "color_transfer": "smpte2084",
        "audio_tracks": 2,
        "container": "mkv",
    }
    return MediaSummary(**(fields | values))


def converted(**values: Any) -> FileProgress:
    """A result Tdarr has ready: 1080p H.264, much smaller."""
    output: dict[str, Any] = {
        "width": 1920,
        "height": 800,
        "size": 8 * GIB,
        "video_codec": "h264",
        "color_transfer": "bt709",
    }
    return FileProgress(
        state=FileState.READY,
        original=summary(),
        output=summary(**(output | values)),
        encoder="h264_qsv",
    )


@dataclass
class FakeRadarr:
    films: dict[int, Movie] = field(default_factory=dict)
    imports: list[HistoryRecord] = field(default_factory=list)
    queued: list[QueueItem] = field(default_factory=list)
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def movies(self) -> list[Movie]:
        return list(self.films.values())

    async def movie(self, movie_id: int) -> Movie:
        return self.films[movie_id]

    async def history_for_movie(
        self, movie_id: int, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]:
        return [record for record in self.imports if record.movie_id == movie_id]

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> Page[QueueItem]:
        return Page(items=tuple(self.queued), page=1, page_size=page_size, total=len(self.queued))

    async def root_folders(self) -> list[RootFolder]:
        return [RootFolder(id=1, path="/data/movies", accessible=True)]

    async def cap_quality_profile(self, profile_id: int, max_resolution: int) -> int:
        self.calls.append(("cap", (profile_id, max_resolution)))
        return 99

    async def set_quality_profile(self, ids: Sequence[int], profile_id: int) -> None:
        self.calls.append(("profile", (list(ids), profile_id)))
        for movie_id in ids:
            self.films[movie_id] = self.films[movie_id].model_copy(
                update={"quality_profile_id": profile_id}
            )

    async def rescan(self, title_id: int) -> None:
        self.calls.append(("rescan", title_id))

    async def set_file_quality(self, file_id: int, quality: Quality) -> None:
        self.calls.append(("quality", (file_id, quality.name)))

    async def set_monitored(self, ids: Sequence[int], *, monitored: bool) -> None:
        self.calls.append(("monitored", (list(ids), monitored)))

    def replace_file(self, movie_id: int, *, size: int = 8 * GIB, monitored: bool = False) -> None:
        """What a rescan finds after the replacement: a new record with another quality, and
        (with "unmonitor deleted films") the film no longer monitored."""
        film = self.films[movie_id]
        assert film.file is not None
        new = film.file.model_copy(
            update={"id": film.file.id + 1, "size_bytes": size, "quality": WEB_1080}
        )
        self.films[movie_id] = film.model_copy(update={"file": new, "monitored": monitored})

    def done(self, name: str) -> list[Any]:
        return [value for call, value in self.calls if call == name]


@dataclass
class FakeSonarr:
    shows: dict[int, Series] = field(default_factory=dict)
    files: dict[int, list[EpisodeFile]] = field(default_factory=dict)
    numbers: dict[int, list[Episode]] = field(default_factory=dict)
    imports: list[HistoryRecord] = field(default_factory=list)
    queued: list[QueueItem] = field(default_factory=list)
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def all_series(self) -> list[Series]:
        return list(self.shows.values())

    async def series(self, series_id: int) -> Series:
        return self.shows[series_id]

    async def episode_files(self, series_id: int) -> list[EpisodeFile]:
        return self.files.get(series_id, [])

    async def episodes(
        self, series_id: int, *, season_number: int | None = None, include_files: bool = False
    ) -> list[Episode]:
        by_id = {file.id: file for file in self.files.get(series_id, [])}
        found = []
        for episode in self.numbers.get(series_id, []):
            file_id = episode.tvdb_id  # the fake keeps the file of an episode here
            found.append(episode.model_copy(update={"file": by_id.get(file_id or 0)}))
        return found

    async def history_for_series(
        self,
        series_id: int,
        *,
        season_number: int | None = None,
        event: HistoryEvent | None = None,
    ) -> list[HistoryRecord]:
        return [record for record in self.imports if record.series_id == series_id]

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> Page[QueueItem]:
        return Page(items=tuple(self.queued), page=1, page_size=page_size, total=len(self.queued))

    async def root_folders(self) -> list[RootFolder]:
        return [RootFolder(id=2, path="/data/tv", accessible=True)]

    async def cap_quality_profile(self, profile_id: int, max_resolution: int) -> int:
        self.calls.append(("cap", (profile_id, max_resolution)))
        return profile_id

    async def set_quality_profile(self, ids: Sequence[int], profile_id: int) -> None:
        self.calls.append(("profile", (list(ids), profile_id)))

    async def rescan(self, title_id: int) -> None:
        self.calls.append(("rescan", title_id))

    async def set_file_quality(self, file_id: int, quality: Quality) -> None:
        self.calls.append(("quality", (file_id, quality.name)))

    async def set_episodes_monitored(self, episode_ids: Sequence[int], *, monitored: bool) -> None:
        self.calls.append(("episodes", (list(episode_ids), monitored)))


@dataclass
class FakeTdarr:
    """A Tdarr that converts nothing by itself: the test says how far a file is."""

    files: dict[str, FileProgress] = field(default_factory=dict)
    queued: list[tuple[str, str]] = field(default_factory=list)
    accepted: list[str] = field(default_factory=list)
    discarded: list[str] = field(default_factory=list)
    prepared: list[tuple[list[str], ConvertOptions, str]] = field(default_factory=list)
    auto_accept: bool = False
    paused: bool = False

    async def setup(self) -> TranscoderSetup:
        return TranscoderSetup(auto_accept=self.auto_accept, paused=self.paused)

    async def prepare(
        self, folders: Sequence[str], options: ConvertOptions, *, cache_path: str
    ) -> dict[str, str]:
        self.prepared.append((list(folders), options, cache_path))
        return {folder: f"library:{folder}" for folder in folders}

    async def ensure_workers(self) -> list[str]:
        return []

    async def queue(self, library: str, path: str) -> None:
        self.queued.append((library, path))
        self.files[path] = FileProgress(state=FileState.QUEUED)

    async def progress(self, path: str) -> FileProgress:
        return self.files.get(path, FileProgress(state=FileState.UNKNOWN))

    async def accept(self, path: str) -> bool:
        ready = self.files.get(path)
        if ready is None or ready.state is not FileState.READY:
            return False
        self.accepted.append(path)
        self.files[path] = FileProgress(state=FileState.DONE, output=ready.output)
        return True

    async def discard(self, path: str) -> None:
        self.discarded.append(path)
        self.files.pop(path, None)


def torrent(
    name: str = "Dune.2160p",
    info_hash: str = HASH,
    *,
    hours: float = 100,
    category: str = "radarr",
    content: str | None = None,
) -> Download:
    return Download(
        download_id=info_hash,
        protocol=DownloadProtocol.TORRENT,
        name=name,
        category=category,
        state=DownloadState.SEEDING,
        client_state="uploading",
        progress=1.0,
        torrent=TorrentDetails(
            seeding_time=timedelta(hours=hours),
            content_path=content or f"/downloads/{name}",
        ),
    )


@dataclass
class FakeQbit:
    torrents: list[Download] = field(default_factory=list)
    removed: list[tuple[str, list[str], bool]] = field(default_factory=list)

    async def downloads(self, *, categories: Collection[str] | None = None) -> list[Download]:
        return list(self.torrents)

    async def get(
        self, download_id: str, *, categories: Collection[str] | None = None
    ) -> Download | None:
        key = download_id.casefold()
        return next((t for t in self.torrents if t.download_id.casefold() == key), None)

    async def remove(
        self, download_id: str, *, categories: Collection[str], delete_files: bool = False
    ) -> bool:
        self.removed.append((download_id, list(categories), delete_files))
        self.torrents = [t for t in self.torrents if t.download_id != download_id]
        return True


@dataclass
class FakeJellyfin:
    playing: list[object] = field(default_factory=list)
    refreshed: list[str] = field(default_factory=list)
    scans: int = 0

    async def list_sessions(self) -> list[Any]:
        return self.playing

    async def refresh_item(self, item_id: str) -> None:
        self.refreshed.append(item_id)

    async def scan_state(self) -> LibraryScan:
        return LibraryScan(running=False)

    async def scan(self, library_id: str | None = None) -> None:
        self.scans += 1


@asynccontextmanager
async def _open(service: object) -> AsyncIterator[Any]:
    yield service


@dataclass
class FakeServices:
    """What ``filmarr.connections.Connections`` offers the converting. ``ids`` says which
    services are connected, with the number of their connection row."""

    ids: dict[ServiceKind, int] = field(default_factory=dict)
    radarr_: FakeRadarr = field(default_factory=FakeRadarr)
    sonarr_: FakeSonarr = field(default_factory=FakeSonarr)
    tdarr_: FakeTdarr = field(default_factory=FakeTdarr)
    qbit: FakeQbit = field(default_factory=FakeQbit)
    jellyfin_: FakeJellyfin = field(default_factory=FakeJellyfin)

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        if kind not in self.ids:
            return None
        return ConnectionConfig(
            id=self.ids[kind], kind=kind, name=kind.value, base_url=f"http://{kind.value}"
        )

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]:
        return cast(AbstractAsyncContextManager[MovieManager], _open(self.radarr_))

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]:
        return cast(AbstractAsyncContextManager[SeriesManager], _open(self.sonarr_))

    def tdarr(self) -> AbstractAsyncContextManager[Transcoder]:
        return cast(AbstractAsyncContextManager[Transcoder], _open(self.tdarr_))

    def qbittorrent(self) -> AbstractAsyncContextManager[DownloadClient]:
        return cast(AbstractAsyncContextManager[DownloadClient], _open(self.qbit))

    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]:
        return cast(AbstractAsyncContextManager[MediaServer], _open(self.jellyfin_))
