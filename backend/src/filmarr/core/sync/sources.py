"""What the sync needs from each service, and where it gets the adapters.

The sync uses only these few methods of the adapter interfaces. Writing them down here keeps
the nachgebaute services of the demo world (``filmarr.demo``) small: they offer these methods,
the real adapters offer them anyway.
"""

from collections.abc import Collection
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol, runtime_checkable

from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.download_clients.base import Download
from filmarr.integrations.managers.base import (
    EpisodeFile,
    HistoryEvent,
    HistoryRecord,
    ManagerDownloadClient,
    Movie,
    QualityProfile,
    QueueItem,
    Series,
)
from filmarr.integrations.managers.base import Page as ManagerPage
from filmarr.integrations.mediaserver.base import MediaItem, MediaKind
from filmarr.integrations.mediaserver.base import Page as MediaPage
from filmarr.integrations.portal.base import (
    MediaRequest,
    MovieDetails,
    RequestFilter,
    RequestSort,
    SeriesDetails,
    TitleKind,
)
from filmarr.integrations.portal.base import Page as PortalPage
from filmarr.integrations.subtitles.base import Page as SubtitlePage
from filmarr.integrations.subtitles.base import WantedEpisode, WantedMovie


class ManagerSource(Protocol):
    """Radarr or Sonarr, as far as the sync reads them."""

    async def quality_profiles(self) -> list[QualityProfile]: ...

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> ManagerPage[QueueItem]: ...

    async def history_since(
        self, since: datetime, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]: ...

    async def download_clients(self) -> list[ManagerDownloadClient]: ...


class MovieSource(ManagerSource, Protocol):
    async def movies(self) -> list[Movie]: ...

    async def movie(self, movie_id: int) -> Movie: ...


class SeriesSource(ManagerSource, Protocol):
    async def all_series(self) -> list[Series]: ...

    async def series(self, series_id: int) -> Series: ...

    async def episode_files(self, series_id: int) -> list[EpisodeFile]: ...


class RequestSource(Protocol):
    """Seerr."""

    async def list_requests(
        self,
        *,
        only: RequestFilter = RequestFilter.ALL,
        kind: TitleKind | None = None,
        requested_by: int | None = None,
        sort: RequestSort = RequestSort.ADDED,
        descending: bool = True,
        take: int = 50,
        skip: int = 0,
    ) -> PortalPage[MediaRequest]: ...

    async def get_movie(self, tmdb_id: int, *, language: str = "de") -> MovieDetails: ...

    async def get_series(self, tmdb_id: int, *, language: str = "de") -> SeriesDetails: ...


class DownloadSource(Protocol):
    """SABnzbd or qBittorrent."""

    async def downloads(self, *, categories: Collection[str] | None = None) -> list[Download]: ...


@runtime_checkable
class FileSource(Protocol):
    """A download client that can tell what files a download holds (qBittorrent)."""

    async def file_names(self, download_id: str) -> list[str] | None: ...


class LibrarySource(Protocol):
    """Jellyfin."""

    async def list_items(
        self,
        kind: MediaKind,
        *,
        start: int = 0,
        limit: int = 200,
        library_id: str | None = None,
        sizes: bool = False,
    ) -> MediaPage[MediaItem]: ...

    async def list_episodes(self, series_id: str, *, sizes: bool = False) -> list[MediaItem]: ...

    async def get_item(self, item_id: str) -> MediaItem | None: ...

    async def recently_added(self, *, limit: int = 20) -> list[MediaItem]: ...


class SubtitleSource(Protocol):
    """Bazarr."""

    async def wanted_movies(
        self, *, page: int = 1, page_size: int = 50
    ) -> SubtitlePage[WantedMovie]: ...

    async def wanted_episodes(
        self, *, page: int = 1, page_size: int = 50
    ) -> SubtitlePage[WantedEpisode]: ...


class AdapterSource(Protocol):
    """Where the sync gets its adapters: ``filmarr.connections.Connections`` in the running
    application, the demo world in tests."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        """The active connection of a kind, ``None`` if there is none or it is off."""
        ...

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[object]:
        """The adapter for a connection, used as ``async with``."""
        ...
