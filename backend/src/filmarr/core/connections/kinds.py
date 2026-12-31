"""The catalog of the kinds of service: what each needs to connect, and what Filmarr knows.

API and web UI read it from here (``GET /api/v1/connections/kinds``), so a kind is described in
one place. What Filmarr uses a service for and where its API key is shown are texts of the web
UI and live there.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError

from filmarr.integrations.base import ServiceKind


class Authentication(StrEnum):
    """How Filmarr proves itself to a service."""

    API_KEY = "api_key"
    """An API key, always needed."""
    API_KEY_OR_LOGIN = "api_key_or_login"
    """An API key or a user name and password; none at all if the service lets Filmarr in
    without (qBittorrent: an address on its allow list)."""
    API_KEY_OPTIONAL = "api_key_optional"
    """An API key if the service asks for one (Tdarr with authentication switched on)."""


def _categories(value: list[str]) -> list[str]:
    seen: dict[str, None] = {}
    for entry in value:
        name = entry.strip()
        if name and name.casefold() not in {known.casefold() for known in seen}:
            seen[name] = None
    return list(seen)


class NoOptions(BaseModel):
    """A kind without options of its own."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class DownloadClientOptions(BaseModel):
    """Options of SABnzbd and qBittorrent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    categories: Annotated[list[str], AfterValidator(_categories)] = []
    """The categories of the client that belong to films and series. Filmarr leaves all others
    alone. Empty: the categories Radarr and Sonarr have entered for this client."""


@dataclass(frozen=True)
class KindInfo:
    kind: ServiceKind
    label: str
    """The name of the service, also the name of a new connection."""
    authentication: Authentication
    default_port: int
    """The port the service uses unless someone changed it, for the form in the web UI."""
    options: type[BaseModel]
    webhooks: bool
    """The service can tell Filmarr about changes (``POST /api/hooks/<kind>``), and the adapter
    reads its messages."""
    installs_webhook: bool = False
    """Filmarr can enter its webhook in the service itself (Radarr, Sonarr, Seerr). Jellyfin's
    webhook plugin is set up by hand."""
    add_on: bool = False
    """A tool for an optional feature: without it, nothing is reported as missing."""


KINDS: tuple[KindInfo, ...] = (
    KindInfo(
        ServiceKind.SEERR,
        "Seerr",
        Authentication.API_KEY,
        5055,
        NoOptions,
        webhooks=True,
        installs_webhook=True,
    ),
    KindInfo(
        ServiceKind.RADARR,
        "Radarr",
        Authentication.API_KEY,
        7878,
        NoOptions,
        webhooks=True,
        installs_webhook=True,
    ),
    KindInfo(
        ServiceKind.SONARR,
        "Sonarr",
        Authentication.API_KEY,
        8989,
        NoOptions,
        webhooks=True,
        installs_webhook=True,
    ),
    KindInfo(
        ServiceKind.SABNZBD,
        "SABnzbd",
        Authentication.API_KEY,
        8080,
        DownloadClientOptions,
        webhooks=False,
    ),
    KindInfo(
        ServiceKind.QBITTORRENT,
        "qBittorrent",
        Authentication.API_KEY_OR_LOGIN,
        8080,
        DownloadClientOptions,
        webhooks=False,
    ),
    KindInfo(
        ServiceKind.PROWLARR, "Prowlarr", Authentication.API_KEY, 9696, NoOptions, webhooks=False
    ),
    KindInfo(
        ServiceKind.JELLYFIN, "Jellyfin", Authentication.API_KEY, 8096, NoOptions, webhooks=True
    ),
    KindInfo(ServiceKind.BAZARR, "Bazarr", Authentication.API_KEY, 6767, NoOptions, webhooks=False),
    KindInfo(
        ServiceKind.TDARR,
        "Tdarr",
        Authentication.API_KEY_OPTIONAL,
        8266,
        NoOptions,
        webhooks=False,
        add_on=True,
    ),
)
"""Every kind, in the order the web UI shows them."""

_BY_KIND = {info.kind: info for info in KINDS}


def kind_info(kind: ServiceKind) -> KindInfo:
    return _BY_KIND[kind]


def position(kind: ServiceKind) -> int:
    """Where the kind stands in ``KINDS``, for sorting."""
    return KINDS.index(_BY_KIND[kind])


class InvalidOptionsError(ValueError):
    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__("; ".join(f"{field}: {reason}" for field, reason in errors.items()))
        self.errors = errors
        """Field (``categories``, ``categories.0``) and reason."""


def check_options(kind: ServiceKind, options: Mapping[str, Any]) -> dict[str, Any]:
    """The options of a kind in their stored form. Raises ``InvalidOptionsError``."""
    try:
        model = kind_info(kind).options.model_validate(dict(options))
    except ValidationError as error:
        raise InvalidOptionsError(
            {
                ".".join(str(part) for part in entry["loc"]) or "options": entry["msg"]
                for entry in error.errors()
            }
        ) from None
    return model.model_dump(mode="json")
