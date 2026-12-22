"""Titles of the demo world nobody has asked for yet, and what becomes of them once somebody
does (FP-24.2).

Seerr of the demo world finds these titles in its search. A request for one (from the chat
agent with ``request_media``, or any other caller of ``create_request``) starts a short story on
the clock of the world, counted in minutes from the moment the request is approved:

| minute | what happens |
| --- | --- |
| 1 | Radarr or Sonarr has the title and looks for it |
| 2 | a release is grabbed and loads in SABnzbd |
| 5 | the download is complete |
| 6 | Radarr or Sonarr imports it |
| 7 | it is in Jellyfin, Seerr marks the request as completed |

How the story ends depends on the title (``Fate``): it arrives, the download fails at minute 4,
the import hangs from minute 5 on until a person decides, or no release is ever found.

The stories live in memory only. A restart of Filmarr forgets them, the rest of the world keeps
its time (``filmarr.demo``).
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from filmarr.integrations.base import IntegrationResponseError
from filmarr.integrations.download_clients.base import (
    Download,
    DownloadProtocol,
    DownloadState,
    UsenetDetails,
)
from filmarr.integrations.managers.base import DownloadProtocol as ManagerProtocol
from filmarr.integrations.managers.base import (
    Episode,
    HistoryEvent,
    HistoryRecord,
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
    MediaSeason,
    MediaStatus,
    NewRequest,
    PortalMedia,
    PortalNotFoundError,
    PortalRefusedError,
    PortalUser,
    QualityState,
    RefusalReason,
    RequestedSeason,
    RequestStatus,
    TitleKind,
)

GB = 1024**3
WEB_1080 = Quality(id=3, name="WEBDL-1080p", source="web", resolution=1080)
FIRST_REQUEST_ID = 100
"""The requests of the scripted world end below this number."""

ADDED, GRABBED, FAILED, LOADED, IMPORTED, IN_JELLYFIN = 1, 2, 4, 5, 6, 7
"""Minutes after the approval."""

FAILURE = "Aborted, cannot be completed - https://sabnzbd.org/not-complete"
HANGING = "Movie title mismatch, automatic import is not possible. Import it by hand."


def jellyfin_id(name: str) -> str:
    """A stable ID in Jellyfin's form (32 hex characters)."""
    return hashlib.md5(name.encode(), usedforsecurity=False).hexdigest()


class Fate(StrEnum):
    ARRIVES = "arrives"
    DOWNLOAD_FAILS = "download_fails"
    IMPORT_HANGS = "import_hangs"
    NOTHING_FOUND = "nothing_found"


@dataclass(frozen=True)
class Offer:
    """A title Seerr finds and nobody has asked for yet."""

    kind: TitleKind
    tmdb_id: int
    title: str
    year: int
    overview: str
    fate: Fate
    service_id: int
    """Its ID in Radarr or Sonarr once it is added."""
    imdb_id: str | None = None
    tvdb_id: int | None = None
    episodes: tuple[int, ...] = ()
    """Series only: the episodes of each season, season 1 first."""

    @property
    def release(self) -> str:
        name = self.title.replace(" ", ".")
        if self.kind is TitleKind.SERIES:
            return f"{name}.S01-S{len(self.episodes):02d}.1080p.WEB-DL.DDP5.1.H.264-DEMO"
        return f"{name}.{self.year}.1080p.WEB-DL.DDP5.1.H.264-DEMO"


OFFERS = (
    Offer(
        TitleKind.MOVIE,
        840430,
        "The Holdovers",
        2023,
        "Ein grantiger Lehrer muss über Weihnachten an einem Internat in Neuengland "
        "bleiben, mit einem Schüler, den niemand abgeholt hat.",
        Fate.ARRIVES,
        service_id=21,
        imdb_id="tt14849194",
    ),
    Offer(
        TitleKind.MOVIE,
        965150,
        "Aftersun",
        2022,
        "Sophie erinnert sich an den Urlaub mit ihrem Vater in der Türkei, zwanzig Jahre zuvor.",
        Fate.DOWNLOAD_FAILS,
        service_id=22,
        imdb_id="tt19770238",
    ),
    Offer(
        TitleKind.MOVIE,
        758866,
        "Drive My Car",
        2021,
        "Ein Theaterregisseur probt in Hiroshima Tschechow und lässt sich von einer jungen "
        "Fahrerin durch die Stadt fahren.",
        Fate.IMPORT_HANGS,
        service_id=23,
        imdb_id="tt14039582",
    ),
    Offer(
        TitleKind.MOVIE,
        986280,
        "Fallen Leaves",
        2023,
        "Zwei einsame Menschen in Helsinki finden sich, verlieren sich und finden sich wieder.",
        Fate.NOTHING_FOUND,
        service_id=24,
        imdb_id="tt21178868",
    ),
    Offer(
        TitleKind.SERIES,
        83867,
        "Andor",
        2022,
        "Cassian Andor wird vom Dieb zum Rebellen, fünf Jahre vor der Schlacht um Scarif.",
        Fate.ARRIVES,
        service_id=7,
        imdb_id="tt9253284",
        tvdb_id=393189,
        episodes=(12, 12),
    ),
)


@dataclass
class Asked:
    """A request for an offer."""

    request_id: int
    offer: Offer
    requested_by: PortalUser
    seasons: tuple[int, ...]
    """Series only: the seasons that were asked for."""
    created_at: datetime
    approved_at: datetime | None = None
    approved_by: PortalUser | None = None

    def minutes(self, now: datetime) -> float:
        """Minutes since the approval, below zero while it waits."""
        if self.approved_at is None:
            return -1.0
        return (now - self.approved_at).total_seconds() / 60

    def at(self, minutes: float) -> datetime:
        """The moment ``minutes`` after the approval."""
        return (self.approved_at or self.created_at) + timedelta(minutes=minutes)

    @property
    def download_id(self) -> str:
        return f"SABnzbd_nzo_demo_{self.request_id}"


@dataclass
class Stories:
    """Every request for an offer and where it stands at the time ``clock`` says."""

    clock: Callable[[], datetime]
    users: dict[int, PortalUser]
    asked: list[Asked] = field(default_factory=list)

    # ---------------------------------------------------------------- the stages

    def _stage(self, asked: Asked) -> float:
        return asked.minutes(self.clock())

    def _added(self, asked: Asked) -> bool:
        return self._stage(asked) >= ADDED

    def _grabbed(self, asked: Asked) -> bool:
        return asked.offer.fate is not Fate.NOTHING_FOUND and self._stage(asked) >= GRABBED

    def _failed(self, asked: Asked) -> bool:
        return asked.offer.fate is Fate.DOWNLOAD_FAILS and self._stage(asked) >= FAILED

    def _progress(self, asked: Asked) -> float:
        return min(max((self._stage(asked) - GRABBED) / (LOADED - GRABBED), 0.0), 1.0)

    def _imported(self, asked: Asked) -> bool:
        return asked.offer.fate is Fate.ARRIVES and self._stage(asked) >= IMPORTED

    def _in_jellyfin(self, asked: Asked) -> bool:
        return asked.offer.fate is Fate.ARRIVES and self._stage(asked) >= IN_JELLYFIN

    def _loading(self, asked: Asked) -> bool:
        """In the queue of Radarr or Sonarr."""
        return self._grabbed(asked) and not self._imported(asked)

    def _of_kind(self, kind: TitleKind) -> list[Asked]:
        return [asked for asked in self.asked if asked.offer.kind is kind]

    # ------------------------------------------------------------------- Seerr

    @staticmethod
    def offers(query: str = "") -> list[Offer]:
        words = query.casefold().split()
        return [offer for offer in OFFERS if all(w in offer.title.casefold() for w in words)]

    @staticmethod
    def offer(kind: TitleKind, tmdb_id: int) -> Offer | None:
        return next((o for o in OFFERS if o.kind is kind and o.tmdb_id == tmdb_id), None)

    def asked_for(self, kind: TitleKind, tmdb_id: int) -> Asked | None:
        return next(
            (a for a in self.asked if a.offer.kind is kind and a.offer.tmdb_id == tmdb_id), None
        )

    def ask(self, new: NewRequest) -> MediaRequest:
        """``create_request`` of Seerr: approved at once when the owner of the API key asks
        (``approve``) or the person may approve their own requests."""
        offer = self.offer(new.kind, new.tmdb_id)
        if offer is None:
            raise IntegrationResponseError(
                "Seerr (demo): only the titles of the demo search can be requested"
            )
        if self.asked_for(new.kind, new.tmdb_id) is not None:
            raise PortalRefusedError(
                "Seerr (demo): requested already",
                reason=RefusalReason.ALREADY_REQUESTED,
                detail="Request for this media already exists.",
                status_code=409,
            )
        user = self.users.get(new.user_id or 1)
        if user is None:
            raise PortalRefusedError(
                "Seerr (demo): no such person", reason=RefusalReason.OTHER, status_code=400
            )
        all_seasons = tuple(range(1, len(offer.episodes) + 1))
        seasons = tuple(n for n in (new.seasons or all_seasons) if n in all_seasons)
        if offer.kind is TitleKind.SERIES and not seasons:
            raise PortalRefusedError(
                "Seerr (demo): nothing to request",
                reason=RefusalReason.NOTHING_TO_REQUEST,
                status_code=202,
            )
        now = self.clock()
        asked = Asked(
            request_id=FIRST_REQUEST_ID + len(self.asked),
            offer=offer,
            requested_by=user,
            seasons=seasons if offer.kind is TitleKind.SERIES else (),
            created_at=now,
        )
        if new.approve or new.user_id is None or user.auto_approve:
            asked.approved_at, asked.approved_by = now, self.users[1]
        self.asked.append(asked)
        return self.request(asked)

    def approve(self, request_id: int, acting_user_id: int | None) -> MediaRequest:
        asked = self.find(request_id)
        if asked.approved_at is not None:
            raise PortalRefusedError(
                "Seerr (demo): only a waiting request can be approved",
                reason=RefusalReason.WRONG_STATE,
                status_code=400,
            )
        asked.approved_at = self.clock()
        asked.approved_by = self.users.get(acting_user_id or 1, self.users[1])
        return self.request(asked)

    def delete(self, request_id: int) -> None:
        self.asked.remove(self.find(request_id))

    def find(self, request_id: int) -> Asked:
        for asked in self.asked:
            if asked.request_id == request_id:
                return asked
        raise PortalNotFoundError(f"Seerr (demo): no request {request_id}", status_code=404)

    def media_status(self, asked: Asked) -> MediaStatus:
        if asked.approved_at is None:
            return MediaStatus.PENDING
        if self._in_jellyfin(asked):
            return MediaStatus.AVAILABLE
        return MediaStatus.PROCESSING

    def request(self, asked: Asked) -> MediaRequest:
        offer, now = asked.offer, self.clock()
        status = self.media_status(asked)
        changed = [asked.created_at]
        if asked.approved_at is not None:
            changed.append(asked.approved_at)
        if self._in_jellyfin(asked):
            changed.append(asked.at(IN_JELLYFIN))
        request_status = (
            RequestStatus.PENDING
            if asked.approved_at is None
            else RequestStatus.COMPLETED
            if status is MediaStatus.AVAILABLE
            else RequestStatus.APPROVED
        )
        media = PortalMedia(
            id=asked.request_id,
            kind=offer.kind,
            tmdb_id=offer.tmdb_id,
            tvdb_id=offer.tvdb_id,
            imdb_id=offer.imdb_id,
            standard=QualityState(
                status=status,
                server_id=0,
                server_item_id=offer.service_id if self._added(asked) else None,
                jellyfin_media_id=self._jellyfin_id(offer) if self._in_jellyfin(asked) else None,
            ),
            seasons=tuple(MediaSeason(season_number=n, status=status) for n in asked.seasons),
            created_at=asked.created_at,
            updated_at=max(changed),
        )
        return MediaRequest(
            id=asked.request_id,
            kind=offer.kind,
            status=request_status,
            media=media,
            seasons=tuple(
                RequestedSeason(season_number=n, status=request_status) for n in asked.seasons
            ),
            requested_by=asked.requested_by,
            decided_by=asked.approved_by,
            created_at=asked.created_at,
            updated_at=min(max(changed), now),
        )

    def requests(self) -> list[MediaRequest]:
        return [self.request(asked) for asked in self.asked]

    # --------------------------------------------------------- Radarr and Sonarr

    def movies(self) -> list[Movie]:
        found: list[Movie] = []
        for asked in self._of_kind(TitleKind.MOVIE):
            if not self._added(asked):
                continue
            offer, imported = asked.offer, self._imported(asked)
            found.append(
                Movie(
                    id=offer.service_id,
                    tmdb_id=offer.tmdb_id,
                    imdb_id=offer.imdb_id,
                    title=offer.title,
                    year=offer.year,
                    monitored=True,
                    status=MovieStatus.RELEASED,
                    is_available=True,
                    has_file=imported,
                    file=MediaFile(
                        id=offer.service_id,
                        size_bytes=8 * GB,
                        quality=WEB_1080,
                        added_at=asked.at(IMPORTED),
                    )
                    if imported
                    else None,
                    size_on_disk_bytes=8 * GB if imported else 0,
                    quality_profile_id=1,
                    path=f"/movies/{offer.title} ({offer.year})",
                    added_at=asked.at(ADDED),
                )
            )
        return found

    def series(self) -> list[Series]:
        found: list[Series] = []
        for asked in self._of_kind(TitleKind.SERIES):
            if not self._added(asked):
                continue
            offer, imported = asked.offer, self._imported(asked)
            seasons = tuple(
                Season(
                    season_number=number,
                    monitored=number in asked.seasons,
                    episode_file_count=count if imported and number in asked.seasons else 0,
                    episode_count=count if number in asked.seasons else 0,
                    total_episode_count=count,
                    size_on_disk_bytes=count * 3 * GB
                    if imported and number in asked.seasons
                    else 0,
                )
                for number, count in enumerate(offer.episodes, start=1)
            )
            found.append(
                Series(
                    id=offer.service_id,
                    tvdb_id=offer.tvdb_id,
                    tmdb_id=offer.tmdb_id,
                    imdb_id=offer.imdb_id,
                    title=offer.title,
                    title_slug=offer.title.lower().replace(" ", "-"),
                    year=offer.year,
                    status=SeriesStatus.ENDED,
                    monitored=True,
                    seasons=seasons,
                    episode_file_count=sum(s.episode_file_count for s in seasons),
                    episode_count=sum(s.episode_count for s in seasons),
                    total_episode_count=sum(s.total_episode_count for s in seasons),
                    size_on_disk_bytes=sum(s.size_on_disk_bytes for s in seasons),
                    quality_profile_id=1,
                    path=f"/tv/{offer.title}",
                    added_at=asked.at(ADDED),
                )
            )
        return found

    def episodes(self, series_id: int, season_number: int | None = None) -> list[Episode]:
        for asked in self._of_kind(TitleKind.SERIES):
            if asked.offer.service_id == series_id and self._added(asked):
                return [
                    episode
                    for episode in self._episodes(asked)
                    if season_number is None or episode.season_number == season_number
                ]
        return []

    def _episodes(self, asked: Asked) -> list[Episode]:
        offer, imported = asked.offer, self._imported(asked)
        found: list[Episode] = []
        for season, count in enumerate(offer.episodes, start=1):
            for number in range(1, count + 1):
                aired = asked.created_at - timedelta(days=400 * (len(offer.episodes) - season + 1))
                aired += timedelta(weeks=number)
                found.append(
                    Episode(
                        id=offer.service_id * 10_000 + season * 100 + number,
                        series_id=offer.service_id,
                        season_number=season,
                        episode_number=number,
                        title=f"Episode {number}",
                        air_date=aired.date(),
                        air_date_utc=aired,
                        has_file=imported and season in asked.seasons,
                        monitored=season in asked.seasons,
                    )
                )
        return found

    def _wanted_episodes(self, asked: Asked) -> list[Episode]:
        return [episode for episode in self._episodes(asked) if episode.monitored]

    def _queue_item(self, asked: Asked, item_id: int, episode: Episode | None) -> QueueItem:
        offer = asked.offer
        progress = self._progress(asked)
        status, state = QueueStatus.DOWNLOADING, TrackedDownloadState.DOWNLOADING
        tracked = TrackedDownloadStatus.OK
        messages: tuple[StatusMessage, ...] = ()
        error = None
        if self._failed(asked):
            status, state = QueueStatus.FAILED, TrackedDownloadState.FAILED_PENDING
            tracked, error = TrackedDownloadStatus.ERROR, FAILURE
        elif progress >= 1.0 and offer.fate is Fate.IMPORT_HANGS:
            status, state = QueueStatus.COMPLETED, TrackedDownloadState.IMPORT_BLOCKED
            tracked = TrackedDownloadStatus.WARNING
            messages = (StatusMessage(title=offer.release, messages=(HANGING,)),)
        elif progress >= 1.0:
            status, state = QueueStatus.COMPLETED, TrackedDownloadState.IMPORT_PENDING
        size = 8 * GB if offer.kind is TitleKind.MOVIE else 3 * GB * sum(offer.episodes)
        return QueueItem(
            id=item_id,
            download_id=asked.download_id,
            title=offer.release,
            movie_id=offer.service_id if offer.kind is TitleKind.MOVIE else None,
            series_id=offer.service_id if offer.kind is TitleKind.SERIES else None,
            season_number=episode.season_number if episode else None,
            episode_id=episode.id if episode else None,
            episode=episode,
            status=status,
            tracked_state=state,
            tracked_status=tracked,
            status_messages=messages,
            error_message=error,
            protocol=ManagerProtocol.USENET,
            download_client="SABnzbd",
            indexer="DemoIndexer",
            quality=WEB_1080,
            size_bytes=size,
            size_left_bytes=0 if self._failed(asked) else int(size * (1 - progress)),
            estimated_completion=asked.at(LOADED),
            added_at=asked.at(GRABBED),
        )

    def queue(self, kind: TitleKind) -> list[QueueItem]:
        found: list[QueueItem] = []
        for asked in self._of_kind(kind):
            if not self._loading(asked):
                continue
            base = 7000 + 100 * (asked.request_id - FIRST_REQUEST_ID)
            if kind is TitleKind.MOVIE:
                found.append(self._queue_item(asked, base, None))
            else:
                found += [
                    self._queue_item(asked, base + index, episode)
                    for index, episode in enumerate(self._wanted_episodes(asked))
                ]
        return found

    def history(self, kind: TitleKind) -> list[HistoryRecord]:
        found: list[HistoryRecord] = []
        for asked in self._of_kind(kind):
            if not self._grabbed(asked):
                continue
            moments: list[tuple[HistoryEvent, int, str | None]] = [
                (HistoryEvent.GRABBED, GRABBED, None)
            ]
            if self._failed(asked):
                moments.append((HistoryEvent.FAILED, FAILED, FAILURE))
            if self._imported(asked):
                moments.append((HistoryEvent.IMPORTED, IMPORTED, None))
            episodes: list[Episode | None] = (
                [None] if kind is TitleKind.MOVIE else list(self._wanted_episodes(asked))
            )
            base = 80_000 + 1000 * (asked.request_id - FIRST_REQUEST_ID)
            for step, (event, minute, message) in enumerate(moments):
                for index, episode in enumerate(episodes):
                    found.append(
                        HistoryRecord(
                            id=base + 100 * step + index,
                            event=event,
                            date=asked.at(minute),
                            movie_id=asked.offer.service_id if episode is None else None,
                            series_id=asked.offer.service_id if episode else None,
                            episode_id=episode.id if episode else None,
                            episode=episode,
                            download_id=asked.download_id,
                            source_title=asked.offer.release,
                            quality=WEB_1080,
                            indexer="DemoIndexer" if event is HistoryEvent.GRABBED else None,
                            download_client="SABnzbd",
                            protocol=ManagerProtocol.USENET,
                            message=message,
                        )
                    )
        return found

    # ---------------------------------------------------------------- SABnzbd

    def sabnzbd(self) -> list[Download]:
        found: list[Download] = []
        for asked in self.asked:
            if not self._loading(asked):
                continue
            offer, progress = asked.offer, self._progress(asked)
            size = 8 * GB if offer.kind is TitleKind.MOVIE else 3 * GB * sum(offer.episodes)
            failed = self._failed(asked)
            done = progress >= 1.0
            found.append(
                Download(
                    download_id=asked.download_id,
                    protocol=DownloadProtocol.USENET,
                    name=offer.release,
                    category="movies" if offer.kind is TitleKind.MOVIE else "tv",
                    state=DownloadState.ERROR
                    if failed
                    else DownloadState.COMPLETED
                    if done
                    else DownloadState.DOWNLOADING,
                    client_state="Failed" if failed else "Completed" if done else "Downloading",
                    progress=progress,
                    size_bytes=size,
                    remaining_bytes=0 if failed else int(size * (1 - progress)),
                    error=FAILURE if failed else None,
                    eta=None if failed or done else timedelta(minutes=LOADED - self._stage(asked)),
                    added_at=asked.at(GRABBED),
                    usenet=UsenetDetails(can_retry=failed),
                )
            )
        return found

    # --------------------------------------------------------------- Jellyfin

    @staticmethod
    def _jellyfin_id(offer: Offer) -> str:
        if offer.kind is TitleKind.MOVIE:
            return jellyfin_id(f"movie:{offer.tmdb_id}")
        return jellyfin_id(f"series:{offer.tvdb_id}")

    def jellyfin_items(self, base_url: str) -> list[MediaItem]:
        found: list[MediaItem] = []
        for asked in self.asked:
            if not self._in_jellyfin(asked):
                continue
            offer = asked.offer
            item_id = self._jellyfin_id(offer)
            found.append(
                MediaItem(
                    id=item_id,
                    kind=MediaKind.MOVIE if offer.kind is TitleKind.MOVIE else MediaKind.SERIES,
                    name=offer.title,
                    year=offer.year,
                    tmdb_id=offer.tmdb_id,
                    tvdb_id=offer.tvdb_id,
                    imdb_id=offer.imdb_id,
                    added_at=asked.at(IN_JELLYFIN),
                    url=f"{base_url}/web/#/details?id={item_id}",
                )
            )
            for episode in self._wanted_episodes(asked) if offer.kind is TitleKind.SERIES else ():
                found.append(
                    MediaItem(
                        id=jellyfin_id(
                            f"episode:{offer.tvdb_id}:{episode.season_number}:"
                            f"{episode.episode_number}"
                        ),
                        kind=MediaKind.EPISODE,
                        name=f"Folge {episode.episode_number}",
                        series_id=item_id,
                        series_name=offer.title,
                        season_number=episode.season_number,
                        episode_number=episode.episode_number,
                        added_at=asked.at(IN_JELLYFIN),
                    )
                )
        return found
