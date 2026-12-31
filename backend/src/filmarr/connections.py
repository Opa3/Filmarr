"""The one place that builds adapters from the stored connections.

Everything else in Filmarr that talks to a service starts here::

    from filmarr.connections import NoConnectionError, get_connections

    connections = get_connections(context)            # one per application
    try:
        async with connections.radarr() as radarr:     # a MovieManager, closed afterwards
            movies = await radarr.movies()
    except NoConnectionError:
        ...                                            # no Radarr, or it is switched off

``config(kind)`` gives the connection of a kind without building anything,
``webhooks.subscribe(receiver, kind)`` hears about incoming webhooks
(``core/connections/hooks.py``). There is one instance of every service, so a kind names
exactly one connection. See ``docs/verbindungen.md``.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import httpx
import httpx2
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr import __version__
from filmarr.context import AppContext
from filmarr.core.ai.service import AiNotConfiguredError
from filmarr.core.connections.hooks import (
    WEBHOOK_NAME,
    WEBHOOK_USER,
    IncomingWebhook,
    WebhookHub,
    WebhookPayload,
    sender_is_authorized,
)
from filmarr.core.connections.kinds import kind_info
from filmarr.core.connections.state import CheckOutcome, apply_check, is_due
from filmarr.core.connections.store import (
    UnreadableCredentialsError,
    connection_of_kind,
    note_webhook,
    to_config,
    webhook_secret,
)
from filmarr.core.crypto import SecretCipher
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.ai import OPENAI_COMPATIBLE_PROVIDERS, AiProvider, AiSettings
from filmarr.core.settings.sections.audioarr import AudioarrSettings
from filmarr.core.settings.sections.updates import UpdatesSettings
from filmarr.core.updates import REPOSITORY, UpdateChecker
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.integrations.ai.claude import ClaudeClient
from filmarr.integrations.ai.gemini import GeminiClient
from filmarr.integrations.ai.ollama import OLLAMA_CLOUD_URL, OllamaClient
from filmarr.integrations.ai.openai_compat import PRESETS, OpenAiCompatibleClient
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationError,
    ServiceAdapter,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.companion.audioarr import AudioarrClient
from filmarr.integrations.download_clients.base import DownloadClient, UsenetClient
from filmarr.integrations.github.releases import GithubReleases
from filmarr.integrations.indexers.base import IndexerManager
from filmarr.integrations.managers.base import (
    MediaManager,
    MovieManager,
    SeriesManager,
    WebhookSpec,
)
from filmarr.integrations.mediaserver.base import MediaServer
from filmarr.integrations.portal.base import PortalRefusedError, RefusalReason, RequestPortal
from filmarr.integrations.registry import (
    AdapterNotAvailableError,
    adapter_available,
    build_adapter,
)
from filmarr.integrations.subtitles.base import SubtitleManager
from filmarr.integrations.transcoder.base import Transcoder

__all__ = [
    "AdapterNotAvailableError",
    "CheckOutcome",
    "Companions",
    "Connections",
    "NoConnectionError",
    "WebhookInstall",
    "WebhookTarget",
    "adapter_available",
    "build_ai_client",
    "build_releases",
    "get_companions",
    "get_connections",
    "get_update_checker",
]

logger = logging.getLogger(__name__)

CHECK_TIMEOUT = timedelta(seconds=60)
"""A check that takes longer counts as "not reachable"."""

INSTALL_TIMEOUT = timedelta(seconds=90)
"""Entering the webhook takes longer than a check: Radarr and Sonarr call Filmarr first."""


class NoConnectionError(LookupError):
    """There is no connection of this kind, or it is switched off."""

    def __init__(self, kind: ServiceKind) -> None:
        super().__init__(f"there is no active {kind.value} connection")
        self.kind = kind


class WebhooksNotSupportedError(Exception):
    """Filmarr reads no webhooks of this kind of service."""


@dataclass(frozen=True)
class WebhookTarget:
    """The connection a webhook call belongs to, once its sender is proven."""

    connection_id: int
    enabled: bool
    config: ConnectionConfig


@dataclass(frozen=True)
class WebhookInstall:
    """What came of entering Filmarr's webhook in a service."""

    ok: bool
    message: str
    """Written for a person, never contains credentials."""
    in_use: bool = False
    """Seerr's one webhook calls somewhere else. Entering it again with ``replace`` takes it
    over."""


class Connections:
    """Reads the stored connections, builds adapters, checks services, takes webhooks.

    One per application, from ``get_connections(context)``.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        cipher: SecretCipher,
    ) -> None:
        self._session_factory = session_factory
        self._cipher = cipher
        self._transports: dict[ServiceKind, httpx.AsyncBaseTransport] = {}
        self.webhooks = WebhookHub()
        """Subscribe here to hear about incoming webhooks."""

    def use_transport(self, kind: ServiceKind, transport: httpx.AsyncBaseTransport | None) -> None:
        """For tests: adapters of this kind talk to ``transport`` (an ``httpx.MockTransport``
        that plays the service). ``None`` ends it."""
        if transport is None:
            self._transports.pop(kind, None)
        else:
            self._transports[kind] = transport

    # ------------------------------------------------------------------------ reading

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        """The connection of this kind as an adapter gets it. ``None``: there is none, or it
        is switched off. Raises ``UnreadableCredentialsError`` if the stored credentials do not
        belong to the current key."""
        async with self._session_factory() as session:
            connection = await connection_of_kind(session, kind)
            if connection is None or not connection.enabled:
                return None
            return to_config(connection, self._cipher)

    async def config_by_id(self, connection_id: int) -> ConnectionConfig | None:
        """Like ``config``, for a connection another table points to."""
        async with self._session_factory() as session:
            connection = await session.get(Connection, connection_id)
            if connection is None or not connection.enabled:
                return None
            return to_config(connection, self._cipher)

    async def require(self, kind: ServiceKind) -> ConnectionConfig:
        """Like ``config``, but raises ``NoConnectionError`` instead of returning ``None``."""
        config = await self.config(kind)
        if config is None:
            raise NoConnectionError(kind)
        return config

    # ----------------------------------------------------------------------- building

    def build(self, config: ConnectionConfig) -> ServiceAdapter:
        """The adapter for this connection; use it as ``async with``. Raises
        ``AdapterNotAvailableError`` for a kind this version of Filmarr cannot talk to."""
        return build_adapter(config, transport=self._transports.get(config.kind))

    @asynccontextmanager
    async def open(self, kind: ServiceKind) -> AsyncIterator[ServiceAdapter]:
        """The adapter of the active connection of this kind, closed when the block ends.
        Raises ``NoConnectionError``."""
        config = await self.require(kind)
        async with self.build(config) as adapter:
            yield adapter

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]:
        return cast(AbstractAsyncContextManager[MovieManager], self.open(ServiceKind.RADARR))

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]:
        return cast(AbstractAsyncContextManager[SeriesManager], self.open(ServiceKind.SONARR))

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]:
        return cast(AbstractAsyncContextManager[RequestPortal], self.open(ServiceKind.SEERR))

    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]:
        return cast(AbstractAsyncContextManager[MediaServer], self.open(ServiceKind.JELLYFIN))

    def bazarr(self) -> AbstractAsyncContextManager[SubtitleManager]:
        return cast(AbstractAsyncContextManager[SubtitleManager], self.open(ServiceKind.BAZARR))

    def sabnzbd(self) -> AbstractAsyncContextManager[UsenetClient]:
        return cast(AbstractAsyncContextManager[UsenetClient], self.open(ServiceKind.SABNZBD))

    def qbittorrent(self) -> AbstractAsyncContextManager[DownloadClient]:
        return cast(AbstractAsyncContextManager[DownloadClient], self.open(ServiceKind.QBITTORRENT))

    def prowlarr(self) -> AbstractAsyncContextManager[IndexerManager]:
        return cast(AbstractAsyncContextManager[IndexerManager], self.open(ServiceKind.PROWLARR))

    def tdarr(self) -> AbstractAsyncContextManager[Transcoder]:
        return cast(AbstractAsyncContextManager[Transcoder], self.open(ServiceKind.TDARR))

    # ------------------------------------------------------------------------ checking

    async def probe(self, config: ConnectionConfig) -> CheckOutcome:
        """Ask the service whether it is there and takes the credentials. Never raises."""
        try:
            adapter = self.build(config)
        except AdapterNotAvailableError:
            return CheckOutcome(
                ConnectionState.NO_ADAPTER,
                f"{config.name}: this version of Filmarr cannot talk to it yet",
            )
        try:
            async with adapter, asyncio.timeout(CHECK_TIMEOUT.total_seconds()):
                status = await adapter.status()
        except TimeoutError:
            return CheckOutcome(
                ConnectionState.DOWN,
                f"{config.name}: no answer within {int(CHECK_TIMEOUT.total_seconds())} seconds",
            )
        except Exception as error:
            logger.exception("Checking %s failed", config.name)
            return CheckOutcome(
                ConnectionState.DOWN, f"{config.name}: the check failed ({type(error).__name__})"
            )
        return CheckOutcome.of_status(status)

    async def test(self, config: ConnectionConfig) -> tuple[ServiceStatus, CheckOutcome]:
        """Check values without storing anything (a connection that is not saved yet)."""
        outcome = await self.probe(config)
        return _status_of(outcome), outcome

    async def check(
        self, connection_id: int | None = None, *, now: datetime | None = None
    ) -> dict[str, int]:
        """Check one connection now, or every one that is due, and store what was found.
        Records ``connection.down`` and ``connection.up``. Switched-off connections are left
        alone."""
        now = now or utcnow()
        async with self._session_factory() as session:
            if connection_id is None:
                rows = [
                    row
                    for row in (await session.scalars(select(Connection))).all()
                    if is_due(row, now)
                ]
            else:
                row = await session.get(Connection, connection_id)
                rows = [row] if row is not None and row.enabled else []
            work = [(row.id, self._config_or_outcome(row)) for row in rows]

        async def run(target: ConnectionConfig | CheckOutcome) -> CheckOutcome:
            if isinstance(target, CheckOutcome):
                return target
            return await self.probe(target)

        outcomes = await asyncio.gather(*(run(target) for _id, target in work))

        changes = {"checked": 0, "down": 0, "up": 0}
        async with self._session_factory() as session:
            for (row_id, _target), outcome in zip(work, outcomes, strict=True):
                row = await session.get(Connection, row_id)
                if row is None or not row.enabled:  # changed while it was checked
                    continue
                event = apply_check(session, row, outcome, utcnow())
                changes["checked"] += 1
                if event == "connection.down":
                    changes["down"] += 1
                elif event == "connection.up":
                    changes["up"] += 1
            await session.commit()
        return changes

    async def check_now(self, connection_id: int) -> tuple[ServiceStatus, CheckOutcome]:
        """Check a stored connection now and store what was found (the button "test")."""
        async with self._session_factory() as session:
            row = await session.get(Connection, connection_id)
            if row is None:
                raise LookupError(f"no connection with id {connection_id}")
            target = self._config_or_outcome(row)
        outcome = target if isinstance(target, CheckOutcome) else await self.probe(target)
        async with self._session_factory() as session:
            row = await session.get(Connection, connection_id)
            if row is not None and row.enabled:
                apply_check(session, row, outcome, utcnow())
                await session.commit()
        return _status_of(outcome), outcome

    def _config_or_outcome(self, row: Connection) -> ConnectionConfig | CheckOutcome:
        try:
            return to_config(row, self._cipher)
        except UnreadableCredentialsError as error:
            return CheckOutcome(ConnectionState.AUTH_FAILED, str(error))

    # ----------------------------------------------------------------------- webhooks

    async def webhook_sender(
        self, kind: ServiceKind, authorization: str | None
    ) -> WebhookTarget | None:
        """The connection a webhook call belongs to, if it carries the right secret.

        ``None`` for everything else (no such connection, kind without webhooks, no or a wrong
        secret): the caller refuses without saying why.
        """
        if not kind_info(kind).webhooks:
            return None
        async with self._session_factory() as session:
            connection = await connection_of_kind(session, kind)
            if connection is None:
                return None
            secret = webhook_secret(connection, self._cipher)
            if secret is None or not sender_is_authorized(authorization, secret):
                return None
            try:
                config = to_config(connection, self._cipher)
            except UnreadableCredentialsError as error:
                logger.warning("Ignoring a webhook: %s", error)
                return None
            return WebhookTarget(connection.id, connection.enabled, config)

    async def receive_webhook(
        self, target: WebhookTarget, payload: Mapping[str, Any]
    ) -> IncomingWebhook | None:
        """Read a webhook message and hand it to the receivers.

        Returns the message, or ``None`` when there is nothing to hand on (a switched-off
        connection, an event Filmarr does not read). Raises ``ValueError`` or an
        ``IntegrationError`` for a message the adapter cannot read.
        """
        received_at = utcnow()
        async with self._session_factory() as session:
            connection = await session.get(Connection, target.connection_id)
            if connection is not None:
                note_webhook(connection, received_at)
                await session.commit()
        if not target.enabled:
            return None
        event = await self._read_webhook(target.config, payload)
        if event is None:
            return None
        message = IncomingWebhook(
            connection_id=target.connection_id,
            kind=target.config.kind,
            event=event,
            received_at=received_at,
        )
        await self.webhooks.dispatch(message)
        return message

    async def install_webhook(
        self, config: ConnectionConfig, url: str, secret: str, *, replace: bool = False
    ) -> WebhookInstall:
        """Enter Filmarr's webhook in the service: ``url`` is where it reaches
        ``/api/hooks/<kind>``, ``secret`` the webhook secret of the connection. Never raises for
        what the service answers.

        Radarr and Sonarr get a webhook named "Filmarr" with the secret as the HTTP Basic
        password; they call ``url`` once with a test event and refuse when nobody answers. An
        earlier entry of Filmarr (same name or same address) is replaced. Seerr has one webhook;
        if it calls somewhere else, nothing changes unless ``replace`` is set.
        """
        try:
            adapter = self.build(config)
        except AdapterNotAvailableError:
            return WebhookInstall(
                False, f"{config.name}: this version of Filmarr cannot talk to it yet"
            )
        try:
            async with adapter, asyncio.timeout(INSTALL_TIMEOUT.total_seconds()):
                match config.kind:
                    case ServiceKind.RADARR | ServiceKind.SONARR:
                        await _enter_in_manager(cast(MediaManager, adapter), url, secret)
                    case ServiceKind.SEERR:
                        state = await cast(RequestPortal, adapter).install_webhook(
                            url, authorization=SecretStr(f"Bearer {secret}"), replace=replace
                        )
                        if not state.installed:
                            return WebhookInstall(
                                False,
                                f"{config.name}: the webhook was saved, but Seerr does not "
                                "report it complete",
                            )
                    case _:
                        raise WebhooksNotSupportedError(config.kind.value)
        except PortalRefusedError as error:
            return WebhookInstall(
                False, str(error), in_use=error.reason is RefusalReason.WEBHOOK_IN_USE
            )
        except IntegrationError as error:
            return WebhookInstall(False, str(error))
        except TimeoutError:
            seconds = int(INSTALL_TIMEOUT.total_seconds())
            return WebhookInstall(False, f"{config.name}: no answer within {seconds} seconds")
        return WebhookInstall(True, f"{config.name} sends its webhooks to Filmarr now")

    async def _read_webhook(
        self, config: ConnectionConfig, payload: Mapping[str, Any]
    ) -> WebhookPayload | None:
        adapter = self.build(config)
        async with adapter:
            match config.kind:
                case ServiceKind.RADARR | ServiceKind.SONARR:
                    return cast(MediaManager, adapter).parse_webhook(payload)
                case ServiceKind.SEERR:
                    return cast(RequestPortal, adapter).parse_webhook(payload)
                case ServiceKind.JELLYFIN:
                    return cast(MediaServer, adapter).parse_webhook(payload)
                case _:
                    raise WebhooksNotSupportedError(config.kind.value)


async def _enter_in_manager(manager: MediaManager, url: str, secret: str) -> None:
    """Replace Filmarr's webhook in Radarr or Sonarr. The services want unique names, so an
    earlier entry goes first."""
    for webhook in await manager.webhooks():
        if webhook.url == url or webhook.name.casefold() == WEBHOOK_NAME.casefold():
            await manager.delete_webhook(webhook.id)
    await manager.create_webhook(
        WebhookSpec(name=WEBHOOK_NAME, url=url, username=WEBHOOK_USER, password=SecretStr(secret)),
        test=True,
    )


def _status_of(outcome: CheckOutcome) -> ServiceStatus:
    return ServiceStatus(
        ok=outcome.ok,
        version=outcome.version,
        instance_name=outcome.instance_name,
        message=outcome.message,
        auth_failed=outcome.state is ConnectionState.AUTH_FAILED,
    )


def _build(context: AppContext) -> Connections:
    return Connections(context.session_factory, context.cipher)


def get_connections(context: AppContext) -> Connections:
    """The connections of this application (one instance, see ``AppContext.service``)."""
    return context.service(_build)


class Companions:
    """The sister apps Filmarr reads from. AudioARR is no service of Filmarr's stack: it has
    no row among the connections, only a settings section (``audioarr``, Einstellungen →
    Verbindungen). One per application, from ``get_companions(context)``::

        companions = get_companions(context)
        client = companions.audioarr()           # None while it is not set up
        if client is not None:
            async with client:
                feed = await client.get_json("/api/v1/...")

    A part that only adds something to a page lets the ``IntegrationError`` of a call pass and
    shows nothing, so the page does not tip over without AudioARR (``docs/audioarr.md``).
    """

    def __init__(self, settings_store: SettingsStore) -> None:
        self._settings = settings_store
        self.audioarr_transport: httpx.AsyncBaseTransport | None = None
        """For tests, see ``use_audioarr_transport``."""

    def use_audioarr_transport(self, transport: httpx.AsyncBaseTransport | None) -> None:
        """For tests: the client of AudioARR talks to ``transport`` (an ``httpx.MockTransport``
        that plays AudioARR). ``None`` ends it."""
        self.audioarr_transport = transport

    def audioarr_settings(self) -> AudioarrSettings:
        return self._settings.get(AudioarrSettings)

    def audioarr(self, *, timeout: httpx.Timeout | None = None) -> AudioarrClient | None:
        """The client of AudioARR, or ``None`` while address or API key are missing. The
        caller closes it (``async with``). ``timeout``: shorter than the usual, for a page that
        must not wait long for the other app."""
        settings = self.audioarr_settings()
        if not settings.configured():
            return None
        return build_audioarr(settings, timeout=timeout, transport=self.audioarr_transport)


def build_audioarr(
    settings: AudioarrSettings,
    *,
    timeout: httpx.Timeout | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AudioarrClient:
    """The client for these settings, saved or not (the connection test builds it from the
    form). Raises ``ValueError`` with the missing fields if the settings are not complete."""
    if settings.api_key is None or not settings.url:
        raise ValueError(", ".join(settings.missing()))
    return AudioarrClient(
        settings.url,
        settings.api_key.get_secret_value(),
        link_url=settings.link_url,
        timeout=timeout,
        transport=transport,
    )


def _build_companions(context: AppContext) -> Companions:
    return Companions(context.settings_store)


def get_companions(context: AppContext) -> Companions:
    """The sister apps of this application (one instance, see ``AppContext.service``)."""
    return context.service(_build_companions)


def build_ai_client(
    settings: AiSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    claude_transport: httpx2.AsyncBaseTransport | None = None,
) -> OllamaClient | ClaudeClient | GeminiClient | OpenAiCompatibleClient:
    """The language model chosen in ``provider``. Built per use, so changes apply at once.

    The Claude adapter speaks through the Anthropic SDK, which uses ``httpx2``; tests pass its
    transport as ``claude_transport``. Raises ``AiNotConfiguredError`` (``missing`` names the
    fields) while the provider's settings are incomplete.
    """
    if settings.provider is AiProvider.OLLAMA:
        if not settings.ollama_url:
            raise AiNotConfiguredError(["ollama_url"])
        return OllamaClient(
            settings.ollama_url,
            model=settings.ollama_model,
            api_key=(
                settings.ollama_api_key.get_secret_value() if settings.ollama_api_key else None
            ),
            transport=transport,
        )
    if settings.provider is AiProvider.OLLAMA_CLOUD:
        if settings.ollama_cloud_api_key is None:
            raise AiNotConfiguredError(["ollama_cloud_api_key"])
        return OllamaClient(
            OLLAMA_CLOUD_URL,
            model=settings.ollama_cloud_model,
            api_key=settings.ollama_cloud_api_key.get_secret_value(),
            cloud=True,
            transport=transport,
        )
    if settings.provider is AiProvider.ANTHROPIC:
        if settings.anthropic_api_key is None:
            raise AiNotConfiguredError(["anthropic_api_key"])
        return ClaudeClient(
            settings.anthropic_api_key.get_secret_value(),
            model=settings.anthropic_model,
            transport=claude_transport,
            max_retries=0 if claude_transport is not None else 2,
        )
    if settings.provider is AiProvider.GEMINI:
        if settings.gemini_api_key is None:
            raise AiNotConfiguredError(["gemini_api_key"])
        return GeminiClient(
            settings.gemini_api_key.get_secret_value(),
            model=settings.gemini_model,
            transport=transport,
        )
    if settings.provider in OPENAI_COMPATIBLE_PROVIDERS:
        return _openai_compatible(settings, transport)
    raise AiNotConfiguredError(["provider"])


def _openai_compatible(
    settings: AiSettings, transport: httpx.AsyncBaseTransport | None
) -> OpenAiCompatibleClient:
    """DeepSeek, Kimi, OpenRouter, ...: fields ``{provider}_api_key`` and ``{provider}_model``."""
    name = settings.provider.value
    preset = PRESETS[name]
    key: SecretStr | None = getattr(settings, f"{name}_api_key")
    url = ""
    if settings.provider is AiProvider.OPENAI_COMPATIBLE:
        url = settings.openai_compatible_url
        if not url:
            raise AiNotConfiguredError(["openai_compatible_url"])
    elif key is None:
        raise AiNotConfiguredError([f"{name}_api_key"])
    return OpenAiCompatibleClient(
        preset,
        api_key=key.get_secret_value() if key else None,
        model=getattr(settings, f"{name}_model"),
        url=url,
        transport=transport,
    )


def build_releases(
    settings: UpdatesSettings,
    *,
    timeout: httpx.Timeout | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> GithubReleases:
    """The releases of Filmarr on GitHub, read with the token if there is one
    (``docs/updates.md``). Works without a token for a public repository."""
    return GithubReleases(
        REPOSITORY,
        settings.github_token.get_secret_value() if settings.github_token else None,
        timeout=timeout,
        transport=transport,
    )


def _build_update_checker(context: AppContext) -> UpdateChecker:
    return UpdateChecker(
        settings_store=context.settings_store, source=build_releases, current=__version__
    )


def get_update_checker(context: AppContext) -> UpdateChecker:
    """The hint for new versions (one instance, see ``AppContext.service``). Tests set
    ``source`` to a function that builds the reader with a ``MockTransport``."""
    return context.service(_build_update_checker)
