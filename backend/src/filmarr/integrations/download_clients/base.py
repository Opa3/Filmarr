"""Interface for download clients and the data they hand over.

Filmarr adds no downloads, Radarr and Sonarr do. The adapters read what is in the client, so
the rest of Filmarr can show progress and tell what is stuck, and they steer single downloads.

Both clients are shared with other applications and with downloads added by hand. Reading may
look at everything. Every call that changes a download takes the categories that belong to
Radarr and Sonarr and never touches anything outside of them. The caller passes the categories,
the adapter does not read them from the connection.
"""

import re
from collections.abc import Collection
from datetime import datetime, timedelta
from enum import StrEnum
from typing import ClassVar, Protocol, runtime_checkable
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from filmarr.integrations.base import ServiceAdapter


class InvalidDownloadIdError(ValueError):
    """An id the client cannot have handed out, passed to a call that changes something.

    The adapter refuses it before it sends a call that would take it for something else: the
    clients also understand ``all`` and lists where they expect one id.
    """


class DownloadProtocol(StrEnum):
    USENET = "usenet"
    TORRENT = "torrent"


class DownloadState(StrEnum):
    """One state for both kinds of client. The client's own word is ``Download.client_state``."""

    QUEUED = "queued"
    """Waits for its turn in the client."""
    DOWNLOADING = "downloading"
    STALLED = "stalled"
    """A torrent that wants to download but gets no data: nobody connected has what is missing."""
    PAUSED = "paused"
    """Stopped before it was complete, by a person or by the client."""
    PROCESSING = "processing"
    """The client is busy with the download without loading it: it checks, repairs, unpacks or
    moves the files. ``Download.stage`` says which."""
    SEEDING = "seeding"
    """Complete, the files are final and still shared with others (torrents)."""
    COMPLETED = "completed"
    """Complete and at rest."""
    ERROR = "error"
    """Failed or broken. ``Download.error`` says why."""


class DownloadStage(StrEnum):
    """What the client does with a download apart from loading it."""

    VERIFYING = "verifying"
    REPAIRING = "repairing"
    """Usenet: missing parts are rebuilt from repair files, or more repair files are loaded."""
    UNPACKING = "unpacking"
    MOVING = "moving"
    SCRIPT = "script"
    """Usenet: a post-processing script of the client runs."""


class ConnectionState(StrEnum):
    """Whether the client itself reaches the network, as its status bar shows it."""

    CONNECTED = "connected"
    FIREWALLED = "firewalled"
    """Reaches others, but others cannot reach it. Downloads still run, often slower."""
    DISCONNECTED = "disconnected"
    """No network, for example because the VPN in front of the client is down."""
    UNKNOWN = "unknown"


class TorrentDetails(BaseModel):
    """What only a torrent has."""

    model_config = ConfigDict(frozen=True)

    seeders: int | None = None
    """Seeds the client is connected to."""
    seeders_total: int | None = None
    """Seeds in the swarm as the tracker counts them. ``None``: the tracker did not say."""
    leechers: int | None = None
    """Other downloaders the client is connected to."""
    leechers_total: int | None = None
    availability: float | None = None
    """Copies of the torrent the connected peers hold together. Below 1.0 the download cannot
    finish with them."""
    ratio: float | None = None
    """Uploaded divided by downloaded."""
    upload_speed: int | None = None
    """Bytes per second."""
    seeding_time: timedelta | None = None
    """How long the torrent has been seeded since it was complete."""
    content_path: str | None = None
    """Where the client keeps the files: the folder of the torrent, or its one file."""
    last_activity_at: datetime | None = None
    """When data was last downloaded or uploaded."""
    downloaded_bytes: int | None = None
    """Loaded in all, as the client counts it (more than the size after a re-check)."""
    uploaded_bytes: int | None = None
    """Shared with others in all."""


class UsenetDetails(BaseModel):
    """What only a Usenet job has."""

    model_config = ConfigDict(frozen=True)

    labels: tuple[str, ...] = ()
    """What the client notes on a waiting job, in its own words: ``DUPLICATE``, ``ENCRYPTED``,
    ``TOO LARGE``, ``PROPAGATING 12 min``. Often the reason why a job is paused."""
    action: str | None = None
    """What the client says it is doing with the job right now, as it shows it itself."""
    can_retry: bool = False
    """A failed job the client can try again (``UsenetClient.retry``)."""


class Download(BaseModel):
    """One download in a client."""

    model_config = ConfigDict(frozen=True)

    download_id: str
    """Exactly what Radarr and Sonarr call ``downloadId``: for qBittorrent the info hash in upper
    case, for SABnzbd the ``nzo_id``. Compare without regard to case (``download_key``)."""
    protocol: DownloadProtocol
    name: str
    """As the client shows it. A link in it that can carry credentials is cut down to its host
    (``without_link_secrets``)."""
    category: str = ""
    """Empty: the download has no category."""
    state: DownloadState
    client_state: str
    """The state in the words of the client (``stalledDL``, ``Repairing``)."""
    stage: DownloadStage | None = None
    progress: float = Field(ge=0.0, le=1.0)
    """How much of the data is loaded. A failed Usenet job reports 0.0."""
    size_bytes: int | None = None
    remaining_bytes: int | None = None
    download_speed: int | None = None
    """Bytes per second. ``None``: the client does not say it per download (SABnzbd, see
    ``ClientOverview.download_speed``)."""
    eta: timedelta | None = None
    """Until the download is complete, as the client estimates it. ``None``: unknown."""
    added_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    """Why it failed or is broken, in the words of the client. Never contains credentials."""
    torrent: TorrentDetails | None = None
    usenet: UsenetDetails | None = None


class ClientOverview(BaseModel):
    """The client as a whole."""

    model_config = ConfigDict(frozen=True)

    download_speed: int = 0
    """Bytes per second, all downloads together."""
    upload_speed: int | None = None
    """Bytes per second. ``None``: the client does not upload (Usenet)."""
    paused: bool = False
    """The client as a whole is paused: nothing is loaded until someone resumes it. qBittorrent
    has no such switch and always answers ``False``."""
    pause_ends_in: timedelta | None = None
    """A pause that ends by itself after this time. ``None``: it lasts until someone resumes."""
    free_space_bytes: int | None = None
    """Free space where the client writes. With several folders the smallest value."""
    total_space_bytes: int | None = None
    """Size of the disk ``free_space_bytes`` belongs to. ``None``: the client does not say
    (qBittorrent)."""
    connection: ConnectionState = ConnectionState.UNKNOWN


def download_key(download_id: str) -> str:
    """The form in which download ids are compared and used as keys.

    Radarr and Sonarr write the info hash of a torrent in upper case, qBittorrent in lower case.
    """
    return download_id.strip().casefold()


def category_names(categories: Collection[str] | None) -> frozenset[str] | None:
    """The categories of a reading call as a set. ``None`` stays ``None``: no limit.

    A single name passed as a plain string counts as that one name, not as its letters.
    """
    if categories is None:
        return None
    if isinstance(categories, str):
        categories = (categories,)
    return frozenset(name.strip() for name in categories)


def required_categories(categories: Collection[str]) -> frozenset[str]:
    """The categories a changing call may touch.

    Raises ``ValueError`` if the call names none: without a category it could hit the downloads
    of other applications.
    """
    named = frozenset(name for name in category_names(categories) or () if name)
    if not named:
        raise ValueError("a category is required")
    return named


_LINK = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def without_link_secrets(text: str) -> str:
    """``text`` with every link that can carry credentials cut down to its host.

    A client names a download it could not fetch after the link it came from, and such links
    carry the API key of an indexer. A link with neither a query nor a user name stays as it
    is, like the links to its manual that a client puts into its messages.
    """

    def cut(match: re.Match[str]) -> str:
        link = match.group(0)
        try:
            parts = urlsplit(link)
            host = parts.hostname or ""
        except ValueError:
            return "[link]"
        if not parts.query and "@" not in parts.netloc:
            return link
        return f"{parts.scheme}://{host}/[...]"

    return _LINK.sub(cut, text)


@runtime_checkable
class DownloadClient(ServiceAdapter, Protocol):
    """A download client. Reading sees every download, changing only the given categories."""

    protocol: ClassVar[DownloadProtocol]

    async def downloads(self, *, categories: Collection[str] | None = None) -> list[Download]:
        """The downloads in the client, in its own order.

        ``categories`` limits the answer to these categories. ``None`` means everything, also
        the downloads of other applications. An empty collection means nothing.
        """
        ...

    async def get(
        self, download_id: str, *, categories: Collection[str] | None = None
    ) -> Download | None:
        """One download, or ``None`` if the client does not have it (in ``categories``)."""
        ...

    async def overview(self) -> ClientOverview:
        """Speed, pause, free space and connection of the client as a whole."""
        ...

    async def pause(self, download_id: str, *, categories: Collection[str]) -> bool:
        """Stop one download. ``False``: no download with this id in ``categories`` that could
        be paused, nothing was changed."""
        ...

    async def resume(self, download_id: str, *, categories: Collection[str]) -> bool:
        """Start a stopped download again. ``False``: nothing was changed, see ``pause``."""
        ...

    async def remove(
        self, download_id: str, *, categories: Collection[str], delete_files: bool = False
    ) -> bool:
        """Take one download out of the client. ``False``: it is not in ``categories``, nothing
        was changed.

        The files stay unless ``delete_files`` is set. What the client then deletes depends on
        the client: see the adapter.
        """
        ...

    async def pause_all(self, *, categories: Collection[str]) -> int:
        """Stop every download of ``categories`` that is still loading or waiting. Finished
        downloads keep seeding. Returns how many were stopped."""
        ...

    async def resume_all(self, *, categories: Collection[str]) -> int:
        """Start every paused, unfinished download of ``categories`` again. Returns how many
        were started."""
        ...


@runtime_checkable
class UsenetClient(DownloadClient, Protocol):
    """What a Usenet client can do beyond ``DownloadClient``."""

    async def retry(self, download_id: str, *, categories: Collection[str]) -> str | None:
        """Try a failed job again. Returns the id the job has from now on, which can differ
        from the old one. ``None``: no failed job with this id in ``categories``."""
        ...

    async def pause_queue(self) -> None:
        """Pause the client as a whole (``ClientOverview.paused``).

        This is the one call that reaches beyond the categories: the jobs of other applications
        wait as well. Nothing is lost by it.
        """
        ...

    async def resume_queue(self) -> None:
        """End the pause of the client as a whole, whoever set it."""
        ...
