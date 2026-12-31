"""The contract shared by all service adapters, and the errors they raise.

An adapter module offers::

    def build(config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None)

and returns an object that satisfies ``ServiceAdapter``. ``registry.build_adapter`` finds the
module by the kind of the connection. ``transport`` exists for tests (``httpx.MockTransport``).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from types import TracebackType
from typing import Any, ClassVar, Protocol, Self

from pydantic import BaseModel, SecretStr


class ServiceKind(StrEnum):
    RADARR = "radarr"
    SONARR = "sonarr"
    SEERR = "seerr"
    JELLYFIN = "jellyfin"
    BAZARR = "bazarr"
    SABNZBD = "sabnzbd"
    QBITTORRENT = "qbittorrent"
    PROWLARR = "prowlarr"
    TDARR = "tdarr"


@dataclass(frozen=True)
class ConnectionConfig:
    """One stored connection, as an adapter gets it. Secrets are already decrypted."""

    id: int
    kind: ServiceKind
    name: str
    """What the person called it: "Radarr", "Radarr 4K", ..."""
    base_url: str
    """How Filmarr reaches the service."""
    api_key: SecretStr | None = None
    username: str | None = None
    """qBittorrent."""
    password: SecretStr | None = None
    public_url: str | None = None
    """For links a person clicks. Falls back to ``base_url``, see ``link_url``."""
    options: Mapping[str, Any] = field(default_factory=dict)
    """Per kind, described with each adapter."""

    @property
    def link_url(self) -> str:
        """Address for links in the web UI and in messages."""
        return (self.public_url or self.base_url).rstrip("/")


class ServiceStatus(BaseModel):
    """Answer to "is this service there and do the credentials work?"."""

    ok: bool
    version: str | None = None
    instance_name: str | None = None
    message: str = ""
    """Shown in the UI, never contains credentials."""
    auth_failed: bool = False
    """``ok`` is ``False`` because the service refused access (credentials, an address it does
    not let in), not because it could not be reached. Trying again does not help until the
    connection is changed."""

    @classmethod
    def failed(
        cls, error: "IntegrationError", *, message: str | None = None, version: str | None = None
    ) -> Self:
        """The answer of ``status()`` when checking ran into ``error``."""
        return cls(
            ok=False,
            version=version,
            message=str(error) if message is None else message,
            auth_failed=isinstance(error, IntegrationAuthError),
        )


class ServiceAdapter(Protocol):
    """What every service adapter can do, whatever else its own interface offers.

    ``status`` never raises for "not reachable" or "wrong credentials": it answers with
    ``ok=False`` and a message. All other methods raise the errors below.
    """

    kind: ClassVar[ServiceKind]

    async def status(self) -> ServiceStatus: ...

    async def aclose(self) -> None: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


class IntegrationError(Exception):
    """Base class for all errors raised by adapters.

    Messages are shown in the UI and must never contain credentials. ``status_code`` is the HTTP
    status that caused the error, if there was one, so adapters can tell "not found" from
    "rate limited" without parsing the message.
    """

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class IntegrationUnavailableError(IntegrationError):
    """The system could not be reached (network error, timeout, 5xx). Worth retrying."""


class IntegrationRateLimitError(IntegrationUnavailableError):
    """The system asks to wait (HTTP 429). ``retry_after`` is how long, if it said so."""

    def __init__(
        self, message: str, *, status_code: int | None = None, retry_after: timedelta | None = None
    ) -> None:
        super().__init__(message, status_code=status_code)
        self.retry_after = retry_after


class IntegrationAuthError(IntegrationError):
    """The system rejected the credentials (401/403). Retrying does not help."""


class IntegrationResponseError(IntegrationError):
    """The system answered, but not in the expected way."""
