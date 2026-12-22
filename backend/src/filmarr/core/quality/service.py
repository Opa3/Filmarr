"""Putting the rules into Radarr, Sonarr and Bazarr, and moving titles onto them.

Three things, each its own call, each safe to repeat:

* ``sync`` writes the profile "Filmarr" and its custom formats (Radarr, Sonarr) and the language
  profile "Filmarr" (Bazarr), and makes the profile the default for new titles in Bazarr. It
  sends nothing where the service holds exactly that already. It touches only what carries the
  name "Filmarr", never another profile or custom format.
* ``plan`` says how many titles are not on the profile yet.
* ``apply`` does ``sync`` and then puts every title that is not on the profile onto it. That is
  the one step that changes existing titles; the page asks first. It changes the profile only,
  never files or monitoring. What a title was on before is in the history entry.

Nothing here runs while ``enabled`` is off. ``sync`` and ``apply`` never run side by side: a
second call while one is running is refused with ``busy`` (the job waits for its turn instead).
"""

import asyncio
import logging
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol, cast

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.events import SYSTEM, record
from filmarr.core.quality.plan import (
    FORMAT_PREFIX,
    PROFILE_NAME,
    PlanError,
    build_manager_plan,
    build_subtitle_draft,
)
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import TitleInstance
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from filmarr.integrations.managers.base import (
    MediaManager,
    Movie,
    MovieManager,
    Series,
    SeriesManager,
)
from filmarr.integrations.portal.base import RequestPortal
from filmarr.integrations.subtitles.base import SubtitleManager

logger = logging.getLogger(__name__)

SYNCED = "quality.synced"
APPLIED = "quality.applied"
CHUNK = 200
"""How many titles one call to Radarr or Sonarr changes."""
BAZARR_CHUNK = 25
"""How many titles one call to Bazarr changes. It looks for missing subtitles of every title
inside the request, so a big chunk of series can take minutes."""

SERVICES = (ServiceKind.RADARR, ServiceKind.SONARR, ServiceKind.BAZARR)
_NAMES = {
    ServiceKind.RADARR: "Radarr",
    ServiceKind.SONARR: "Sonarr",
    ServiceKind.BAZARR: "Bazarr",
}

_CHANGE_WORDS = {
    "formats": "Formate",
    "profile": "Profil",
    "removed": "alte Formate entfernt",
    "languages": "Sprachen",
    "default": "Standard für neue Titel",
}
"""What a sync changed, as the German history sentence says it (``Outcome.changed``)."""

type State = Literal["done", "unchanged", "skipped", "failed"]


class Services(Protocol):
    """What the rules need: ``filmarr.connections.Connections`` is one."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...

    def bazarr(self) -> AbstractAsyncContextManager[SubtitleManager]: ...

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]: ...


class QualityError(Exception):
    """A call that cannot be done now. ``code`` for the API: ``disabled`` (the rules are off),
    ``unreachable`` (a service cannot be asked, or says no), ``busy`` (a sync or an apply is
    running). The message is English, for the logs."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Outcome:
    """What one service did with the rules."""

    service: ServiceKind
    state: State
    profile_id: int | None = None
    changed: tuple[str, ...] = ()
    """What was written: ``formats``, ``profile``, ``languages``, ``default``; ``removed``
    when custom formats of Filmarr that are not wanted any more were deleted."""
    reason: str | None = None
    """``skipped``: ``no_connection`` or ``no_languages``."""
    error: str | None = None
    """``failed``: the service's words or ours, English, without credentials."""


@dataclass(frozen=True)
class Report:
    at: datetime
    actor: str
    outcomes: tuple[Outcome, ...]

    @property
    def changed(self) -> bool:
        return any(outcome.changed for outcome in self.outcomes)

    @property
    def failed(self) -> bool:
        return any(outcome.state == "failed" for outcome in self.outcomes)

    def outcome(self, service: ServiceKind) -> Outcome | None:
        return next((entry for entry in self.outcomes if entry.service is service), None)


@dataclass(frozen=True)
class Counts:
    """Titles of one service: how many are on the profile, how many there are."""

    service: ServiceKind
    on_profile: int
    total: int
    by_profile: dict[str, int] = field(default_factory=dict)
    """The titles that are not on it, by the name of the profile they are on now (empty
    name: none)."""

    @property
    def to_move(self) -> int:
        return self.total - self.on_profile


@dataclass(frozen=True)
class ServiceCheck:
    service: ServiceKind
    connected: bool
    profile_id: int | None = None
    """Id of the profile "Filmarr" in the service; ``None``: there is none yet."""
    counts: Counts | None = None
    error: str | None = None


@dataclass(frozen=True)
class SeerrCheck:
    """The profile Seerr gives a title it adds, against the one Filmarr keeps."""

    service: ServiceKind
    server: str
    default_profile_id: int | None
    ok: bool


@dataclass(frozen=True)
class Status:
    enabled: bool
    services: tuple[ServiceCheck, ...]
    seerr: tuple[SeerrCheck, ...]
    seerr_error: str | None
    last: Report | None


@dataclass(frozen=True)
class Applied:
    """What ``apply`` moved, per service."""

    report: Report
    moved: dict[ServiceKind, int]
    failed: dict[ServiceKind, str] = field(default_factory=dict)
    sources: tuple[str, ...] = ()
    """What the sync should look at again (``Syncer.nudge``)."""


@dataclass
class _Move:
    """What moving the titles of one service came to: what was done before it stopped, and why
    it stopped."""

    done: int = 0
    before: Counter[str] = field(default_factory=Counter)
    """The profiles of the titles that were moved, by name (empty name: none)."""
    ids: list[int] = field(default_factory=list)
    error: str | None = None


@asynccontextmanager
async def _asking(service: ServiceKind) -> AsyncIterator[None]:
    """Turns what can go wrong with a service into ``QualityError`` with the service named."""
    try:
        yield
    except (PlanError, QualityError):
        raise
    except (IntegrationError, UnreadableCredentialsError, TimeoutError) as exc:
        raise PlanError(_worded(service, exc)) from exc


def _busy() -> QualityError:
    return QualityError("busy", "the quality rules are being written to the services right now")


def _note(changed: list[str], what: str) -> None:
    if what not in changed:
        changed.append(what)


def _words(changed: Sequence[str]) -> str:
    return ", ".join(_CHANGE_WORDS.get(what, what) for what in changed)


def _worded(service: ServiceKind, exc: Exception) -> str:
    """The error with the service named once: the adapters' own messages begin with it."""
    words = str(exc) or type(exc).__name__
    prefix = f"{_NAMES[service]}: "
    return words if words.startswith(prefix) else prefix + words


async def _titles(kind: ServiceKind, service: MediaManager) -> Sequence[Movie | Series]:
    """Every film of Radarr or every series of Sonarr."""
    if kind is ServiceKind.RADARR:
        return await cast(MovieManager, service).movies()
    return await cast(SeriesManager, service).all_series()


def _bazarr_name(names: dict[int, str], profile: int | None) -> str:
    return names.get(profile, "") if profile is not None else ""


def _bazarr_counts(
    ours: int | None,
    names: dict[int, str],
    movies: dict[int, int | None],
    series: dict[int, int | None],
) -> Counts:
    """Bazarr's titles by the language profile they are on (empty name: none)."""
    values = [*movies.values(), *series.values()]
    others = Counter(
        _bazarr_name(names, profile) for profile in values if ours is None or profile != ours
    )
    return Counts(
        ServiceKind.BAZARR,
        on_profile=sum(1 for profile in values if ours is not None and profile == ours),
        total=len(values),
        by_profile=dict(others),
    )


class QualityRules:
    """Sync, plan and apply. One per application: it keeps the last report."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        services: Services,
    ) -> None:
        self._session_factory = session_factory
        self._services = services
        self._last: Report | None = None
        self._lock = asyncio.Lock()

    @property
    def last(self) -> Report | None:
        return self._last

    async def _config(self, kind: ServiceKind) -> ConnectionConfig | None:
        """The connection of a service, ``None`` where there is none. Credentials that cannot be
        read count as a service that cannot be asked."""
        try:
            return await self._services.config(kind)
        except UnreadableCredentialsError as exc:
            raise PlanError(_worded(kind, exc)) from exc

    def _manager(self, kind: ServiceKind) -> AbstractAsyncContextManager[MediaManager]:
        if kind is ServiceKind.RADARR:
            return cast(AbstractAsyncContextManager[MediaManager], self._services.radarr())
        return cast(AbstractAsyncContextManager[MediaManager], self._services.sonarr())

    # ----------------------------------------------------------------------------- sync

    async def sync(self, settings: QualitySettings, *, actor: str = SYSTEM) -> Report:
        """Write the rules to every service that is connected. A service that fails does not
        stop the others; its outcome says why. Refuses with ``busy`` while another sync or an
        apply is running (an apply writes the rules itself)."""
        if not settings.enabled:
            raise QualityError("disabled", "the quality rules are switched off")
        if self._lock.locked():
            raise _busy()
        async with self._lock:
            return await self._sync(settings, actor)

    async def _sync(self, settings: QualitySettings, actor: str) -> Report:
        outcomes = [
            await self._sync_manager(ServiceKind.RADARR, settings),
            await self._sync_manager(ServiceKind.SONARR, settings),
            await self._sync_bazarr(settings),
        ]
        report = Report(at=utcnow(), actor=actor, outcomes=tuple(outcomes))
        self._last = report
        for outcome in report.outcomes:
            if outcome.state == "failed":
                logger.warning(
                    "Quality rules not written to %s: %s", _NAMES[outcome.service], outcome.error
                )
        if report.changed:
            await self._record_sync(report)
        return report

    async def _sync_manager(self, kind: ServiceKind, settings: QualitySettings) -> Outcome:
        manager = self._manager(kind)
        changed: list[str] = []
        try:
            if await self._config(kind) is None:
                return Outcome(kind, "skipped", reason="no_connection")
            async with _asking(kind), manager as service:
                plan = build_manager_plan(
                    kind, settings, await service.quality_options(), await service.languages()
                )
                # Noted as soon as something was written: a refusal half-way must still say
                # what already changed (and so reach the history).
                for draft in plan.formats:
                    if (await service.save_custom_format(draft)).changed:
                        _note(changed, "formats")
                saved = await service.save_quality_profile(plan.profile)
                if saved.changed:
                    _note(changed, "profile")
                wanted = {draft.name for draft in plan.formats}
                stale = [
                    entry
                    for entry in await service.custom_formats()
                    if entry.name.startswith(FORMAT_PREFIX) and entry.name not in wanted
                ]
                for entry in stale:
                    await service.delete_custom_format(entry.id)
                    _note(changed, "removed")
        except PlanError as exc:
            return Outcome(kind, "failed", error=str(exc), changed=tuple(changed))
        return Outcome(
            kind, "done" if changed else "unchanged", profile_id=saved.id, changed=tuple(changed)
        )

    async def _sync_bazarr(self, settings: QualitySettings) -> Outcome:
        kind = ServiceKind.BAZARR
        draft = build_subtitle_draft(settings)
        changed: list[str] = []
        try:
            if await self._config(kind) is None:
                return Outcome(kind, "skipped", reason="no_connection")
            if draft is None:
                return Outcome(kind, "skipped", reason="no_languages")
            async with _asking(kind), self._services.bazarr() as bazarr:
                saved = await bazarr.save_language_profile(draft)
                if saved.changed:
                    changed.append("languages")
                if await bazarr.set_default_language_profile(saved.id):
                    changed.append("default")
        except PlanError as exc:
            return Outcome(kind, "failed", error=str(exc), changed=tuple(changed))
        return Outcome(
            kind, "done" if changed else "unchanged", profile_id=saved.id, changed=tuple(changed)
        )

    # --------------------------------------------------------------------------- status

    async def status(self, settings: QualitySettings) -> Status:
        """Where things stand now: asks the services, reads Filmarr's own copy for the counts."""
        checks: list[ServiceCheck] = []
        ids: dict[ServiceKind, int] = {}
        counts = await self._counts()
        for kind in (ServiceKind.RADARR, ServiceKind.SONARR):
            check = await self._check_manager(kind, counts.get(kind))
            checks.append(check)
            if check.profile_id is not None:
                ids[kind] = check.profile_id
        checks.append(await self._check_bazarr())
        # Switched off, Filmarr asks nothing of Seerr and asks nothing of a person.
        seerr, seerr_error = await self._check_seerr(ids) if settings.enabled else ([], None)
        return Status(
            enabled=settings.enabled,
            services=tuple(checks),
            seerr=tuple(seerr),
            seerr_error=seerr_error,
            last=self._last,
        )

    async def _counts(self) -> dict[ServiceKind, Counts]:
        """From the copy of the sync: no call to the services."""
        async with self._session_factory() as session:
            rows = (
                await session.execute(
                    select(Connection.kind, TitleInstance.quality_profile, func.count())
                    .join(Connection, Connection.id == TitleInstance.connection_id)
                    .where(Connection.kind.in_([ServiceKind.RADARR, ServiceKind.SONARR]))
                    .group_by(Connection.kind, TitleInstance.quality_profile)
                )
            ).all()
        found: dict[ServiceKind, Counter[str]] = {}
        for kind, profile, number in rows:
            found.setdefault(ServiceKind(kind), Counter())[profile or ""] += number
        return {
            kind: Counts(
                service=kind,
                on_profile=profiles.get(PROFILE_NAME, 0),
                total=sum(profiles.values()),
                by_profile={name: n for name, n in profiles.items() if name != PROFILE_NAME},
            )
            for kind, profiles in found.items()
        }

    async def _check_manager(self, kind: ServiceKind, counts: Counts | None) -> ServiceCheck:
        manager = self._manager(kind)
        try:
            if await self._config(kind) is None:
                return ServiceCheck(kind, connected=False)
            async with _asking(kind), manager as service:
                profile_id = next(
                    (p.id for p in await service.quality_profiles() if p.name == PROFILE_NAME),
                    None,
                )
        except PlanError as exc:
            return ServiceCheck(kind, connected=True, error=str(exc), counts=counts)
        return ServiceCheck(kind, connected=True, profile_id=profile_id, counts=counts)

    async def _check_bazarr(self) -> ServiceCheck:
        kind = ServiceKind.BAZARR
        try:
            if await self._config(kind) is None:
                return ServiceCheck(kind, connected=False)
            async with _asking(kind), self._services.bazarr() as bazarr:
                names = {p.id: p.name for p in await bazarr.language_profiles()}
                profile_id = next(
                    (pid for pid, name in names.items() if name == PROFILE_NAME), None
                )
                counts = None
                if profile_id is not None:
                    counts = _bazarr_counts(
                        profile_id,
                        names,
                        await bazarr.movie_profiles(),
                        await bazarr.series_profiles(),
                    )
        except PlanError as exc:
            return ServiceCheck(kind, connected=True, error=str(exc))
        return ServiceCheck(kind, connected=True, profile_id=profile_id, counts=counts)

    async def _check_seerr(
        self, ids: dict[ServiceKind, int]
    ) -> tuple[list[SeerrCheck], str | None]:
        """What profile Seerr gives a new title: unless that is "Filmarr", a request made in
        Seerr starts with another profile and is only moved later."""
        try:
            if await self._services.config(ServiceKind.SEERR) is None:
                return [], None
            async with self._services.seerr() as seerr:
                servers = await seerr.list_servers()
        except (IntegrationError, UnreadableCredentialsError, TimeoutError) as exc:
            return [], str(exc) or type(exc).__name__
        checks = [
            SeerrCheck(
                service=server.kind,
                server=server.name,
                default_profile_id=server.default_profile_id,
                ok=ids.get(server.kind) is not None
                and server.default_profile_id == ids[server.kind],
            )
            for server in servers
            if server.is_default and not server.is_4k
        ]
        return checks, None

    # ----------------------------------------------------------------------- apply plan

    async def plan(self, settings: QualitySettings) -> dict[ServiceKind, Counts]:
        """How many titles are not on the profile, per service, as the services say now.

        Radarr and Sonarr: read from the service itself (the copy may be minutes old). A
        service without the profile yet counts all its titles.
        """
        if not settings.enabled:
            raise QualityError("disabled", "the quality rules are switched off")
        found: dict[ServiceKind, Counts] = {}
        try:
            for kind in (ServiceKind.RADARR, ServiceKind.SONARR):
                counts = await self._live_counts(kind)
                if counts is not None:
                    found[kind] = counts
            # Without a subtitle language Filmarr changes nothing in Bazarr (see apply).
            bazarr = (
                await self._live_bazarr_counts()
                if build_subtitle_draft(settings) is not None
                else None
            )
        except PlanError as exc:
            raise QualityError("unreachable", str(exc)) from exc
        if bazarr is not None:
            found[ServiceKind.BAZARR] = bazarr
        return found

    async def _live_counts(self, kind: ServiceKind) -> Counts | None:
        if await self._config(kind) is None:
            return None
        manager = self._manager(kind)
        async with _asking(kind), manager as service:
            profiles = {p.id: p.name for p in await service.quality_profiles()}
            ours = next((pid for pid, name in profiles.items() if name == PROFILE_NAME), None)
            entries = await _titles(kind, service)
        by_profile: Counter[str] = Counter()
        on = 0
        for entry in entries:
            if ours is not None and entry.quality_profile_id == ours:
                on += 1
            else:
                by_profile[profiles.get(entry.quality_profile_id or -1, "")] += 1
        return Counts(kind, on_profile=on, total=len(entries), by_profile=dict(by_profile))

    async def _live_bazarr_counts(self) -> Counts | None:
        if await self._config(ServiceKind.BAZARR) is None:
            return None
        async with _asking(ServiceKind.BAZARR), self._services.bazarr() as bazarr:
            names = {p.id: p.name for p in await bazarr.language_profiles()}
            ours = next((pid for pid, name in names.items() if name == PROFILE_NAME), None)
            movies = await bazarr.movie_profiles()
            series = await bazarr.series_profiles()
        return _bazarr_counts(ours, names, movies, series)

    # -------------------------------------------------------------------------- apply

    async def apply(self, settings: QualitySettings, *, actor: str) -> Applied:
        """``sync``, then every title that is not on the profile moves onto it.

        What went wrong is in ``failed`` (a service whose sync failed, or whose move stopped
        half-way); what was moved before it stopped still counts and is recorded.
        """
        if not settings.enabled:
            raise QualityError("disabled", "the quality rules are switched off")
        if self._lock.locked():
            raise _busy()
        async with self._lock:
            report = await self._sync(settings, actor)
            moved: dict[ServiceKind, int] = {}
            failed: dict[ServiceKind, str] = {
                outcome.service: outcome.error or "the rules could not be written"
                for outcome in report.outcomes
                if outcome.state == "failed"
            }
            previous: dict[str, dict[str, int]] = {}
            for kind in SERVICES:
                outcome = report.outcome(kind)
                if outcome is None or outcome.profile_id is None:
                    continue
                if kind is ServiceKind.BAZARR:
                    move = await self._move_bazarr(outcome.profile_id)
                else:
                    move = await self._move_manager(kind, outcome.profile_id)
                if move.error is not None:
                    failed[kind] = move.error
                if move.error is None or move.done:
                    moved[kind] = move.done
                    previous[kind.value] = dict(move.before)
                if move.ids:
                    await self._mark_moved(kind, move.ids)
        for kind, message in failed.items():
            logger.warning("Titles not moved onto the profile in %s: %s", _NAMES[kind], message)
        await self._record_apply(actor, moved, previous, failed)
        sources = tuple(
            f"{kind.value}.titles"
            for kind in (ServiceKind.RADARR, ServiceKind.SONARR)
            if moved.get(kind)
        )
        return Applied(report=report, moved=moved, failed=failed, sources=sources)

    async def _move_manager(self, kind: ServiceKind, profile_id: int) -> _Move:
        move = _Move()
        manager = self._manager(kind)
        try:
            async with _asking(kind), manager as service:
                profiles = {p.id: p.name for p in await service.quality_profiles()}
                entries = await _titles(kind, service)
                todo = [
                    entry
                    for entry in entries
                    if entry.quality_profile_id != profile_id and entry.id is not None
                ]
                editor = cast(MovieManager | SeriesManager, service)
                for start in range(0, len(todo), CHUNK):
                    chunk = [entry for entry in todo[start : start + CHUNK] if entry.id is not None]
                    ids = [entry.id for entry in chunk if entry.id is not None]
                    await editor.set_quality_profile(ids, profile_id)
                    move.done += len(ids)
                    move.ids.extend(ids)
                    move.before.update(
                        profiles.get(entry.quality_profile_id or -1, "") for entry in chunk
                    )
        except PlanError as exc:
            move.error = str(exc)
        return move

    async def _move_bazarr(self, profile_id: int) -> _Move:
        move = _Move()
        try:
            async with _asking(ServiceKind.BAZARR), self._services.bazarr() as bazarr:
                names = {p.id: p.name for p in await bazarr.language_profiles()}
                movies = {
                    i: p for i, p in (await bazarr.movie_profiles()).items() if p != profile_id
                }
                series = {
                    i: p for i, p in (await bazarr.series_profiles()).items() if p != profile_id
                }
                titles = list(movies)
                for start in range(0, len(titles), BAZARR_CHUNK):
                    chunk = titles[start : start + BAZARR_CHUNK]
                    await bazarr.assign_movie_profile(chunk, profile_id)
                    move.done += len(chunk)
                    move.before.update(_bazarr_name(names, movies[i]) for i in chunk)
                titles = list(series)
                for start in range(0, len(titles), BAZARR_CHUNK):
                    chunk = titles[start : start + BAZARR_CHUNK]
                    await bazarr.assign_series_profile(chunk, profile_id)
                    move.done += len(chunk)
                    move.before.update(_bazarr_name(names, series[i]) for i in chunk)
        except PlanError as exc:
            move.error = str(exc)
        return move

    async def _mark_moved(self, kind: ServiceKind, ids: list[int]) -> None:
        """Puts the moved titles on the profile in Filmarr's copy too, so the page shows it
        at once instead of after the next sync (which finds the same)."""
        async with self._session_factory() as session:
            owners = select(Connection.id).where(Connection.kind == kind)
            for start in range(0, len(ids), CHUNK):
                await session.execute(
                    update(TitleInstance)
                    .where(
                        TitleInstance.connection_id.in_(owners),
                        TitleInstance.service_id.in_(ids[start : start + CHUNK]),
                    )
                    .values(quality_profile=PROFILE_NAME)
                )
            await session.commit()

    # ------------------------------------------------------------------------- history

    async def _record_sync(self, report: Report) -> None:
        written = [
            f"{_NAMES[outcome.service]} ({_words(outcome.changed)})"
            for outcome in report.outcomes
            if outcome.changed
        ]
        async with self._session_factory() as session:
            record(
                session,
                SYNCED,
                f"Die Qualitätsregeln wurden abgeglichen: {', '.join(written)}",
                actor=report.actor,
                data={
                    "services": {
                        outcome.service.value: {
                            "state": outcome.state,
                            "changed": list(outcome.changed),
                        }
                        for outcome in report.outcomes
                    }
                },
            )
            await session.commit()

    async def _record_apply(
        self,
        actor: str,
        moved: dict[ServiceKind, int],
        previous: dict[str, dict[str, int]],
        failed: dict[ServiceKind, str],
    ) -> None:
        if not moved and not failed:
            return
        parts = [f"{number} in {_NAMES[kind]}" for kind, number in moved.items() if number]
        if parts:
            sentence = f"Das Profil „{PROFILE_NAME}“ wurde auf Titel angewendet: {', '.join(parts)}"
        elif failed:
            sentence = f"Das Profil „{PROFILE_NAME}“ wurde auf keinen Titel angewendet"
        else:
            sentence = f"Alle Titel hatten das Profil „{PROFILE_NAME}“ schon"
        if failed:
            sentence += f"; fehlgeschlagen: {', '.join(_NAMES[kind] for kind in failed)}"
        async with self._session_factory() as session:
            record(
                session,
                APPLIED,
                sentence,
                actor=actor,
                data={
                    "moved": {kind.value: number for kind, number in moved.items()},
                    "from": previous,
                    "failed": [kind.value for kind in failed],
                },
            )
            await session.commit()
