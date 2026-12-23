"""The eight services of the demo world as adapters (FP-24.1).

Each class answers what the sync reads (``core/sync/sources.py``) and ``status()``. Seerr also
searches, shows a title and takes, approves and removes requests, so the chat agent can ask for
the titles of ``asked.py`` (FP-24.2). Radarr, Sonarr, Prowlarr and Bazarr also answer what the
interventions look at: health, root folders, indexers, the hits of the interactive search and
the files of a stuck import (``troubles.py``, FP-14). Bazarr also answers what the page
"Untertitel" reads: providers, queue, episodes and the hits of a search by hand
(``subtitles.py``, FP-16). Everything else an adapter could do raises
``IntegrationResponseError`` ("not in the demo"), so a page or Hermes that asks for more gets a
clean refusal instead of a crash.

``build(config)`` makes the adapter for a connection, all of them on one shared world. With
``FILMARR_DEMO=1`` Filmarr builds every adapter here (see ``filmarr.demo``).
"""

from collections.abc import Awaitable, Callable, Collection, Sequence
from datetime import datetime, timedelta
from types import TracebackType
from typing import Any, ClassVar, Self

import httpx

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.download_clients.base import (
    ClientOverview,
    Download,
    DownloadProtocol,
    download_key,
)
from filmarr.integrations.indexers.base import HealthMessage as IndexerHealthMessage
from filmarr.integrations.indexers.base import IndexerInfo
from filmarr.integrations.managers.base import (
    BlocklistEntry,
    DiskSpace,
    Episode,
    EpisodeFile,
    HealthMessage,
    HistoryEvent,
    HistoryRecord,
    ImportCandidate,
    ManagerDownloadClient,
    Movie,
    QualityProfile,
    QueueItem,
    Release,
    RootFolder,
    Series,
)
from filmarr.integrations.managers.base import Page as ManagerPage
from filmarr.integrations.mediaserver.base import (
    ActivityEntry,
    MediaItem,
    MediaKind,
    MediaNotFoundError,
    MediaServerStatus,
    MediaUser,
    PlaybackSession,
    WatchState,
)
from filmarr.integrations.mediaserver.base import Page as MediaPage
from filmarr.integrations.portal.base import (
    Issue,
    IssueComment,
    IssueFilter,
    IssueStatus,
    IssueType,
    MediaRequest,
    MediaStatus,
    MovieDetails,
    NewRequest,
    PortalMedia,
    PortalUser,
    QualityState,
    RequestFilter,
    RequestSort,
    SearchResult,
    SeriesDetails,
    SeriesSeason,
    TitleKind,
)
from filmarr.integrations.portal.base import Page as PortalPage
from filmarr.integrations.subtitles.base import (
    EpisodeSubtitles,
    HealthIssue,
    MovieSubtitles,
    ProviderStatus,
    SeriesSubtitles,
    SubtitleCandidate,
    SubtitleJob,
    WantedEpisode,
    WantedMovie,
)
from filmarr.integrations.subtitles.base import Page as SubtitlePage

from . import subtitles, troubles
from .asked import Stories
from .watching import Watching
from .world import JELLYFIN_URL, SEERR_ONLY_NAMES, USERS, DemoWorld

VERSIONS = {
    ServiceKind.RADARR: "6.0.4.10291",
    ServiceKind.SONARR: "4.0.16.2944",
    ServiceKind.SEERR: "3.5.2",
    ServiceKind.JELLYFIN: "10.11.4",
    ServiceKind.BAZARR: "1.6.2",
    ServiceKind.SABNZBD: "4.5.3",
    ServiceKind.QBITTORRENT: "v5.1.2",
    ServiceKind.PROWLARR: "2.1.5.5216",
}

_shared: DemoWorld | None = None


def shared_world() -> DemoWorld:
    """The world all demo adapters of this process share. It starts moving at the first call."""
    global _shared
    if _shared is None:
        _shared = DemoWorld()
    return _shared


def begin_at(start: datetime) -> None:
    """Let the shared world begin at ``start`` (when the demo connections were made)."""
    global _shared
    _shared = DemoWorld(start=start)


class DemoAdapter:
    """What every demo service does."""

    kind: ClassVar[ServiceKind]

    def __init__(self, world: DemoWorld, name: str | None = None) -> None:
        self.world = world
        self.name = name or f"{self.kind.value} (demo)"

    async def status(self) -> ServiceStatus:
        return ServiceStatus(ok=True, version=VERSIONS[self.kind], instance_name=self.name)

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    def __getattr__(self, name: str) -> Callable[..., Awaitable[Any]]:
        if name.startswith("_"):
            raise AttributeError(name)

        async def unavailable(*args: object, **kwargs: object) -> Any:
            raise IntegrationResponseError(f"{self.name}: {name} is not part of the demo world")

        return unavailable


def _page[T](items: list[T], page: int, page_size: int) -> ManagerPage[T]:
    start = (page - 1) * page_size
    return ManagerPage[T](
        items=tuple(items[start : start + page_size]),
        page=page,
        page_size=page_size,
        total=len(items),
    )


class _Manager(DemoAdapter):
    def _queue(self) -> list[QueueItem]:
        raise NotImplementedError

    def _history(self) -> list[HistoryRecord]:
        raise NotImplementedError

    async def quality_profiles(self) -> list[QualityProfile]:
        return [QualityProfile(id=1, name="HD-1080p"), QualityProfile(id=2, name="UHD-2160p")]

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> ManagerPage[QueueItem]:
        items = [
            item for item in self._queue() if include_unknown or item.movie_id or item.series_id
        ]
        return _page(items, page, page_size)

    async def history_since(
        self, since: datetime, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]:
        return [
            record
            for record in self._history()
            if record.date >= since
            and record.date <= self.world.now
            and (event is None or record.event is event)
        ]

    async def download_clients(self) -> list[ManagerDownloadClient]:
        return self.world.download_clients(self.kind)

    async def health(self) -> list[HealthMessage]:
        return troubles.health(series=self.kind is ServiceKind.SONARR)

    async def root_folders(self) -> list[RootFolder]:
        return troubles.root_folders(self.world, series=self.kind is ServiceKind.SONARR)

    async def disk_space(self) -> list[DiskSpace]:
        return troubles.disk_space(series=self.kind is ServiceKind.SONARR)

    async def import_candidates(self, download_id: str) -> list[ImportCandidate]:
        return troubles.import_candidates(self.world, download_id)

    async def blocklist(self, *, page: int = 1, page_size: int = 50) -> ManagerPage[BlocklistEntry]:
        series = self.kind is ServiceKind.SONARR
        return _page(troubles.blocklist(self.world, series=series), page, page_size)

    async def remove_from_blocklist(self, entry_ids: Sequence[int]) -> None:
        series = self.kind is ServiceKind.SONARR
        self.world.unblocked |= {(series, entry_id) for entry_id in entry_ids}


class DemoRadarr(_Manager):
    kind = ServiceKind.RADARR

    def _queue(self) -> list[QueueItem]:
        return self.world.radarr_queue() + self.world.stories.queue(TitleKind.MOVIE)

    def _history(self) -> list[HistoryRecord]:
        return self.world.radarr_history() + self.world.stories.history(TitleKind.MOVIE)

    def _movies(self) -> list[Movie]:
        return self.world.movies() + self.world.stories.movies()

    async def movies(self) -> list[Movie]:
        return self._movies()

    async def movie(self, movie_id: int) -> Movie:
        for movie in self._movies():
            if movie.id == movie_id:
                return movie
        raise IntegrationResponseError(f"{self.name}: no film {movie_id}", status_code=404)

    async def history_for_movie(
        self, movie_id: int, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]:
        return [
            record
            for record in self._history() + troubles.old_history(self.world)
            if record.movie_id == movie_id and (event is None or record.event is event)
        ]

    async def releases(self, movie_id: int) -> list[Release]:
        movie = await self.movie(movie_id)
        return troubles.releases(self.world, movie.title, movie.year or 0)

    async def calendar(
        self, start: datetime, end: datetime, *, include_unmonitored: bool = False
    ) -> list[Movie]:
        return [
            movie
            for movie in self._movies()
            if (include_unmonitored or movie.monitored)
            and any(
                when is not None and start <= when <= end
                for when in (movie.in_cinemas, movie.digital_release, movie.physical_release)
            )
        ]


class DemoSonarr(_Manager):
    kind = ServiceKind.SONARR

    def _queue(self) -> list[QueueItem]:
        return self.world.sonarr_queue() + self.world.stories.queue(TitleKind.SERIES)

    def _history(self) -> list[HistoryRecord]:
        return self.world.sonarr_history() + self.world.stories.history(TitleKind.SERIES)

    def _series(self) -> list[Series]:
        return self.world.series() + self.world.stories.series()

    def _episodes(self, series_id: int, season_number: int | None = None) -> list[Episode]:
        return self.world.episodes(series_id, season_number) or self.world.stories.episodes(
            series_id, season_number
        )

    async def all_series(self) -> list[Series]:
        return self._series()

    async def series(self, series_id: int) -> Series:
        for series in self._series():
            if series.id == series_id:
                return series
        raise IntegrationResponseError(f"{self.name}: no series {series_id}", status_code=404)

    async def episode_files(self, series_id: int) -> list[EpisodeFile]:
        series = await self.series(series_id)
        return [
            EpisodeFile(
                id=series_id * 100 + season.season_number,
                series_id=series_id,
                season_number=season.season_number,
                added_at=series.added_at,
            )
            for season in series.seasons
            if season.episode_file_count
        ]

    async def episodes(
        self, series_id: int, *, season_number: int | None = None, include_files: bool = False
    ) -> list[Episode]:
        await self.series(series_id)
        return self._episodes(series_id, season_number)

    async def releases(
        self,
        *,
        episode_id: int | None = None,
        series_id: int | None = None,
        season_number: int | None = None,
    ) -> list[Release]:
        if series_id is None:
            raise IntegrationResponseError(f"{self.name}: the demo searches by season only")
        series = await self.series(series_id)
        return troubles.releases(self.world, series.title, series.year or 0, season=season_number)

    async def calendar(
        self, start: datetime, end: datetime, *, include_unmonitored: bool = False
    ) -> list[Episode]:
        found: list[Episode] = []
        for series in self._series():
            if series.id is None:
                continue
            found += [
                episode.model_copy(update={"series": series})
                for episode in self._episodes(series.id)
                if episode.air_date_utc is not None
                and start <= episode.air_date_utc <= end
                and (include_unmonitored or episode.monitored)
            ]
        return sorted(found, key=lambda episode: episode.air_date_utc or end)


class DemoSeerr(DemoAdapter):
    kind = ServiceKind.SEERR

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
    ) -> PortalPage[MediaRequest]:
        requests = [
            request
            for request in self._requests()
            if (kind is None or request.kind is kind)
            and (
                requested_by is None
                or (request.requested_by and request.requested_by.id == requested_by)
            )
            and (only is RequestFilter.ALL or request.status.value == only.value)
        ]
        requests.sort(
            key=lambda request: (
                request.updated_at if sort is RequestSort.MODIFIED else request.created_at
            ),
            reverse=descending,
        )
        pages = max((len(requests) + take - 1) // take, 1)
        return PortalPage[MediaRequest](
            items=tuple(requests[skip : skip + take]),
            total=len(requests),
            page=skip // take + 1,
            pages=pages,
            page_size=take,
        )

    async def list_users(self, *, take: int = 50, skip: int = 0) -> PortalPage[PortalUser]:
        users = list(USERS.values())
        return PortalPage[PortalUser](
            items=tuple(users[skip : skip + take]),
            total=len(users),
            page=skip // take + 1,
            pages=max((len(users) + take - 1) // take, 1),
            page_size=take,
        )

    async def get_user(self, user_id: int) -> PortalUser | None:
        return USERS.get(user_id)

    @property
    def _stories(self) -> Stories:
        return self.world.stories

    def _requests(self) -> list[MediaRequest]:
        return self.world.requests() + self._stories.requests()

    def _media(
        self, kind: TitleKind, tmdb_id: int
    ) -> tuple[PortalMedia | None, tuple[MediaRequest, ...]]:
        """What Seerr knows about a title: from its requests, else whether it is in Jellyfin."""
        requests = tuple(
            request
            for request in self._requests()
            if request.kind is kind and request.tmdb_id == tmdb_id
        )
        if requests:
            return requests[0].media, requests
        wanted = MediaKind.MOVIE if kind is TitleKind.MOVIE else MediaKind.SERIES
        item = next(
            (
                item
                for item in self.world.jellyfin_items()
                if item.kind is wanted and item.tmdb_id == tmdb_id
            ),
            None,
        )
        if item is None:
            return None, ()
        media = PortalMedia(
            id=tmdb_id,
            kind=kind,
            tmdb_id=tmdb_id,
            tvdb_id=item.tvdb_id,
            imdb_id=item.imdb_id,
            standard=QualityState(status=MediaStatus.AVAILABLE, jellyfin_media_id=item.id),
        )
        return media, ()

    def _named(self, kind: TitleKind, tmdb_id: int) -> tuple[str, int | None, str]:
        offer = self._stories.offer(kind, tmdb_id)
        if offer is not None:
            return offer.title, offer.year, offer.overview
        name, year = self.world.seerr_name(kind, tmdb_id)
        return name, year, ""

    async def get_movie(self, tmdb_id: int, *, language: str = "de") -> MovieDetails:
        name, year, overview = self._named(TitleKind.MOVIE, tmdb_id)
        media, requests = self._media(TitleKind.MOVIE, tmdb_id)
        offer = self._stories.offer(TitleKind.MOVIE, tmdb_id)
        return MovieDetails(
            tmdb_id=tmdb_id,
            imdb_id=offer.imdb_id if offer else None,
            title=name,
            year=year,
            overview=overview,
            media=media,
            requests=requests,
        )

    async def get_series(self, tmdb_id: int, *, language: str = "de") -> SeriesDetails:
        name, year, overview = self._named(TitleKind.SERIES, tmdb_id)
        media, requests = self._media(TitleKind.SERIES, tmdb_id)
        offer = self._stories.offer(TitleKind.SERIES, tmdb_id)
        seasons = (
            tuple(
                SeriesSeason(season_number=number, episode_count=count)
                for number, count in enumerate(offer.episodes, start=1)
            )
            if offer
            else ()
        )
        return SeriesDetails(
            tmdb_id=tmdb_id,
            tvdb_id=offer.tvdb_id if offer else None,
            imdb_id=offer.imdb_id if offer else None,
            title=name,
            year=year,
            overview=overview,
            media=media,
            requests=requests,
            season_count=len(seasons),
            episode_count=sum(season.episode_count for season in seasons),
            seasons=seasons,
        )

    async def search(
        self, query: str, *, language: str = "de", page: int = 1
    ) -> PortalPage[SearchResult]:
        """The titles of the world whose name holds every word of ``query``."""
        known: dict[tuple[TitleKind, int], None] = {}
        for offer in self._stories.offers():
            known[(offer.kind, offer.tmdb_id)] = None
        for movie in self.world.movie_specs():
            known[(TitleKind.MOVIE, movie.tmdb_id)] = None
        for series in self.world.series_specs():
            if series.tmdb_id is not None:
                known[(TitleKind.SERIES, series.tmdb_id)] = None
        for key in SEERR_ONLY_NAMES:
            known[key] = None
        words = query.casefold().split()
        hits: list[SearchResult] = []
        for kind, tmdb_id in known:
            name, year, overview = self._named(kind, tmdb_id)
            if not words or not all(word in name.casefold() for word in words):
                continue
            media, _requests = self._media(kind, tmdb_id)
            hits.append(
                SearchResult(
                    kind=kind,
                    tmdb_id=tmdb_id,
                    title=name,
                    year=year,
                    overview=overview,
                    media=media,
                )
            )
        return PortalPage[SearchResult](
            items=tuple(hits), total=len(hits), page=1, pages=1, page_size=max(len(hits), 1)
        )

    async def create_request(self, new: NewRequest) -> MediaRequest:
        return self._stories.ask(new)

    async def approve_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> MediaRequest:
        return self._stories.approve(request_id, acting_user_id)

    async def get_request(self, request_id: int) -> MediaRequest | None:
        return next((r for r in self._requests() if r.id == request_id), None)

    async def delete_request(self, request_id: int, *, acting_user_id: int | None = None) -> None:
        self._stories.delete(request_id)

    # one reported problem: Anna hears "Inception" out of sync

    def _issue(self) -> Issue:
        media, _requests = self._media(TitleKind.MOVIE, 27205)
        if media is None:  # the film is part of the demo world
            raise IntegrationResponseError(f"{self.name}: the reported film is gone")
        reported = self.world.start - timedelta(hours=2)
        comments = [
            IssueComment(
                id=1,
                message="Der deutsche Ton läuft ab der Mitte nicht mehr synchron.",
                author=USERS[2],
                created_at=reported,
            )
        ]
        comments += [
            IssueComment(id=number, message=text, author=USERS[1], created_at=self.world.now)
            for number, text in enumerate(self.world.report_answers, start=2)
        ]
        return Issue(
            id=1,
            type=IssueType.AUDIO,
            status=IssueStatus.RESOLVED if self.world.report_resolved else IssueStatus.OPEN,
            media=media,
            reported_by=USERS[2],
            comments=tuple(comments),
            created_at=reported,
            updated_at=self.world.now,
        )

    async def list_issues(
        self,
        *,
        only: IssueFilter = IssueFilter.OPEN,
        sort: RequestSort = RequestSort.ADDED,
        take: int = 50,
        skip: int = 0,
    ) -> PortalPage[Issue]:
        issue = self._issue()
        shown = [issue] if only is IssueFilter.ALL or only.value == issue.status.value else []
        return PortalPage[Issue](
            items=tuple(shown[skip : skip + take]),
            total=len(shown),
            page=skip // take + 1,
            pages=1,
            page_size=take,
        )

    async def get_issue(self, issue_id: int) -> Issue | None:
        return self._issue() if issue_id == 1 else None

    async def comment_issue(
        self, issue_id: int, message: str, *, acting_user_id: int | None = None
    ) -> Issue:
        self.world.report_answers.append(message)
        return self._issue()

    async def resolve_issue(self, issue_id: int, *, acting_user_id: int | None = None) -> Issue:
        self.world.report_resolved = True
        return self._issue()


class DemoJellyfin(DemoAdapter):
    kind = ServiceKind.JELLYFIN

    def _items(self) -> list[MediaItem]:
        return self.world.jellyfin_items() + self.world.stories.jellyfin_items(JELLYFIN_URL)

    async def status(self) -> MediaServerStatus:
        return MediaServerStatus(
            ok=True, version=VERSIONS[self.kind], instance_name=self.name, server_id="demo"
        )

    async def list_items(
        self,
        kind: MediaKind,
        *,
        start: int = 0,
        limit: int = 200,
        library_id: str | None = None,
        sizes: bool = False,
    ) -> MediaPage[MediaItem]:
        items = [item for item in self._items() if item.kind is kind]
        items.sort(key=lambda item: item.added_at or self.world.start)
        return MediaPage[MediaItem](
            items=tuple(items[start : start + limit]), start=start, total=len(items)
        )

    async def list_episodes(self, series_id: str, *, sizes: bool = False) -> list[MediaItem]:
        return [
            item
            for item in self._items()
            if item.kind is MediaKind.EPISODE and item.series_id == series_id
        ]

    async def get_item(self, item_id: str) -> MediaItem | None:
        # With the runtime the playbacks need.
        return self._watching().items.get(item_id)

    async def recently_added(self, *, limit: int = 20) -> list[MediaItem]:
        items = [item for item in self._items() if item.kind is not MediaKind.SERIES]
        items.sort(key=lambda item: item.added_at or self.world.start, reverse=True)
        return items[:limit]

    def item_url(self, item_id: str, *, server_id: str | None = None) -> str:
        return f"{JELLYFIN_URL}/web/#/details?id={item_id}"

    # Playbacks (``watching.py``).

    def _watching(self) -> Watching:
        return Watching(self.world.start, self.world.now, self._items())

    async def list_users(self) -> list[MediaUser]:
        return self._watching().users()

    async def list_sessions(self) -> list[PlaybackSession]:
        return self._watching().sessions()

    def _states(self, user_id: str) -> list[WatchState]:
        watching = self._watching()
        if all(user.id != user_id for user in watching.users()):
            raise MediaNotFoundError(f"{self.name}: account not found")
        return watching.states(user_id)

    async def list_watched(
        self, user_id: str, *, start: int = 0, limit: int = 200
    ) -> MediaPage[WatchState]:
        states = [state for state in self._states(user_id) if state.played]
        return MediaPage[WatchState](
            items=tuple(states[start : start + limit]), start=start, total=len(states)
        )

    async def list_started(
        self, user_id: str, *, start: int = 0, limit: int = 200
    ) -> MediaPage[WatchState]:
        states = [state for state in self._states(user_id) if not state.played and state.position]
        return MediaPage[WatchState](
            items=tuple(states[start : start + limit]), start=start, total=len(states)
        )

    async def activity_log(
        self, since: datetime, *, start: int = 0, limit: int = 200
    ) -> MediaPage[ActivityEntry]:
        lines = self._watching().activity(since)
        return MediaPage[ActivityEntry](
            items=tuple(lines[start : start + limit]), start=start, total=len(lines)
        )


class DemoBazarr(DemoAdapter):
    kind = ServiceKind.BAZARR

    async def health(self) -> tuple[HealthIssue, ...]:
        return ()

    async def providers(self) -> tuple[ProviderStatus, ...]:
        return subtitles.providers(self.world)

    async def jobs(self) -> tuple[SubtitleJob, ...]:
        return subtitles.jobs(self.world)

    async def movie(self, radarr_id: int) -> MovieSubtitles | None:
        return subtitles.movie(self.world, radarr_id)

    async def series(self, sonarr_series_id: int) -> SeriesSubtitles | None:
        return subtitles.series(self.world, sonarr_series_id)

    async def episodes(self, sonarr_series_id: int) -> tuple[EpisodeSubtitles, ...]:
        return subtitles.episodes(self.world, sonarr_series_id)

    async def episode(self, sonarr_episode_id: int) -> EpisodeSubtitles | None:
        return subtitles.episode(self.world, sonarr_episode_id)

    async def find_movie_subtitles(self, radarr_id: int) -> tuple[SubtitleCandidate, ...]:
        found = subtitles.movie(self.world, radarr_id)
        if found is None:
            raise IntegrationResponseError(f"{self.name}: Movie not found", status_code=404)
        release = f"{found.title.replace(' ', '.')}.{found.year}.1080p.BluRay.x264-DEMO"
        return subtitles.candidates(release, found.missing)

    async def find_episode_subtitles(self, sonarr_episode_id: int) -> tuple[SubtitleCandidate, ...]:
        found = subtitles.episode(self.world, sonarr_episode_id)
        if found is None:
            raise IntegrationResponseError(f"{self.name}: Episode not found", status_code=404)
        series = subtitles.series(self.world, found.sonarr_series_id)
        name = series.title.replace(" ", ".") if series else "Series"
        release = f"{name}.S{found.season:02d}E{found.episode:02d}.1080p.WEB.h264-DEMO"
        return subtitles.candidates(release, found.missing)

    async def wanted_movies(
        self, *, page: int = 1, page_size: int = 50
    ) -> SubtitlePage[WantedMovie]:
        items = self.world.wanted_movies()
        start = (page - 1) * page_size
        return SubtitlePage[WantedMovie](
            items=tuple(items[start : start + page_size]),
            page=page,
            page_size=page_size,
            total=len(items),
        )

    async def wanted_episodes(
        self, *, page: int = 1, page_size: int = 50
    ) -> SubtitlePage[WantedEpisode]:
        items = self.world.wanted_episodes()
        start = (page - 1) * page_size
        return SubtitlePage[WantedEpisode](
            items=tuple(items[start : start + page_size]),
            page=page,
            page_size=page_size,
            total=len(items),
        )


class _Client(DemoAdapter):
    protocol: ClassVar[DownloadProtocol]

    def _all(self) -> list[Download]:
        raise NotImplementedError

    async def overview(self) -> ClientOverview:
        return troubles.client_overview(usenet=self.protocol is DownloadProtocol.USENET)

    async def downloads(self, *, categories: Collection[str] | None = None) -> list[Download]:
        wanted = (
            None
            if categories is None
            else {categories}
            if isinstance(categories, str)
            else set(categories)
        )
        return [
            download for download in self._all() if wanted is None or download.category in wanted
        ]

    async def get(
        self, download_id: str, *, categories: Collection[str] | None = None
    ) -> Download | None:
        key = download_key(download_id)
        return next(
            (
                download
                for download in await self.downloads(categories=categories)
                if download_key(download.download_id) == key
            ),
            None,
        )


class DemoSabnzbd(_Client):
    kind = ServiceKind.SABNZBD
    protocol = DownloadProtocol.USENET

    def _all(self) -> list[Download]:
        return self.world.sabnzbd() + self.world.stories.sabnzbd()


class DemoQbittorrent(_Client):
    kind = ServiceKind.QBITTORRENT
    protocol = DownloadProtocol.TORRENT

    def _all(self) -> list[Download]:
        return self.world.qbittorrent()

    async def file_names(self, download_id: str) -> list[str] | None:
        key = download_key(download_id)
        torrent = next(
            (download for download in self._all() if download_key(download.download_id) == key),
            None,
        )
        return None if torrent is None else self.world.torrent_files(torrent)


class DemoProwlarr(DemoAdapter):
    kind = ServiceKind.PROWLARR

    async def health(self) -> list[IndexerHealthMessage]:
        return troubles.prowlarr_health()

    async def indexers(self) -> list[IndexerInfo]:
        return troubles.indexers(self.world)


ADAPTERS: dict[ServiceKind, type[DemoAdapter]] = {
    ServiceKind.RADARR: DemoRadarr,
    ServiceKind.SONARR: DemoSonarr,
    ServiceKind.SEERR: DemoSeerr,
    ServiceKind.JELLYFIN: DemoJellyfin,
    ServiceKind.BAZARR: DemoBazarr,
    ServiceKind.SABNZBD: DemoSabnzbd,
    ServiceKind.QBITTORRENT: DemoQbittorrent,
    ServiceKind.PROWLARR: DemoProwlarr,
}


def adapter_for(kind: ServiceKind, world: DemoWorld, name: str | None = None) -> DemoAdapter:
    return ADAPTERS[kind](world, name)


def build(
    config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> DemoAdapter:
    """The demo service of this connection's kind, on the shared world."""
    return adapter_for(config.kind, shared_world(), config.name)
