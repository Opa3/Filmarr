"""Interface for the indexer manager and the data it hands over.

Prowlarr holds the indexers and passes them on to Radarr and Sonarr. Filmarr searches nothing
through it: it reads which indexers deliver, which Prowlarr has blocked after failures and why,
how they did over a time, and whether Radarr and Sonarr are still connected. It can test
indexers, which is what a person does in Prowlarr to lift a block early.
"""

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from filmarr.integrations.base import ServiceAdapter


class IndexerProtocol(StrEnum):
    USENET = "usenet"
    TORRENT = "torrent"
    UNKNOWN = "unknown"


class IndexerPrivacy(StrEnum):
    """As Prowlarr calls it."""

    PUBLIC = "public"
    SEMI_PRIVATE = "semiPrivate"
    PRIVATE = "private"


class IndexerFailureKind(StrEnum):
    """What went wrong with an indexer, read from Prowlarr's log."""

    AUTH = "auth"
    """Credentials, cookie or API key of the indexer are no longer accepted."""
    RATE_LIMIT = "rate_limit"
    """The indexer, or a limit set in Prowlarr, allows no more requests for now."""
    PROTECTION = "protection"
    """A protection page in front of the site (Cloudflare, captcha)."""
    UNREACHABLE = "unreachable"
    """Prowlarr did not reach the site: network, name, time out, server error."""
    OTHER = "other"


class HealthLevel(StrEnum):
    OK = "ok"
    NOTICE = "notice"
    WARNING = "warning"
    ERROR = "error"


class HealthMessage(BaseModel):
    """One line of Prowlarr's own health check (System → Status)."""

    model_config = ConfigDict(frozen=True)

    source: str
    """Which check: ``IndexerStatusCheck``, ``ApplicationStatusCheck``, ..."""
    level: HealthLevel
    message: str
    wiki_url: str | None = None


class IndexerInfo(BaseModel):
    """One indexer in Prowlarr."""

    model_config = ConfigDict(frozen=True)

    id: int
    name: str
    """What the person called it in Prowlarr."""
    protocol: IndexerProtocol
    privacy: IndexerPrivacy | None = None
    enabled: bool
    priority: int | None = None
    """1 (first) to 50 (last), as Radarr and Sonarr take it over."""
    definition: str | None = None
    """What kind of indexer it is: ``Newznab``, ``Torznab`` or the name of a site."""
    added_at: datetime | None = None
    disabled_till: datetime | None = None
    """Until when Prowlarr does not use the indexer after failures. Only set while that lasts."""
    first_failure_at: datetime | None = None
    """The first failure of the current series. Prowlarr forgets it after a success."""
    last_failure_at: datetime | None = None
    failure_kind: IndexerFailureKind | None = None
    """Only for a blocked indexer, and only if Prowlarr's log still says why."""
    failure_message: str | None = None
    """Prowlarr's own words about the newest failure, without links."""

    @property
    def blocked(self) -> bool:
        return self.disabled_till is not None


class IndexerStats(BaseModel):
    """What an indexer did in a time, as Prowlarr counts it."""

    model_config = ConfigDict(frozen=True)

    indexer_id: int
    indexer_name: str
    queries: int = 0
    """Searches, from Radarr, Sonarr or a person, without the RSS polls."""
    failed_queries: int = 0
    rss_queries: int = 0
    failed_rss_queries: int = 0
    auth_queries: int = 0
    """Logins at the indexer."""
    failed_auth_queries: int = 0
    grabs: int = 0
    """Releases loaded through Prowlarr."""
    failed_grabs: int = 0
    average_response_time: timedelta | None = None
    average_grab_response_time: timedelta | None = None


class IndexerTestResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    indexer_id: int
    ok: bool
    """``False``: Prowlarr found an error. Warnings alone leave it ``True``."""
    messages: tuple[str, ...] = ()
    """What Prowlarr found, errors and warnings, in its own words without links."""


class ApplicationSyncLevel(StrEnum):
    """How Prowlarr keeps the indexers of an application in step."""

    DISABLED = "disabled"
    ADD_ONLY = "addOnly"
    FULL_SYNC = "fullSync"


class ApplicationInfo(BaseModel):
    """An application Prowlarr passes the indexers to: Radarr, Sonarr and others."""

    model_config = ConfigDict(frozen=True)

    id: int
    name: str
    implementation: str
    """``Radarr``, ``Sonarr``, ..."""
    sync_level: ApplicationSyncLevel | None = None
    base_url: str | None = None
    """Where Prowlarr reaches the application. Helps to tell which connection of Filmarr it is."""
    unavailable: bool = False
    """Prowlarr reports that it cannot reach the application (health check)."""


@runtime_checkable
class IndexerManager(ServiceAdapter, Protocol):
    """Prowlarr, from the side of Filmarr."""

    async def health(self) -> list[HealthMessage]:
        """Prowlarr's health check. Empty: nothing to report."""
        ...

    async def indexers(self) -> list[IndexerInfo]:
        """All indexers, with block and the reason of the newest failure."""
        ...

    async def stats(
        self, *, since: datetime | None = None, until: datetime | None = None
    ) -> list[IndexerStats]:
        """Counts per indexer between ``since`` and ``until``. ``None``: from the beginning,
        until now."""
        ...

    async def test_indexer(self, indexer_id: int) -> IndexerTestResult | None:
        """Let Prowlarr test one indexer, as the button in Prowlarr does. ``None``: there is no
        indexer with this id.

        A successful test lifts a block, a failed one makes the next block longer.
        """
        ...

    async def test_all_indexers(self) -> list[IndexerTestResult]:
        """Let Prowlarr test every enabled indexer. This can take minutes."""
        ...

    async def applications(self) -> list[ApplicationInfo]:
        """The applications Prowlarr passes the indexers to."""
        ...
