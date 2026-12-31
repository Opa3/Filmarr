"""Interface for media servers (Jellyfin): what has really arrived, who watches, and a scan.

The media server is the end of the way of a title. This interface answers "is it there?",
"what is new?", "who is watching?" and "who has seen what?", and it can ask the server to look
at its folders again. Apart from that scan nothing here changes anything at the media server.

Ids of other services follow the shared rules: ``tmdb_id``, ``tvdb_id``, ``imdb_id``. They are
always the ids of the entry itself. For an episode they are the ids of the episode, not of its
series; the series is reached through ``series_id``.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from filmarr.integrations.base import IntegrationResponseError, ServiceAdapter, ServiceStatus

DEFAULT_PAGE_SIZE = 200
MAX_PAGE_SIZE = 500
"""No listing returns more entries than this in one call, whatever ``limit`` asks for."""


class MediaNotFoundError(IntegrationResponseError):
    """The media server knows no entry, library or account with this id."""


class MediaKind(StrEnum):
    """What an entry is. ``movie`` and ``series`` are the kinds of a title in Filmarr."""

    MOVIE = "movie"
    SERIES = "series"
    EPISODE = "episode"
    OTHER = "other"
    """Anything else: music, live TV or a trailer in a session, a season asked for by its id."""


class LibraryKind(StrEnum):
    """The type of a library, in the words of Jellyfin."""

    MOVIES = "movies"
    SERIES = "tvshows"
    MUSIC = "music"
    MUSIC_VIDEOS = "musicvideos"
    HOME_VIDEOS = "homevideos"
    BOX_SETS = "boxsets"
    BOOKS = "books"
    MIXED = "mixed"
    """Films and series side by side. Jellyfin writes "mixed" or no type at all."""
    UNKNOWN = "unknown"
    """A type this version of Filmarr does not know."""


class PlayMethod(StrEnum):
    """How a playback reaches the device, in the words of Jellyfin's dashboard."""

    DIRECT_PLAY = "DirectPlay"
    """The file goes out as it is."""
    REMUX = "Remux"
    """Picture and sound are copied into another container. Costs next to nothing."""
    DIRECT_STREAM = "DirectStream"
    """The picture is copied, the sound is converted."""
    TRANSCODE = "Transcode"
    """The picture is converted. This is what loads the server."""


class MediaEventKind(StrEnum):
    """Events of the media server that Filmarr reads, in the words of Jellyfin's webhook plugin."""

    ITEM_ADDED = "ItemAdded"
    PLAYBACK_START = "PlaybackStart"
    PLAYBACK_STOP = "PlaybackStop"


class ActivityKind(StrEnum):
    """Lines of the activity log that Filmarr reads, in the words of Jellyfin."""

    PLAYBACK_START = "VideoPlayback"
    """Somebody started a film or an episode."""
    PLAYBACK_STOP = "VideoPlaybackStopped"
    """Somebody stopped watching it, at the end or before."""
    OTHER = "other"
    """Anything else: logins, music, changed settings, finished tasks."""


class ScanResult(StrEnum):
    """How the last scan of all libraries ended, in the words of Jellyfin's scheduled tasks."""

    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"
    """Somebody stopped it, or a new one took its place."""
    ABORTED = "Aborted"
    """The server was stopped while it ran."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)


class MediaServerStatus(ServiceStatus):
    """``ServiceStatus`` with the id the server gives itself."""

    server_id: str | None = None
    """Part of every link into the web UI of the server."""


class MediaLibrary(_Model):
    id: str
    """Pass it as ``library_id`` to list or scan only this library."""
    name: str
    kind: LibraryKind
    locations: tuple[str, ...] = ()
    """Folders of the library as the media server sees them."""


class MediaItem(_Model):
    """A film, a series or an episode as the media server has it."""

    id: str
    """Id at the media server."""
    kind: MediaKind
    name: str
    year: int | None = None
    """Year of production. An episode in a webhook message carries the year of its series."""
    tmdb_id: int | None = None
    tvdb_id: int | None = None
    imdb_id: str | None = None
    added_at: datetime | None = None
    """When the entry arrived at the media server."""
    runtime: timedelta | None = None
    path: str | None = None
    """File or folder as the media server sees it. Other services may see another mount."""
    size_bytes: int | None = None
    """Size of its files, every version counted. Only where it was asked for (``sizes``)."""
    url: str | None = None
    """Opens the entry in the web UI of the media server."""

    # Episodes only.
    series_id: str | None = None
    series_name: str | None = None
    season_number: int | None = None
    """0 is the season of the specials."""
    episode_number: int | None = None
    episode_number_end: int | None = None
    """Last number, if one file holds several episodes."""


class Page[T](_Model):
    """One page of a listing."""

    items: tuple[T, ...]
    start: int
    """Position of the first entry of this page in the whole listing."""
    total: int
    """Entries in the whole listing."""

    @property
    def next_start(self) -> int | None:
        """``start`` for the next page, ``None`` after the last one."""
        end = self.start + len(self.items)
        return end if self.items and end < self.total else None


async def collect_pages[T](
    fetch: Callable[[int], Awaitable[Page[T]]], *, max_pages: int = 500
) -> list[T]:
    """All entries of a paged call, page by page.

    ``await collect_pages(lambda start: server.list_items(MediaKind.MOVIE, start=start))``

    Stops after ``max_pages`` pages, so a list that grows while it is read cannot keep the
    caller busy forever. An entry can come twice if the list changed in between.
    """
    items: list[T] = []
    start = 0
    for _ in range(max_pages):
        page = await fetch(start)
        items.extend(page.items)
        if page.next_start is None:
            break
        start = page.next_start
    return items


class PlaybackSession(_Model):
    """Somebody is watching something right now."""

    id: str
    user_id: str | None = None
    user_name: str | None = None
    item: MediaItem
    device: str | None = None
    """Name of the device, for example "Wohnzimmer TV"."""
    client: str | None = None
    """The app, for example "Jellyfin Android TV"."""
    position: timedelta | None = None
    progress: float | None = None
    """0.0 to 1.0, ``None`` if the length is unknown."""
    paused: bool = False
    method: PlayMethod | None = None
    bitrate: int | None = None
    """Bits per second of what is sent: the converted stream, else the file."""
    remote: bool | None = None
    """The player is outside the home network, by the address the server sees."""
    transcode_reasons: tuple[str, ...] = ()
    """Why the server converts, in Jellyfin's words. Empty: it does not, or it says nothing."""
    last_activity_at: datetime | None = None


class MediaUser(_Model):
    """An account at the media server."""

    id: str
    name: str
    last_login_at: datetime | None = None
    last_activity_at: datetime | None = None
    is_admin: bool = False
    is_disabled: bool = False


class WatchState(_Model):
    """What one account has seen of one entry."""

    user_id: str
    item: MediaItem
    played: bool = False
    """Film or episode: watched to the end at least once.

    Series: every episode that is there, and at least one is there.
    """
    play_count: int = 0
    """How often a film or an episode was played. Always 0 for a series, see the episodes."""
    last_played_at: datetime | None = None
    """For a series: when one of its episodes was played last."""
    position: timedelta | None = None
    """Where the account stopped, if it has not finished."""
    episodes_total: int | None = None
    """Series only: episodes that are there."""
    episodes_unplayed: int | None = None
    """Series only: how many of them the account has not seen."""


class ActivityEntry(_Model):
    """One line of the activity log of the media server (the dashboard's "Aktivität")."""

    id: int
    """Grows with every line. Two readings of the log can overlap: compare by it."""
    kind: ActivityKind
    type: str
    """The type as the server writes it, also for ``ActivityKind.OTHER``."""
    at: datetime
    user_id: str | None = None
    item_id: str | None = None
    """The film or episode of a playback. Its name and series come from ``get_item``."""
    text: str = ""
    """The sentence the dashboard shows, in the language of the server. Device and app of a
    playback stand only in it; it is not meant to be read by a program."""


class MediaServerEvent(_Model):
    """Something the media server reported by itself (webhook)."""

    kind: MediaEventKind
    item: MediaItem
    occurred_at: datetime | None = None
    """``None`` if the message carries no readable time; then it is "now"."""
    server_id: str | None = None

    # Playback only.
    user_id: str | None = None
    user_name: str | None = None
    device: str | None = None
    client: str | None = None
    position: timedelta | None = None
    played_to_completion: bool | None = None
    """Only when a playback stopped: it was watched to the end."""


class LibraryScan(_Model):
    """Where the scan of all libraries stands: the one of ``scan()``, of the server's own
    schedule or of its dashboard, there is only one."""

    running: bool
    progress: float | None = None
    """0.0 to 1.0 while it runs, ``None`` if the server does not say. The share of folders looked
    at, not of the time: the last percent can take as long as the first ones."""
    finished_at: datetime | None = None
    """When the last scan ended, by the clock of the server. ``None``: there was none yet."""
    result: ScanResult | None = None
    """How that last scan ended."""


class MediaServer(ServiceAdapter, Protocol):
    """What Filmarr needs from a media server.

    All methods except ``status`` raise the errors of ``integrations.base``; an id the server
    does not know raises ``MediaNotFoundError`` where no other answer is described.
    """

    async def status(self) -> MediaServerStatus: ...

    async def list_libraries(self) -> list[MediaLibrary]: ...

    async def list_items(
        self,
        kind: MediaKind,
        *,
        start: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
        library_id: str | None = None,
        sizes: bool = False,
    ) -> Page[MediaItem]:
        """One page of all films, series or episodes that are really there, oldest arrival first.

        Follow ``next_start`` until it is ``None``. What arrives while the pages are read
        usually lands behind the last page. If the library changes in between, an entry can
        come twice or, after a deletion, slip past: match by ``id`` and let the next run pick
        up the rest. Episodes carry their ``series_id``, which makes this the cheapest way to
        read a whole library. ``kind`` is ``MOVIE``, ``SERIES`` or ``EPISODE``.

        ``sizes`` asks for the size of the files too. It costs the server an extra look per
        entry, so ask only where it is needed. A series has no size of its own.
        """
        ...

    async def list_episodes(self, series_id: str, *, sizes: bool = False) -> list[MediaItem]:
        """All episodes of one series that are really there, in the order of the series.
        ``sizes`` as in ``list_items``."""
        ...

    async def get_item(self, item_id: str) -> MediaItem | None:
        """The entry with this id. ``None`` if the server has none, or no file for it."""
        ...

    async def find_titles(
        self,
        kind: MediaKind,
        names: Sequence[str],
        *,
        tmdb_id: int | None = None,
        tvdb_id: int | None = None,
        imdb_id: str | None = None,
    ) -> list[MediaItem]:
        """The film or series with one of these ids, without reading the whole library.

        The server cannot be asked for an id of TMDB, TVDB or IMDb. It is searched by name,
        one name after the other (title, original title, ...), and every hit of the first name
        that finds one of the ids is returned: usually one, two if the title is there twice.
        Empty if no name leads to it, which does not prove that the title is missing: the
        server may know it under another name. ``list_items`` is the complete answer.
        """
        ...

    async def recently_added(self, *, limit: int = 20) -> list[MediaItem]:
        """The films and episodes that arrived last, newest first."""
        ...

    async def list_sessions(self) -> list[PlaybackSession]:
        """Who is watching right now. Devices that are only connected are left out."""
        ...

    async def list_users(self) -> list[MediaUser]: ...

    async def watch_state(self, user_id: str, item_id: str) -> WatchState | None:
        """What this account has seen of a film, a series or an episode.

        ``None`` if the server has no such entry or the account may not see it. An account
        the server does not know raises ``MediaNotFoundError``.
        """
        ...

    async def list_watched(
        self, user_id: str, *, start: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[WatchState]:
        """One page of the films and episodes this account has finished, last played first.

        An account the server does not know raises ``MediaNotFoundError``.
        """
        ...

    async def list_started(
        self, user_id: str, *, start: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[WatchState]:
        """One page of the films and episodes this account started and has not finished,
        last played first. ``position`` says how far it got.

        Together with ``list_watched`` this is "last played per title" for a whole library in
        a few calls. A playback stopped in its first minutes leaves no position behind and is
        in neither list. An account the server does not know raises ``MediaNotFoundError``.
        """
        ...

    async def activity_log(
        self, since: datetime, *, start: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[ActivityEntry]:
        """One page of the lines of the activity log that belong to an account, from ``since``
        on, newest first.

        The server keeps the log only for a while (Jellyfin: a setting of the server). New
        lines come in at the top while the pages are read, so a line can come twice: compare
        by ``id``.
        """
        ...

    async def scan(self, library_id: str | None = None) -> None:
        """Ask the server to look for new and changed files, in one library or in all.

        Returns as soon as the server accepted the request; the scan runs in the background.
        A scan of all libraries that is already running is stopped and begins again from the
        start: ask ``scan_state`` first.
        """
        ...

    async def scan_state(self) -> LibraryScan:
        """Whether the server scans all its libraries right now, how far it is, and how the
        last scan ended. A scan of a single library (``scan`` with an id) is not in it."""
        ...

    async def refresh_item(self, item_id: str) -> None:
        """Ask the server to look at one entry again, for a series including new episodes.

        Returns as soon as the server accepted the request.
        """
        ...

    def item_url(self, item_id: str, *, server_id: str | None = None) -> str:
        """Link that opens an entry in the web UI of the server. ``MediaItem.url`` is this."""
        ...

    def parse_webhook(self, payload: Mapping[str, Any]) -> MediaServerEvent | None:
        """Read a message the server sent by itself.

        ``None`` for a message Filmarr has no use for (another event, music, ...). Raises
        ``IntegrationResponseError`` if it is one of the events of ``MediaEventKind`` but does
        not say which entry it is about.
        """
        ...
