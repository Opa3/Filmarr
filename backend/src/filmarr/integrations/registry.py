"""Builds the adapter for a connection.

Every kind of service has a fixed place for its adapter module. The module is imported only
when an adapter is built, so this file never changes when an adapter arrives: until then
``build_adapter`` raises ``AdapterNotAvailableError`` for that kind.
"""

from importlib import import_module
from importlib.util import find_spec
from typing import cast

import httpx

from filmarr.integrations.base import ConnectionConfig, ServiceAdapter, ServiceKind
from filmarr.logging import register_secret

ADAPTER_MODULES: dict[ServiceKind, str] = {
    ServiceKind.RADARR: "filmarr.integrations.managers.radarr",
    ServiceKind.SONARR: "filmarr.integrations.managers.sonarr",
    ServiceKind.SEERR: "filmarr.integrations.portal.seerr",
    ServiceKind.JELLYFIN: "filmarr.integrations.mediaserver.jellyfin",
    ServiceKind.BAZARR: "filmarr.integrations.subtitles.bazarr",
    ServiceKind.SABNZBD: "filmarr.integrations.download_clients.sabnzbd",
    ServiceKind.QBITTORRENT: "filmarr.integrations.download_clients.qbittorrent",
    ServiceKind.PROWLARR: "filmarr.integrations.indexers.prowlarr",
    ServiceKind.TDARR: "filmarr.integrations.transcoder.tdarr",
}
"""Where the adapter of each kind lives. Each module offers ``build(config, *, transport)``."""


class AdapterNotAvailableError(LookupError):
    """This version of Filmarr has no adapter for the kind of service yet."""

    def __init__(self, kind: ServiceKind) -> None:
        self.kind = kind
        super().__init__(f"no adapter for {kind.value} in this version of Filmarr")


def adapter_available(kind: ServiceKind) -> bool:
    """Whether ``build_adapter`` can build this kind, without importing the adapter."""
    try:
        return find_spec(ADAPTER_MODULES[kind]) is not None
    except ModuleNotFoundError:
        # The package of the adapter (for example ``integrations.managers``) is not there yet.
        return False


def build_adapter(
    config: ConnectionConfig, transport: httpx.AsyncBaseTransport | None = None
) -> ServiceAdapter:
    """The adapter for this connection. Use it as ``async with build_adapter(config) as x:``.

    ``transport`` is for tests: an ``httpx.MockTransport`` that plays the service.
    """
    if not adapter_available(config.kind):
        raise AdapterNotAvailableError(config.kind)
    # Whatever an adapter does with them, the credentials never reach a log line.
    for secret in (config.api_key, config.password):
        if secret is not None:
            register_secret(secret.get_secret_value())
    module = import_module(ADAPTER_MODULES[config.kind])
    build = getattr(module, "build", None)
    if build is None:
        raise TypeError(f"{module.__name__} offers no build(config, *, transport)")
    return cast(ServiceAdapter, build(config, transport=transport))
