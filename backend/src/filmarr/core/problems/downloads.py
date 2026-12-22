"""Stopping and starting the downloads of films and series in SABnzbd and qBittorrent, all at
once (Hermes ``pause_downloads`` and ``resume_downloads``).

Only the downloads in the categories of Radarr and Sonarr (``Syncer.categories``: the option of
the connection, else what Radarr and Sonarr entered for the client), never the client as a
whole: both clients are shared with other applications and with downloads added by hand. A
client whose categories nobody names is left alone and said so.

Finished downloads keep seeding (qBittorrent); a pause holds until someone resumes, in Filmarr
or in the client.
"""

import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Literal, Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.events import record
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from filmarr.integrations.download_clients.base import DownloadClient, UsenetClient

logger = logging.getLogger(__name__)

DOWNLOADS_PAUSED = "action.downloads_paused"
DOWNLOADS_RESUMED = "action.downloads_resumed"

CLIENTS = (ServiceKind.SABNZBD, ServiceKind.QBITTORRENT)
_NAMES = {ServiceKind.SABNZBD: "SABnzbd", ServiceKind.QBITTORRENT: "qBittorrent"}

type Problem = Literal["no_connection", "no_categories", "failed"]


class Services(Protocol):
    """What it needs: ``filmarr.connections.Connections`` is one."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def sabnzbd(self) -> AbstractAsyncContextManager[UsenetClient]: ...

    def qbittorrent(self) -> AbstractAsyncContextManager[DownloadClient]: ...


type Categories = Callable[[ConnectionConfig], Awaitable[list[str] | None]]


@dataclass(frozen=True)
class ClientResult:
    client: ServiceKind
    count: int | None
    """How many downloads were stopped or started; ``None`` when the client was not asked or
    failed."""
    problem: Problem | None = None
    error: str | None = None
    """``failed``: why, in the words of the adapter (no credentials, no links)."""

    @property
    def name(self) -> str:
        return _NAMES[self.client]


@dataclass(frozen=True)
class Switched:
    paused: bool
    """``True``: stopped, ``False``: started."""
    clients: tuple[ClientResult, ...]

    @property
    def count(self) -> int:
        return sum(result.count or 0 for result in self.clients)

    @property
    def sources(self) -> tuple[str, ...]:
        """What the sync should look at again now."""
        return tuple(f"{r.client.value}.downloads" for r in self.clients if r.count is not None)

    @property
    def items(self) -> dict[ServiceKind, tuple[int, ...]]:
        return {}

    @property
    def ask_services(self) -> bool:
        return False

    @property
    def ask_reports(self) -> bool:
        return False


class DownloadSwitch:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        services: Services,
        categories: Categories,
    ) -> None:
        self._session_factory = session_factory
        self._services = services
        self._categories = categories

    async def pause(self, *, actor: str, who: str) -> Switched:
        return await self._switch(paused=True, actor=actor, who=who)

    async def resume(self, *, actor: str, who: str) -> Switched:
        return await self._switch(paused=False, actor=actor, who=who)

    async def _switch(self, *, paused: bool, actor: str, who: str) -> Switched:
        results = tuple([await self._one(kind, paused=paused) for kind in CLIENTS])
        switched = Switched(paused=paused, clients=results)
        asked = [result for result in results if result.count is not None]
        if asked:
            counts = ", ".join(f"{result.name}: {result.count}" for result in asked)
            verb = "angehalten" if paused else "fortgesetzt"
            async with self._session_factory() as session:
                record(
                    session,
                    DOWNLOADS_PAUSED if paused else DOWNLOADS_RESUMED,
                    f"{who} hat die Downloads der Filme und Serien {verb} ({counts})",
                    actor=actor,
                    data={
                        "clients": {result.client.value: result.count for result in asked},
                        "count": switched.count,
                    },
                )
                await session.commit()
        return switched

    async def _one(self, kind: ServiceKind, *, paused: bool) -> ClientResult:
        try:
            config = await self._services.config(kind)
        except UnreadableCredentialsError as exc:
            return ClientResult(kind, None, "failed", str(exc))
        if config is None:
            return ClientResult(kind, None, "no_connection")
        categories = await self._categories(config)
        if not categories:
            return ClientResult(kind, None, "no_categories")
        opened = (
            self._services.sabnzbd()
            if kind is ServiceKind.SABNZBD
            else self._services.qbittorrent()
        )
        try:
            async with opened as client:
                if paused:
                    count = await client.pause_all(categories=categories)
                else:
                    count = await client.resume_all(categories=categories)
        except (IntegrationError, TimeoutError, UnreadableCredentialsError) as exc:
            logger.info(
                "%s: downloads not %s: %s", _NAMES[kind], "paused" if paused else "resumed", exc
            )
            return ClientResult(kind, None, "failed", str(exc) or type(exc).__name__)
        return ClientResult(kind, count)
