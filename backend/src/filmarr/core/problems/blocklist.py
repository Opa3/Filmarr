"""The releases Radarr and Sonarr do not load any more, and letting them be loaded again.

A release gets onto the blocklist of its service when a download fails, when somebody blocks it
in Filmarr ("block and search again", "delete and search again", self-healing) or in the
service. Filmarr keeps no copy: both lists are read when the page asks for them.

The same release can stand on the list several times, once per failed attempt. It is one row
here, and lifting the block takes all of its entries away, because one is enough for the
service to refuse it. Nothing is searched afterwards.
"""

import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.events import record
from filmarr.core.titles.events import display_name, title_data
from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import Title, TitleInstance
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    ServiceKind,
)
from filmarr.integrations.download_clients.base import without_link_secrets
from filmarr.integrations.managers.base import (
    BlocklistEntry,
    MediaManager,
    MovieManager,
    SeriesManager,
)

logger = logging.getLogger(__name__)

RELEASE_UNBLOCKED = "action.release_unblocked"

MANAGERS = (ServiceKind.RADARR, ServiceKind.SONARR)
_NAMES = {ServiceKind.RADARR: "Radarr", ServiceKind.SONARR: "Sonarr"}
_PAGE = 250
_PAGES = 4
"""Read at most ``_PAGE * _PAGES`` entries per service, newest first."""


class Services(Protocol):
    """What it needs: ``filmarr.connections.Connections`` is one."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...


class BlocklistError(Exception):
    """``code`` for the API: ``unknown_entry`` (no longer on the list), ``no_connection``,
    ``auth``, ``unreachable``. The message is English, for the logs."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class BlockedRelease:
    service: ServiceKind
    ids: tuple[int, ...]
    """Its entries on the list of the service, the newest first."""
    release: str | None
    item_id: int | None
    """The film in Radarr or the series in Sonarr."""
    title_id: int | None
    """The title in Filmarr. ``None``: the service does not have it any more, or it was not
    synced yet."""
    blocked_at: datetime | None
    message: str | None
    """Why, in the words of the service."""
    indexer: str | None
    protocol: str
    quality: str | None

    @property
    def id(self) -> int:
        return self.ids[0]


@dataclass(frozen=True)
class Blocklist:
    releases: tuple[BlockedRelease, ...]
    """Newest first, both services together."""
    failed: dict[ServiceKind, str]
    """The services that could not be asked, with the ``code`` of a ``BlocklistError``."""
    more: tuple[ServiceKind, ...]
    """The services whose list is longer than what is read here."""


class BlockedReleases:
    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession], services: Services
    ) -> None:
        self._session_factory = session_factory
        self._services = services

    async def read(self) -> Blocklist:
        releases: list[BlockedRelease] = []
        failed: dict[ServiceKind, str] = {}
        more: list[ServiceKind] = []
        for service in MANAGERS:
            try:
                entries, complete = await self._entries(service)
            except BlocklistError as exc:
                if exc.code != "no_connection":
                    failed[service] = exc.code
                continue
            releases += await self._releases(service, entries)
            if not complete:
                more.append(service)
        releases.sort(key=lambda r: r.blocked_at.timestamp() if r.blocked_at else 0, reverse=True)
        return Blocklist(tuple(releases), failed, tuple(more))

    async def lift(
        self, service: ServiceKind, entry_id: int, *, actor: str, who: str
    ) -> BlockedRelease:
        """Take the release with this entry off the list of the service. ``actor`` goes into
        the history (the login), ``who`` into its sentence."""
        # The service answers 200 for an entry it does not have, so look before.
        entries, _ = await self._entries(service)
        found = next((r for r in await self._releases(service, entries) if entry_id in r.ids), None)
        if found is None:
            raise BlocklistError("unknown_entry", f"{service.value} blocks no entry {entry_id}")
        async with self._manager(service) as manager:
            await manager.remove_from_blocklist(found.ids)
        async with self._session_factory() as session:
            title = await session.get(Title, found.title_id) if found.title_id else None
            facts: dict[str, Any] = title_data(title) if title else {}
            facts |= {
                "service": service.value,
                "release": found.release,
                "indexer": found.indexer,
            }
            of = f" für „{display_name(title)}“" if title else ""
            what = f"das Release „{found.release}“" if found.release else "ein Release"
            record(
                session,
                RELEASE_UNBLOCKED,
                f"{who} hat {what}{of} in {_NAMES[service]} wieder freigegeben",
                actor=actor,
                data={key: value for key, value in facts.items() if value is not None},
                title_id=found.title_id,
            )
            await session.commit()
        logger.info("%s: blocklist entries %s lifted by %s", service.value, found.ids, actor)
        return found

    # ------------------------------------------------------------------------ helpers

    @asynccontextmanager
    async def _manager(self, service: ServiceKind) -> AsyncIterator[MediaManager]:
        try:
            if await self._services.config(service) is None:
                raise BlocklistError("no_connection", f"no active {service.value} connection")
            if service is ServiceKind.RADARR:
                async with self._services.radarr() as radarr:
                    yield radarr
            else:
                async with self._services.sonarr() as sonarr:
                    yield sonarr
        except (IntegrationAuthError, UnreadableCredentialsError) as exc:
            raise BlocklistError("auth", str(exc)) from exc
        except (IntegrationError, TimeoutError) as exc:
            logger.info("The blocklist of %s: %s", service.value, exc)
            raise BlocklistError("unreachable", str(exc) or type(exc).__name__) from exc

    async def _entries(self, service: ServiceKind) -> tuple[list[BlocklistEntry], bool]:
        """The entries, newest first, and whether these are all of them."""
        found: list[BlocklistEntry] = []
        async with self._manager(service) as manager:
            for number in range(1, _PAGES + 1):
                page = await manager.blocklist(page=number, page_size=_PAGE)
                found += page.items
                if not page.has_more:
                    return found, True
        return found, False

    async def _releases(
        self, service: ServiceKind, entries: Sequence[BlocklistEntry]
    ) -> list[BlockedRelease]:
        groups: dict[tuple[object, ...], list[BlocklistEntry]] = {}
        for entry in entries:
            key: tuple[object, ...] = (
                (entry.id,)
                if entry.source_title is None
                else (_item(entry), entry.source_title.lower(), entry.indexer)
            )
            groups.setdefault(key, []).append(entry)
        titles = await self._titles(service)
        return [
            BlockedRelease(
                service=service,
                ids=tuple(entry.id for entry in group),
                release=group[0].source_title,
                item_id=_item(group[0]),
                title_id=titles.get(_item(group[0]) or 0),
                blocked_at=group[0].date,
                message=without_link_secrets(group[0].message) if group[0].message else None,
                indexer=group[0].indexer,
                protocol=group[0].protocol.value,
                quality=group[0].quality.name if group[0].quality else None,
            )
            for group in groups.values()
        ]

    async def _titles(self, service: ServiceKind) -> dict[int, int]:
        """``Title.id`` by the ID of the film or series in the service."""
        async with self._session_factory() as session:
            rows = await session.execute(
                select(TitleInstance.service_id, TitleInstance.title_id)
                .join(Connection, Connection.id == TitleInstance.connection_id)
                .where(Connection.kind == service)
            )
            return {row.service_id: row.title_id for row in rows}


def _item(entry: BlocklistEntry) -> int | None:
    return entry.movie_id if entry.movie_id is not None else entry.series_id
