"""Deleting a film or a series (FP-14.8): only after a confirmation that says what goes.

A deletion takes two steps. ``plan`` asks Radarr or Sonarr what the title holds now (its folder,
the size on disk, how many files) and hands that back with a code (``Plan.confirm``), valid for
``CONFIRM_FOR``. ``delete`` takes that code and does exactly what the plan said. A code of
another title, of the other choice about the files, an old one or one used already is refused;
so is a plan whose title changed meanwhile (other folder, files came or went): then it has to be
looked at again.

The page shows the plan and sends the code with the second click. The agent (``delete_title``,
only with "Löschen über den Agenten erlauben") gets the plan as a sentence, shows it and calls
again with the code once the person said yes.

``files``: with it Radarr or Sonarr delete the folder of the title from disk, and Jellyfin
loses it with its next scan. Without it they only forget the title; the files stay and Jellyfin
keeps showing them. Lists never add it again is not asked for (no import exclusion): titles
are expected to come from Seerr, not from lists.

``seasons`` (series only, always with ``files``): only these seasons go. Sonarr stops
monitoring them, so it does not load them again, and deletes their episode files; the series
stays in Sonarr with its other seasons (FP-21.1, ``docs/aufraeumen.md``).
"""

import logging
import secrets
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.events import record
from filmarr.core.titles.events import display_name, title_data
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleInstance, TitleKind
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
)
from filmarr.integrations.managers.base import MovieManager, SeriesManager

logger = logging.getLogger(__name__)

CONFIRM_FOR = timedelta(minutes=10)
"""How long a plan can be confirmed."""
TITLE_DELETED = "action.title_deleted"
SEASONS_DELETED = "action.seasons_deleted"

_MANAGER = {TitleKind.MOVIE: ServiceKind.RADARR, TitleKind.SERIES: ServiceKind.SONARR}
_NAMES = {ServiceKind.RADARR: "Radarr", ServiceKind.SONARR: "Sonarr"}


class DeletionError(Exception):
    """A deletion that was not done.

    ``code`` for the API: ``unknown_title``, ``not_managed`` (Radarr or Sonarr do not have the
    title), ``unknown_season`` (a season Sonarr does not have, or seasons of a film),
    ``no_connection``, ``confirm`` (no valid code for this plan: look again), ``changed``
    (the title changed since the plan: look again), ``gone`` (the service lost the title
    meanwhile), ``refused``, ``auth``, ``unreachable``. The message is English, for the logs.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class Services(Protocol):
    """What deleting needs: ``filmarr.connections.Connections`` is one."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...


@dataclass(frozen=True)
class Plan:
    """What a deletion takes away, as the service shows it now."""

    title_id: int
    name: str
    kind: TitleKind
    year: int | None
    service: ServiceKind
    """Radarr or Sonarr."""
    item_id: int
    files: bool
    """The files are deleted as well."""
    path: str | None
    """The folder of the title."""
    size_bytes: int
    """On disk now: what ``files`` frees."""
    file_count: int
    """Film: 1 with a file, else 0. Series: episodes with a file."""
    confirm: str
    """The code ``delete`` wants for exactly this plan."""
    expires_at: datetime
    seasons: tuple[int, ...] = ()
    """Only these seasons of the series go (with their files), not the series. Sorted."""

    @property
    def service_name(self) -> str:
        return _NAMES[self.service]


@dataclass(frozen=True)
class Deleted:
    plan: Plan
    sources: tuple[str, ...]
    """What the sync should look at again now (``Syncer.nudge``)."""
    items: dict[ServiceKind, tuple[int, ...]]
    ask_services: bool = False
    ask_reports: bool = False


@dataclass(frozen=True)
class _Live:
    path: str | None
    size_bytes: int
    file_count: int


@asynccontextmanager
async def _asking() -> AsyncIterator[None]:
    try:
        yield
    except DeletionError:
        raise
    except IntegrationAuthError as exc:
        raise DeletionError("auth", str(exc)) from exc
    except IntegrationResponseError as exc:
        raise DeletionError("gone" if exc.status_code == 404 else "refused", str(exc)) from exc
    except (IntegrationError, TimeoutError) as exc:
        raise DeletionError("unreachable", str(exc) or type(exc).__name__) from exc
    except UnreadableCredentialsError as exc:
        raise DeletionError("auth", str(exc)) from exc


class Deletions:
    """Plans and deletions. One per application: it keeps the codes of the plans."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        services: Services,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session_factory = session_factory
        self._services = services
        self._clock = clock
        self._plans: dict[str, Plan] = {}

    async def plan(self, title_id: int, *, files: bool, seasons: Iterable[int] = ()) -> Plan:
        """What deleting the title (or these of its seasons) would take away now, with the
        code to confirm it."""
        chosen = _seasons(seasons, files)
        title, service, item_id = await self._title(title_id)
        if chosen and service is not ServiceKind.SONARR:
            raise DeletionError("unknown_season", f"title {title_id} is no series")
        live = await self._live(service, item_id, chosen)
        now = self._clock()
        self._prune(now)
        plan = Plan(
            title_id=title.id,
            name=display_name(title),
            kind=title.kind,
            year=title.year,
            service=service,
            item_id=item_id,
            files=files,
            path=live.path,
            size_bytes=live.size_bytes,
            file_count=live.file_count,
            confirm=secrets.token_hex(8),
            expires_at=now + CONFIRM_FOR,
            seasons=chosen,
        )
        self._plans[plan.confirm] = plan
        return plan

    async def deleted_by(self, actor: str, *, within: timedelta) -> int:
        """How many titles ``actor`` deleted in this span, as the history has it."""
        query = select(func.count(Event.id)).where(
            Event.event_type == TITLE_DELETED,
            Event.actor == actor,
            Event.occurred_at > self._clock() - within,
        )
        async with self._session_factory() as session:
            return await session.scalar(query) or 0

    async def delete(
        self,
        title_id: int,
        *,
        files: bool,
        confirm: str,
        actor: str,
        who: str,
        seasons: Iterable[int] = (),
    ) -> Deleted:
        """Do what the plan with the code ``confirm`` said. ``actor`` goes into the history
        (the login, ``hermes``), ``who`` into its sentence."""
        chosen = _seasons(seasons, files)
        now = self._clock()
        self._prune(now)
        plan = self._plans.get(confirm)
        if (
            plan is None
            or plan.title_id != title_id
            or plan.files != files
            or plan.seasons != chosen
        ):
            raise DeletionError("confirm", "no valid confirmation for this deletion")
        live = await self._live(plan.service, plan.item_id, plan.seasons)
        if (live.path, live.file_count) != (plan.path, plan.file_count) or (
            files and live.size_bytes != plan.size_bytes
        ):
            self._plans.pop(confirm, None)
            raise DeletionError("changed", "the title changed since it was looked at")
        self._plans.pop(confirm, None)
        await self._need(plan.service)
        if plan.seasons:
            return await self._delete_seasons(plan, actor, who)
        async with _asking():
            if plan.service is ServiceKind.RADARR:
                async with self._services.radarr() as radarr:
                    await radarr.delete_movie(plan.item_id, delete_files=files)
            else:
                async with self._services.sonarr() as sonarr:
                    await sonarr.delete_series(plan.item_id, delete_files=files)
        await self._record(plan, actor, who)
        logger.info(
            "Title %d deleted from %s by %s (%s)",
            plan.title_id,
            plan.service_name,
            actor,
            "with its files" if files else "files kept",
        )
        prefix = plan.service.value
        return Deleted(
            plan=plan,
            sources=(f"{prefix}.titles", f"{prefix}.queue"),
            items={},
        )

    async def _delete_seasons(self, plan: Plan, actor: str, who: str) -> Deleted:
        """Stop monitoring the seasons, then delete their files. What was changed when a
        step fails is in the history as well."""
        stopped: list[int] = []
        deleted = False
        try:
            async with _asking(), self._services.sonarr() as sonarr:
                files = [
                    file.id
                    for file in await sonarr.episode_files(plan.item_id)
                    if file.season_number in plan.seasons
                ]
                for season in plan.seasons:
                    await sonarr.set_season_monitored(plan.item_id, season, monitored=False)
                    stopped.append(season)
                if files:
                    await sonarr.delete_episode_files(files)
                deleted = True
        finally:
            if stopped:
                await self._record_seasons(plan, actor, who, stopped, deleted=deleted)
        logger.info(
            "Seasons %s of title %d deleted in Sonarr by %s",
            ", ".join(map(str, plan.seasons)),
            plan.title_id,
            actor,
        )
        return Deleted(plan=plan, sources=("sonarr.titles",), items={})

    # ------------------------------------------------------------------------ helpers

    def _prune(self, now: datetime) -> None:
        for code in [code for code, plan in self._plans.items() if plan.expires_at <= now]:
            del self._plans[code]

    async def _title(self, title_id: int) -> tuple[Title, ServiceKind, int]:
        async with self._session_factory() as session:
            title = await session.get(Title, title_id)
            if title is None:
                raise DeletionError("unknown_title", f"no title {title_id}")
            service = _MANAGER[title.kind]
            item_id = await session.scalar(
                select(TitleInstance.service_id)
                .join(Connection, Connection.id == TitleInstance.connection_id)
                .where(TitleInstance.title_id == title.id, Connection.kind == service)
                .order_by(TitleInstance.id)
                .limit(1)
            )
            if item_id is None:
                raise DeletionError("not_managed", f"{_NAMES[service]} does not have {title_id}")
            return title, service, item_id

    async def _need(self, service: ServiceKind) -> None:
        async with _asking():
            config = await self._services.config(service)
        if config is None:
            raise DeletionError("no_connection", f"no active {service.value} connection")

    async def _live(
        self, service: ServiceKind, item_id: int, seasons: tuple[int, ...] = ()
    ) -> _Live:
        await self._need(service)
        async with _asking():
            if service is ServiceKind.RADARR:
                async with self._services.radarr() as radarr:
                    movie = await radarr.movie(item_id)
                return _Live(
                    path=movie.path,
                    size_bytes=movie.size_on_disk_bytes,
                    file_count=1 if movie.has_file else 0,
                )
            async with self._services.sonarr() as sonarr:
                series = await sonarr.series(item_id)
        if not seasons:
            return _Live(
                path=series.path,
                size_bytes=series.size_on_disk_bytes,
                file_count=series.episode_file_count,
            )
        known = {season.season_number: season for season in series.seasons}
        if missing := [number for number in seasons if number not in known]:
            raise DeletionError(
                "unknown_season", f"Sonarr has no season {missing[0]} of series {item_id}"
            )
        return _Live(
            path=series.path,
            size_bytes=sum(known[number].size_on_disk_bytes for number in seasons),
            file_count=sum(known[number].episode_file_count for number in seasons),
        )

    async def _record(self, plan: Plan, actor: str, who: str) -> None:
        name = f"„{plan.name}“"
        if plan.files:
            sentence = f"{who} hat {name} aus {plan.service_name} gelöscht, samt Dateien"
        else:
            sentence = f"{who} hat {name} aus {plan.service_name} entfernt, die Dateien blieben"
        async with self._session_factory() as session:
            title = await session.get(Title, plan.title_id)
            data: dict[str, Any] = title_data(title) if title is not None else {"name": plan.name}
            data.update(
                {
                    "service": plan.service.value,
                    "item_id": plan.item_id,
                    "files": plan.files,
                    "file_count": plan.file_count,
                    "size_bytes": plan.size_bytes,
                    "path": plan.path,
                }
            )
            record(
                session,
                TITLE_DELETED,
                sentence,
                actor=actor,
                data={key: value for key, value in data.items() if value is not None},
                title_id=plan.title_id,
            )
            await session.commit()

    async def _record_seasons(
        self, plan: Plan, actor: str, who: str, stopped: list[int], *, deleted: bool
    ) -> None:
        which = _season_words(plan.seasons)
        name = f"„{plan.name}“"
        if deleted:
            sentence = (
                f"{who} hat {which} von {name} gelöscht, samt Dateien; "
                "Sonarr überwacht sie nicht mehr"
            )
        else:
            sentence = (
                f"{who} hat {_season_words(tuple(stopped))} von {name} in Sonarr nicht mehr "
                "überwacht; die Dateien zu löschen schlug fehl"
            )
        async with self._session_factory() as session:
            title = await session.get(Title, plan.title_id)
            data: dict[str, Any] = title_data(title) if title is not None else {"name": plan.name}
            data.update(
                {
                    "service": plan.service.value,
                    "item_id": plan.item_id,
                    "seasons": list(plan.seasons),
                    "unmonitored": stopped,
                    "files": deleted,
                    "file_count": plan.file_count,
                    "size_bytes": plan.size_bytes,
                }
            )
            record(
                session,
                SEASONS_DELETED,
                sentence,
                actor=actor,
                data=data,
                title_id=plan.title_id,
            )
            await session.commit()


def _seasons(seasons: Iterable[int], files: bool) -> tuple[int, ...]:
    chosen = tuple(sorted(set(seasons)))
    if chosen and not files:
        raise ValueError("seasons go only with their files")
    if any(number < 0 for number in chosen):
        raise ValueError("season numbers are 0 or more")
    return chosen


def _season_words(seasons: tuple[int, ...]) -> str:
    """``Staffel 2``, ``Staffeln 1 und 2``, ``Staffeln 1, 2 und 4``."""
    if len(seasons) == 1:
        return f"Staffel {seasons[0]}"
    *rest, last = seasons
    return f"Staffeln {', '.join(map(str, rest))} und {last}"
