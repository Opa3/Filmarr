"""Carrying out what a person (or Hermes) chose for an intervention (FP-14.5).

Every option calls the service through the adapters (``Services``; ``filmarr.connections.
Connections`` is one) and then stands in the history as ``action.*``, with whoever chose it as
actor: the login, or ``hermes``. Nothing here runs without such a choice; the detection only
opens and closes interventions.

Filmarr keeps download IDs in lower case, Radarr and Sonarr want them as they wrote them, and
queue entries come and go. So before a download is touched, the queue of the service is read
again and its entries are found by their download ID, whatever the case.

"Other release" works while a download of the title still sits in the queue: that download is
removed and its release blocked first, then the new one is loaded. ``ReleaseList.replaces``
names what goes, so a page or Hermes can say it before anyone decides.

Releases that were offered are kept here for 30 minutes under an ID of Filmarr's own
(``ReleaseChoice.id``): the ``guid`` of a release can be a link with a passkey and never leaves
the server. Searching subtitles and the hits of the providers go through
``core/subtitles/desk.py``, which the page "Untertitel" uses as well (FP-16).
"""

import hashlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.state import CheckOutcome
from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.events import record
from filmarr.core.requests.decide import Decision, DecisionError, decide_request
from filmarr.core.subtitles.desk import SubtitleChoice, SubtitleDesk, SubtitleError, Target
from filmarr.core.titles.events import display_name, title_data
from filmarr.db.base import utcnow
from filmarr.db.models.problems import ACTIVE_STATES, Problem, ProblemKind
from filmarr.db.models.titles import Title
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.indexers.base import IndexerManager
from filmarr.integrations.managers.base import (
    Episode,
    ImportCandidate,
    ImportChoice,
    MediaFile,
    MediaManager,
    MovieManager,
    Quality,
    QueueItem,
    Release,
    SeriesManager,
    collect_pages,
)
from filmarr.integrations.mediaserver.base import MediaServer
from filmarr.integrations.portal.base import PortalNotFoundError, RequestPortal
from filmarr.integrations.subtitles.base import SubtitleManager

from . import replace, store
from .options import Option
from .replace import Replacement
from .scan import ScanWatch
from .store import ProblemError

logger = logging.getLogger(__name__)

REMEMBER = timedelta(minutes=30)
"""How long offered releases can be chosen. Radarr and Sonarr forget their hits after 30
minutes as well. Subtitles: ``core.subtitles.desk.REMEMBER``, the same."""
WAIT_FOR = timedelta(hours=1)
"""What "wait" puts the intervention off by."""
COMMENT_LENGTH = 1000
"""The longest answer to a report."""

IMPORT_STARTED = "action.import_started"
IMPORT_RETRIED = "action.import_retried"
RELEASE_GRABBED = "action.release_grabbed"
DOWNLOAD_REMOVED = "action.download_removed"
SEARCH_STARTED = "action.search_started"
FILE_REPLACED = "action.file_replaced"
"""The file was deleted, its release blocked and another one searched. ``error`` in its data:
the file is gone, but a later step failed."""
LIBRARY_SCANNED = "action.library_scanned"
SUBTITLES_SEARCHED = "action.subtitles_searched"
SUBTITLE_DOWNLOADED = "action.subtitle_downloaded"
INDEXER_TESTED = "action.indexer_tested"
ISSUE_RESOLVED = "action.issue_resolved"
ISSUE_COMMENTED = "action.issue_commented"

_SERVICE_NAMES = {
    "radarr": "Radarr",
    "sonarr": "Sonarr",
    "jellyfin": "Jellyfin",
    "bazarr": "Bazarr",
    "prowlarr": "Prowlarr",
    "seerr": "Seerr",
}


class ActionError(Exception):
    """An option that was not carried out, or only in part.

    ``code`` for the API: ``unknown_problem``, ``closed`` (no longer open), ``not_offered``
    (not an option of this intervention), ``invalid`` (something is missing, a release or a
    season), ``expired`` (the release or subtitle offered is no longer known: search again),
    ``changed`` (the file is not the one that was looked at: look again),
    ``not_allowed`` (the service refuses to load that release at all), ``no_connection``,
    ``gone`` (the download or request is no longer there), ``nothing_to_import``, ``refused``
    (the service said no, its words in the message), ``csrf``, ``auth``, ``unreachable``.

    ``done``: what had been done before it failed. ``removed``: the old download is already
    removed and blocked but the new release could not be loaded. ``file_deleted``: the file is
    gone, but its release could not be blocked or no other one searched. The message is English,
    for the logs, and never carries credentials or download links.
    """

    def __init__(
        self, code: str, message: str, *, done: str | None = None, reason: str | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.done = done
        self.reason = reason
        """Seerr's reason for a refusal (``RefusalReason``)."""


_FROM_SERVICE = frozenset(
    {"gone", "nothing_to_import", "not_allowed", "refused", "csrf", "auth", "unreachable"}
)
"""Failures that are noted on the intervention (``action_error``): the service was asked."""


class Services(Protocol):
    """What the actions need: ``filmarr.connections.Connections`` is one."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]: ...

    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]: ...

    def bazarr(self) -> AbstractAsyncContextManager[SubtitleManager]: ...

    def prowlarr(self) -> AbstractAsyncContextManager[IndexerManager]: ...

    async def check_now(self, connection_id: int) -> tuple[ServiceStatus, CheckOutcome]: ...


@dataclass(frozen=True)
class Choice:
    """What an option needs besides the intervention."""

    release_id: str | None = None
    """``other_release``, ``pick_release``: a ``ReleaseChoice.id`` of ``Actions.releases``."""
    subtitle_id: str | None = None
    """``pick_subtitles``: a ``SubtitleChoice.id`` of ``Actions.subtitles``."""
    reason: str | None = None
    """``decline``: why, for Filmarr's history."""
    comment: str | None = None
    """``comment``: the answer to the report, sent to Seerr."""
    file_id: int | None = None
    """``replace_file``: the file ``Actions.replacement`` named. Another one is not deleted."""


@dataclass(frozen=True)
class Outcome:
    problem_id: int
    option: Option
    message: str
    """What happened, in English, for the logs; pages and Hermes say it in their own words."""
    ok: bool = True
    """``False``: carried out, but the answer is bad news (the test of an indexer or a
    connection failed)."""
    sources: tuple[str, ...] = ()
    """What the sync should look at again now (``Syncer.nudge``)."""
    items: dict[ServiceKind, tuple[int, ...]] = field(default_factory=dict)
    """Films (Radarr) or series (Sonarr) the sync should look at again, by their ID there."""
    ask_services: bool = False
    """The detection that asks the services (``from_services``) should look again."""
    ask_reports: bool = False
    """The reports in Seerr should be read again (``problems.reports``)."""
    data: dict[str, Any] = field(default_factory=dict)
    """The facts of the ``action.*`` entry (the release loaded, what it replaced ...), for a
    sentence of its own (Hermes)."""


@dataclass(frozen=True)
class ReleaseChoice:
    """A hit of the interactive search, without its ``guid``."""

    id: str
    title: str
    indexer: str | None
    protocol: str
    size_bytes: int
    age: timedelta | None
    seeders: int | None
    leechers: int | None
    quality: str | None
    languages: tuple[str, ...]
    custom_formats: tuple[str, ...]
    custom_format_score: int
    approved: bool
    """The service would take it on its own."""
    rejections: tuple[str, ...]
    """Why it would not, in its own words."""
    download_allowed: bool
    """``False``: the service refuses to load it even on request."""
    season_number: int | None
    episode_numbers: tuple[int, ...]
    full_season: bool


@dataclass(frozen=True)
class ReleaseList:
    releases: tuple[ReleaseChoice, ...]
    """In the order of the service, best first."""
    replaces: tuple[str, ...]
    """Downloads of the title in the queue (release names) that are removed and blocked
    before a release of this list is loaded."""
    season: int | None
    """The season searched (series)."""
    seasons: tuple[int, ...]
    """The seasons this intervention is about (series)."""


@dataclass(frozen=True)
class ReplacedFile:
    """A file the service has now and an import would replace."""

    quality: str | None
    size_bytes: int


@dataclass(frozen=True)
class ImportFile:
    """A file of a finished download, and whether "import" takes it."""

    name: str
    size_bytes: int
    quality: str | None
    target: str | None
    """What it is imported as: the film, or episodes like ``S01E02``."""
    rejections: tuple[str, ...]
    chosen: bool
    """Imported by "import": the largest file per film or episode (no samples). Others stay."""
    replaces: tuple[ReplacedFile, ...] = ()
    """The files of the film or of its episodes that go when this one is imported."""


@dataclass(frozen=True)
class _Case:
    """What an option needs to know of the intervention, read once before the services are
    asked (no session stays open while they answer)."""

    id: int
    kind: ProblemKind
    options: tuple[Option, ...]
    data: dict[str, Any]
    title_id: int | None
    connection_id: int | None
    download_id: str | None
    request_id: int | None
    name: str | None
    facts: dict[str, Any]
    """``title_data`` of the title, for the events."""

    @property
    def service(self) -> str | None:
        service = self.data.get("service")
        return service if isinstance(service, str) else None

    @property
    def item_id(self) -> int | None:
        item = self.data.get("item_id")
        return item if isinstance(item, int) else None

    @property
    def seasons(self) -> tuple[int, ...]:
        seasons = self.data.get("seasons") or []
        return tuple(sorted({int(s) for s in seasons if isinstance(s, int)}))

    @property
    def release(self) -> str | None:
        release = self.data.get("release")
        return release if isinstance(release, str) and release else None

    @property
    def label(self) -> str:
        """The title in a German sentence: „Name“, the release, what Seerr calls a title Filmarr
        does not know, or "den Titel"."""
        name = self.name or self.release or self.data.get("media_name")
        return f"„{name}“" if name else "den Titel"

    @property
    def service_name(self) -> str:
        return _SERVICE_NAMES.get(self.service or "", self.service or "der Dienst")


@dataclass(frozen=True)
class _Done:
    """What a handler did: the ``action.*`` entry (if any) and what the sync should do."""

    message: str
    event_type: str | None = None
    sentence: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    ok: bool = True
    sources: tuple[str, ...] = ()
    items: dict[ServiceKind, tuple[int, ...]] = field(default_factory=dict)
    ask_services: bool = False
    ask_reports: bool = False
    noted: bool = False
    """The handler already noted the choice on the intervention."""


class _Offers:
    """Releases that were offered, for ``REMEMBER``."""

    def __init__(self) -> None:
        self._items: dict[tuple[int, str], tuple[datetime, Any]] = {}

    def keep(self, problem_id: int, key: str, value: Any, now: datetime) -> None:
        self._prune(now)
        self._items[(problem_id, key)] = (now + REMEMBER, value)

    def take(self, problem_id: int, key: str, now: datetime) -> Any | None:
        found = self._items.get((problem_id, key))
        if found is None or found[0] <= now:
            return None
        return found[1]

    def _prune(self, now: datetime) -> None:
        for key in [key for key, (until, _) in self._items.items() if until <= now]:
            del self._items[key]


def _offer_id(problem_id: int, *parts: object) -> str:
    text = ":".join(str(part) for part in (problem_id, *parts))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


@asynccontextmanager
async def _asking(what: str) -> AsyncIterator[None]:
    """Turn the errors of an adapter into ``ActionError`` s."""
    try:
        yield
    except ActionError:
        raise
    except IntegrationAuthError as exc:
        raise ActionError("csrf" if "CSRF" in str(exc) else "auth", str(exc)) from exc
    except IntegrationResponseError as exc:
        code = "gone" if exc.status_code == 404 else "refused"
        raise ActionError(code, str(exc)) from exc
    except (IntegrationError, TimeoutError) as exc:
        logger.info("%s: %s", what, exc)
        raise ActionError("unreachable", str(exc) or type(exc).__name__) from exc
    except UnreadableCredentialsError as exc:
        raise ActionError("auth", str(exc)) from exc


@asynccontextmanager
async def _reported() -> AsyncIterator[None]:
    """Seerr says a report that somebody deleted meanwhile is not there."""
    try:
        yield
    except PortalNotFoundError as exc:
        raise ActionError("gone", str(exc)) from exc


@asynccontextmanager
async def _expired() -> AsyncIterator[None]:
    """Radarr and Sonarr answer 404 to a grab once they forgot their hits (30 minutes)."""
    try:
        yield
    except IntegrationResponseError as exc:
        if exc.status_code != 404:
            raise
        raise ActionError("expired", "the service forgot its hits: search again") from exc


def _same_download(entry: QueueItem, download_id: str | None) -> bool:
    return bool(download_id and entry.download_id and entry.download_id.lower() == download_id)


def _one_per_download(entries: Sequence[QueueItem]) -> list[QueueItem]:
    """One entry per download: Sonarr lists a season pack once per episode, and removing one
    of them removes the download."""
    seen: set[str] = set()
    found: list[QueueItem] = []
    for entry in entries:
        key = entry.download_id.lower() if entry.download_id else f"#{entry.id}"
        if key not in seen:
            seen.add(key)
            found.append(entry)
    return found


def _quality(quality: Quality | None) -> str | None:
    return quality.name if quality is not None else None


def _replaced_file(file: MediaFile) -> ReplacedFile:
    return ReplacedFile(quality=_quality(file.quality), size_bytes=file.size_bytes)


def _episode_codes(candidate: ImportCandidate) -> str | None:
    codes = [
        f"S{episode.season_number:02d}E{episode.episode_number:02d}"
        for episode in sorted(candidate.episodes, key=lambda e: (e.season_number, e.episode_number))
    ]
    return ", ".join(codes) or None


type _Handler = Callable[[_Case, Choice, str, str], Awaitable[_Done]]


class Actions:
    """The options of the interventions, against the services. One per application."""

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
        self._offers = _Offers()
        self._subtitles = SubtitleDesk(services, clock=clock)
        self.scans = ScanWatch(services, clock=clock)
        """The scan of Jellyfin that was asked for, and how far it is."""
        self._handlers: dict[Option, _Handler] = {
            Option.IMPORT: self._import,
            Option.RETRY_IMPORT: self._retry_import,
            Option.OTHER_RELEASE: self._grab,
            Option.PICK_RELEASE: self._grab,
            Option.BLOCKLIST_SEARCH: self._blocklist_search,
            Option.REMOVE: self._remove,
            Option.WAIT: self._wait,
            Option.SEARCH: self._search,
            Option.REPLACE_FILE: self._replace_file,
            Option.APPROVE: self._approve,
            Option.DECLINE: self._decline,
            Option.RETRY_REQUEST: self._retry_request,
            Option.SCAN_LIBRARY: self._scan_library,
            Option.SEARCH_SUBTITLES: self._search_subtitles,
            Option.PICK_SUBTITLES: self._pick_subtitle,
            Option.CHECK_SERVICE: self._check_service,
            Option.TEST_INDEXER: self._test_indexer,
            Option.RESOLVE_ISSUE: self._resolve_issue,
            Option.COMMENT: self._comment,
        }

    # ------------------------------------------------------------------------ choosing

    async def run(
        self,
        problem_id: int,
        option: Option,
        *,
        actor: str,
        who: str,
        choice: Choice | None = None,
    ) -> Outcome:
        """Carry out ``option``. ``actor`` goes into the history (the login, ``hermes``),
        ``who`` into the sentences. Raises ``ActionError``."""
        case = await self._case(problem_id)
        if option not in case.options:
            raise ActionError("not_offered", f"{option.value} is no option of {problem_id}")
        try:
            done = await self._handlers[option](case, choice or Choice(), actor, who)
        except ActionError as exc:
            if exc.code in _FROM_SERVICE or exc.done:
                await self._finish(case, option, actor, None, error=str(exc))
            logger.info("Intervention %d, %s by %s: %s", case.id, option.value, actor, exc)
            raise
        if not done.noted:
            await self._finish(case, option, actor, done)
        logger.info("Intervention %d, %s by %s: %s", case.id, option.value, actor, done.message)
        return Outcome(
            problem_id=case.id,
            option=option,
            message=done.message,
            ok=done.ok,
            sources=done.sources,
            items=done.items,
            ask_services=done.ask_services,
            ask_reports=done.ask_reports,
            data=dict(done.data),
        )

    async def _case(self, problem_id: int) -> _Case:
        async with self._session_factory() as session:
            try:
                row = await store.load(session, problem_id)
            except ProblemError as exc:
                raise ActionError(exc.code, str(exc)) from exc
            if row.closed_at is not None or row.state not in ACTIVE_STATES:
                raise ActionError("closed", f"intervention {row.id} is {row.state.value}")
            title = await session.get(Title, row.title_id) if row.title_id else None
            return _Case(
                id=row.id,
                kind=row.kind,
                options=store.options(row),
                data=dict(row.data or {}),
                title_id=row.title_id,
                connection_id=row.connection_id,
                download_id=row.download_id,
                request_id=row.request_id,
                name=display_name(title) if title else None,
                facts=title_data(title) if title else {},
            )

    async def _finish(
        self,
        case: _Case,
        option: Option,
        actor: str,
        done: _Done | None,
        *,
        error: str | None = None,
    ) -> None:
        now = self._clock()
        async with self._session_factory() as session:
            if done is not None and done.event_type is not None:
                self._record(session, case, done.event_type, done.sentence or "", actor, done.data)
            row = await session.get(Problem, case.id)
            if row is not None:
                store.note_action(row, option, actor=actor, now=now, error=error)
            await session.commit()

    def _record(
        self,
        session: AsyncSession,
        case: _Case,
        event_type: str,
        sentence: str,
        actor: str,
        data: dict[str, Any],
    ) -> None:
        facts: dict[str, Any] = {"problem_id": case.id, "problem": case.kind.value}
        facts.update(case.facts)
        if case.service:
            facts["service"] = case.service
        facts.update(data)
        record(
            session,
            event_type,
            sentence,
            actor=actor,
            data={key: value for key, value in facts.items() if value not in (None, [], ())},
            connection_id=case.connection_id,
            title_id=case.title_id,
        )

    def _offered(self, case: _Case, *options: Option) -> None:
        if not set(options) & set(case.options):
            raise ActionError("not_offered", f"intervention {case.id} offers none of these")

    async def _need(self, kind: ServiceKind) -> None:
        async with _asking(kind.value):
            config = await self._services.config(kind)
        if config is None:
            raise ActionError("no_connection", f"no active {kind.value} connection")

    @asynccontextmanager
    async def _manager(self, case: _Case) -> AsyncIterator[MediaManager]:
        if case.service == "radarr":
            async with self._radarr() as radarr:
                yield radarr
        elif case.service == "sonarr":
            async with self._sonarr() as sonarr:
                yield sonarr
        else:
            raise ActionError("invalid", f"intervention {case.id} names no Radarr or Sonarr")

    @asynccontextmanager
    async def _radarr(self) -> AsyncIterator[MovieManager]:
        await self._need(ServiceKind.RADARR)
        async with _asking("radarr"), self._services.radarr() as radarr:
            yield radarr

    @asynccontextmanager
    async def _sonarr(self) -> AsyncIterator[SeriesManager]:
        await self._need(ServiceKind.SONARR)
        async with _asking("sonarr"), self._services.sonarr() as sonarr:
            yield sonarr

    @staticmethod
    async def _queue(manager: MediaManager) -> list[QueueItem]:
        return await collect_pages(lambda number: manager.queue(page=number, page_size=200))

    async def _live(self, manager: MediaManager, case: _Case) -> list[QueueItem]:
        """The entries of the intervention's download, as the service lists them now."""
        return [e for e in await self._queue(manager) if _same_download(e, case.download_id)]

    def _replaced(self, case: _Case, queue: Sequence[QueueItem]) -> list[QueueItem]:
        """What goes before another release is loaded: the intervention's download and, for a
        film, every other download of it (a film has room for one)."""
        found = [e for e in queue if _same_download(e, case.download_id)]
        if case.service == "radarr" and case.item_id is not None:
            found += [e for e in queue if e.movie_id == case.item_id and e not in found]
        return _one_per_download(found)

    def _sync_items(self, case: _Case) -> dict[ServiceKind, tuple[int, ...]]:
        if case.item_id is None or case.service not in ("radarr", "sonarr"):
            return {}
        return {ServiceKind(case.service): (case.item_id,)}

    def _queue_sources(self, case: _Case) -> tuple[str, ...]:
        if case.service not in ("radarr", "sonarr"):
            return ()
        return (f"{case.service}.queue", f"{case.service}.history")

    # ------------------------------------------------------------------- what is offered

    async def releases(self, problem_id: int, *, season: int | None = None) -> ReleaseList:
        """Search the indexers now (interactive search) for the title of an intervention that
        offers another release. Takes a while. ``season``: for a series, which season (the
        first one of the intervention without it)."""
        case = await self._case(problem_id)
        self._offered(case, Option.OTHER_RELEASE, Option.PICK_RELEASE)
        if case.item_id is None:
            raise ActionError("invalid", f"intervention {case.id} has no title in the service")
        found: list[Release]
        if case.service == "radarr":
            async with self._radarr() as radarr:
                found = await radarr.releases(case.item_id)
                queue = await self._queue(radarr)
            season = None
        else:
            season = season if season is not None else next(iter(case.seasons), None)
            if season is None:
                raise ActionError("invalid", "a series is searched by season: name one")
            async with self._sonarr() as sonarr:
                found = await sonarr.releases(series_id=case.item_id, season_number=season)
                queue = await self._queue(sonarr)
        now = self._clock()
        choices: list[ReleaseChoice] = []
        for release in found:
            key = _offer_id(case.id, release.indexer_id, release.guid)
            self._offers.keep(case.id, key, release, now)
            choices.append(_release_choice(key, release))
        return ReleaseList(
            releases=tuple(choices),
            replaces=tuple(entry.title for entry in self._replaced(case, queue)),
            season=season,
            seasons=case.seasons,
        )

    async def import_preview(self, problem_id: int) -> list[ImportFile]:
        """The files of the intervention's download and which of them "import" takes."""
        case = await self._case(problem_id)
        self._offered(case, Option.IMPORT)
        async with self._manager(case) as manager:
            entries = await self._live(manager, case)
            if not entries or not entries[0].download_id:
                raise ActionError("gone", "the download is no longer in the queue")
            candidates = await manager.import_candidates(entries[0].download_id)
        picked = _choose(case, candidates, entries)
        replaced = await self._existing(case, picked)
        chosen = {id(c) for c, _ in picked}
        return [
            ImportFile(
                name=candidate.relative_path or candidate.name or candidate.path.rsplit("/", 1)[-1],
                size_bytes=candidate.size_bytes,
                quality=_quality(candidate.quality),
                target=(case.name if case.service == "radarr" else _episode_codes(candidate)),
                rejections=tuple(rejection.reason for rejection in candidate.rejections),
                chosen=id(candidate) in chosen,
                replaces=replaced.get(id(candidate), ()),
            )
            for candidate in candidates
        ]

    async def _existing(
        self, case: _Case, picked: Sequence[tuple[ImportCandidate, ImportChoice]]
    ) -> dict[int, tuple[ReplacedFile, ...]]:
        """What each picked file would replace (by ``id()`` of the candidate): the files the
        film, or the episodes it is imported as, have now."""
        if not picked:
            return {}
        if case.service == "radarr":
            candidate, choice = picked[0]
            if choice.movie_id is None:
                return {}
            async with self._radarr() as radarr:
                film = await radarr.movie(choice.movie_id)
            return {id(candidate): (_replaced_file(film.file),)} if film.file else {}
        found: dict[int, tuple[ReplacedFile, ...]] = {}
        async with self._sonarr() as sonarr:
            episodes: dict[int, Episode] = {}
            for series_id in {choice.series_id for _, choice in picked if choice.series_id}:
                listed = await sonarr.episodes(series_id, include_files=True)
                episodes.update({episode.id: episode for episode in listed})
        for candidate, choice in picked:
            files = {
                file.id: file
                for number in choice.episode_ids
                if (episode := episodes.get(number)) and (file := episode.file)
            }
            if files:
                found[id(candidate)] = tuple(_replaced_file(file) for file in files.values())
        return found

    async def replacement(self, problem_id: int) -> Replacement:
        """What "delete and search again" would delete and block now."""
        case = await self._case(problem_id)
        self._offered(case, Option.REPLACE_FILE)
        return await self._replacement(case)

    async def _replacement(self, case: _Case) -> Replacement:
        if case.item_id is None:
            raise ActionError("invalid", f"intervention {case.id} has no title in the service")
        if case.service == "radarr":
            async with self._radarr() as radarr:
                film = await radarr.movie(case.item_id)
                return replace.of_movie(film, await radarr.history_for_movie(case.item_id))
        season, episode = case.data.get("season"), case.data.get("episode")
        if not isinstance(season, int) or not isinstance(episode, int):
            raise ActionError("invalid", f"intervention {case.id} names no episode")
        async with self._sonarr() as sonarr:
            found = replace.of_episode(
                await sonarr.episodes(case.item_id, season_number=season, include_files=True),
                episode,
                await sonarr.history_for_series(case.item_id, season_number=season),
            )
        if found is None:
            raise ActionError("gone", f"Sonarr has no episode {episode} in season {season}")
        return found

    async def subtitles(self, problem_id: int) -> list[SubtitleChoice]:
        """Ask the providers what they have for the film of an intervention. Takes a while."""
        case = await self._case(problem_id)
        self._offered(case, Option.PICK_SUBTITLES)
        if case.item_id is None:
            raise ActionError("invalid", f"intervention {case.id} has no film in Radarr")
        async with _subtitle_errors():
            return await self._subtitles.find(_scope(case), Target.movie(case.item_id))

    # ------------------------------------------------------------------------ options

    async def _import(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        async with self._manager(case) as manager:
            entries = await self._live(manager, case)
            if not entries or not entries[0].download_id:
                raise ActionError("gone", "the download is no longer in the queue")
            candidates = await manager.import_candidates(entries[0].download_id)
            chosen = _choose(case, candidates, entries)
            if not chosen:
                raise ActionError("nothing_to_import", "no file the service could import as")
            await manager.manual_import([picked for _, picked in chosen])
        files = len(chosen)
        return _Done(
            f"manual import of {files} file(s) started",
            IMPORT_STARTED,
            f"{who} hat den Import von {case.label} in {case.service_name} angestoßen"
            + (f" ({files} Dateien)" if files > 1 else ""),
            {"release": case.release, "files": files},
            sources=self._queue_sources(case),
            items=self._sync_items(case),
        )

    async def _retry_import(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        async with self._manager(case) as manager:
            await manager.refresh_downloads()
        return _Done(
            "the service looks at its downloads again",
            IMPORT_RETRIED,
            f"{who} hat {case.service_name} den Download von {case.label} erneut prüfen lassen",
            {"release": case.release},
            sources=self._queue_sources(case),
        )

    async def _grab(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        if not choice.release_id:
            raise ActionError("invalid", "no release chosen")
        release = self._offers.take(case.id, choice.release_id, self._clock())
        if not isinstance(release, Release):
            raise ActionError("expired", "the release is no longer known: search again")
        if not release.download_allowed:
            raise ActionError("not_allowed", "the service does not load this release at all")
        if case.item_id is None:
            raise ActionError("invalid", f"intervention {case.id} has no title in the service")
        removed: list[str] = []
        try:
            if case.service == "radarr":
                async with self._radarr() as radarr:
                    await self._make_room(radarr, case, removed)
                    async with _expired():
                        await radarr.grab(
                            release.guid,
                            release.indexer_id,
                            movie_id=None if release.movie_id else case.item_id,
                        )
            else:
                async with self._sonarr() as sonarr:
                    await self._make_room(sonarr, case, removed)
                    async with _expired():
                        await sonarr.grab(
                            release.guid,
                            release.indexer_id,
                            series_id=None if release.series_id else case.item_id,
                        )
        except ActionError as exc:
            if not removed:
                raise
            # The old download is gone already: say so, and that the new one did not come.
            await self._removed_before_failure(case, removed, actor, who, exc)
            raise ActionError(exc.code, str(exc), done="removed") from exc
        sentence = f"{who} hat für {case.label} das Release „{release.title}“ geladen"
        if removed:
            sentence += "; " + _removed_text(removed) + " entfernt und gesperrt"
        return _Done(
            "release sent to the download client"
            + (f", {len(removed)} download(s) removed and blocked first" if removed else ""),
            RELEASE_GRABBED,
            sentence,
            {
                "release": release.title,
                "indexer": release.indexer,
                "quality": _quality(release.quality),
                "size_bytes": release.size_bytes or None,
                "replaced": removed,
                "rejections": list(release.rejections[:5]),
            },
            sources=self._queue_sources(case),
            items=self._sync_items(case),
        )

    async def _make_room(self, manager: MediaManager, case: _Case, removed: list[str]) -> None:
        """Remove and block what the new release replaces; ``removed`` gets the names of what
        went, also when a later step fails."""
        for entry in self._replaced(case, await self._queue(manager)):
            await manager.remove_from_queue(
                entry.id, remove_from_client=True, blocklist=True, skip_redownload=True
            )
            removed.append(entry.title)

    async def _removed_before_failure(
        self, case: _Case, removed: list[str], actor: str, who: str, error: ActionError
    ) -> None:
        async with self._session_factory() as session:
            self._record(
                session,
                case,
                DOWNLOAD_REMOVED,
                f"{who} hat {_removed_text(removed)} von {case.label} entfernt und gesperrt; "
                "das neue Release ließ sich nicht laden",
                actor,
                {"releases": removed, "blocklisted": True, "search": False, "error": error.code},
            )
            await session.commit()

    async def _blocklist_search(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        removed = await self._take_out(case, blocklist=True, search=True)
        return _Done(
            "download removed and blocked, the service searches again",
            DOWNLOAD_REMOVED,
            f"{who} hat {_removed_text(removed)} von {case.label} entfernt und gesperrt, "
            f"{case.service_name} sucht ein anderes Release",
            {"releases": removed, "blocklisted": True, "search": True},
            sources=self._queue_sources(case),
            items=self._sync_items(case),
        )

    async def _remove(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        removed = await self._take_out(case, blocklist=False, search=False)
        return _Done(
            "download removed",
            DOWNLOAD_REMOVED,
            f"{who} hat {_removed_text(removed)} von {case.label} entfernt",
            {"releases": removed, "blocklisted": False, "search": False},
            sources=self._queue_sources(case),
            items=self._sync_items(case),
        )

    async def _take_out(self, case: _Case, *, blocklist: bool, search: bool) -> list[str]:
        async with self._manager(case) as manager:
            entries = _one_per_download(await self._live(manager, case))
            if not entries:
                raise ActionError("gone", "the download is no longer in the queue")
            for entry in entries:
                await manager.remove_from_queue(
                    entry.id,
                    remove_from_client=True,
                    blocklist=blocklist,
                    skip_redownload=not search,
                )
        return [entry.title for entry in entries]

    async def _wait(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        now = self._clock()
        async with self._session_factory() as session:
            try:
                await store.snooze(session, case.id, until=now + WAIT_FOR, actor=actor, now=now)
            except ProblemError as exc:
                raise ActionError(exc.code, str(exc)) from exc
            await session.commit()
        return _Done("put off for an hour", noted=True)

    async def _search(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        if case.item_id is None:
            raise ActionError("invalid", f"intervention {case.id} has no title in the service")
        if case.service == "radarr":
            async with self._radarr() as radarr:
                await radarr.search_movies([case.item_id])
        else:
            async with self._sonarr() as sonarr:
                if case.seasons:
                    for season in case.seasons:
                        await sonarr.search_season(case.item_id, season)
                else:
                    await sonarr.search_series(case.item_id)
        return _Done(
            "search started",
            SEARCH_STARTED,
            f"{who} hat {case.service_name} erneut nach {case.label} suchen lassen",
            {"seasons": list(case.seasons)},
            sources=self._queue_sources(case),
        )

    async def _replace_file(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        """See ``core/problems/replace.py`` for the order of the steps."""
        found = await self._replacement(case)
        file = found.file
        if choice.file_id != (file.id if file else None):
            raise ActionError("changed", "the file is not the one that was looked at")
        deleted = blocked = False
        try:
            if case.service == "radarr":
                async with self._radarr() as radarr:
                    if file is not None:
                        await radarr.delete_movie_file(file.id)
                        deleted = True
                    if found.grab_id is not None:
                        await radarr.mark_failed(found.grab_id)
                        blocked = True
                    await radarr.search_movies([case.item_id or 0])
            else:
                async with self._sonarr() as sonarr:
                    if file is not None:
                        await sonarr.delete_episode_files([file.id])
                        deleted = True
                    if found.grab_id is not None:
                        await sonarr.mark_failed(found.grab_id)
                        blocked = True
                    await sonarr.search_episodes(found.episode_ids)
        except ActionError as exc:
            if not deleted:
                raise
            # The file is gone already: say so, and what did not come after it.
            done = self._file_replaced(case, found, who, blocked=blocked, searched=False)
            async with self._session_factory() as session:
                facts = {**done.data, "error": exc.code}
                self._record(session, case, FILE_REPLACED, done.sentence or "", actor, facts)
                await session.commit()
            raise ActionError(exc.code, str(exc), done="file_deleted") from exc
        return self._file_replaced(case, found, who, blocked=blocked, searched=True)

    def _file_replaced(
        self, case: _Case, found: Replacement, who: str, *, blocked: bool, searched: bool
    ) -> _Done:
        file = found.file
        steps: list[str] = []
        if file is not None:
            episodes = f" ({', '.join(file.episodes)})" if file.episodes else ""
            steps.append(f"die Datei von {case.label}{episodes} gelöscht")
        if blocked:
            steps.append(f"das Release „{found.release}“ gesperrt")
        if searched:
            what = "nach einem anderen" if steps else f"erneut nach {case.label}"
            steps.append(f"{case.service_name} {what} suchen lassen")
        sentence = f"{who} hat " + " und ".join(
            [", ".join(steps[:-1]), steps[-1]] if len(steps) > 1 else steps
        )
        if not searched:
            sentence += "; " + (
                "die neue Suche schlug fehl"
                if blocked or found.grab_id is None
                else "das Release ließ sich nicht sperren, gesucht wurde nicht"
            )
        return _Done(
            "file deleted, release blocked, searching another"
            if file is not None and blocked
            else "searching another release",
            FILE_REPLACED,
            sentence,
            {
                "release": found.release,
                "blocklisted": blocked,
                "deleted": file is not None,
                "quality": file.quality if file else None,
                "size_bytes": file.size_bytes if file else None,
                "episodes": list(file.episodes) if file else [],
                "search": searched,
            },
            sources=self._queue_sources(case),
            items=self._sync_items(case),
        )

    async def _approve(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        return await self._decide(case, "approve", actor, who, None)

    async def _decline(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        return await self._decide(case, "decline", actor, who, choice.reason)

    async def _retry_request(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        return await self._decide(case, "retry", actor, who, None)

    async def _decide(
        self, case: _Case, decision: Decision, actor: str, who: str, reason: str | None
    ) -> _Done:
        if case.request_id is None:
            raise ActionError("gone", f"intervention {case.id} has no request")
        async with self._session_factory() as session:
            try:
                decided = await decide_request(
                    session,
                    self._services,
                    case.request_id,
                    decision,
                    actor=actor,
                    who=who,
                    reason=reason,
                    now=self._clock(),
                )
            except DecisionError as exc:
                code = _DECISION_CODES.get(exc.code, exc.code)
                raise ActionError(
                    code, str(exc), reason=exc.reason.value if exc.reason else None
                ) from exc
        # ``decide_request`` wrote the history (``action.request_*``) itself.
        return _Done(
            f"request {decided.service_id} is {decided.status}", sources=("seerr.requests",)
        )

    async def _scan_library(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        await self._need(ServiceKind.JELLYFIN)
        async with _asking("jellyfin"), self._services.jellyfin() as jellyfin:
            joined = await self.scans.start(jellyfin)
        return _Done(
            "Jellyfin was already scanning its libraries"
            if joined
            else "Jellyfin scans its libraries",
            LIBRARY_SCANNED,
            f"{who} hat Jellyfin die Bibliotheken durchsuchen lassen, damit {case.label} erscheint",
        )

    async def _search_subtitles(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        if case.item_id is None:
            raise ActionError("invalid", f"intervention {case.id} has no title in the service")
        movie = case.data.get("title_kind") == "movie"
        target = Target.movie(case.item_id) if movie else Target.series(case.item_id)
        async with _subtitle_errors():
            await self._subtitles.search(target)
        return _Done(
            "Bazarr searched the missing subtitles",
            SUBTITLES_SEARCHED,
            f"{who} hat Bazarr die fehlenden Untertitel für {case.label} suchen lassen",
            {"languages": case.data.get("languages")},
            sources=("bazarr.subtitles",),
        )

    async def _pick_subtitle(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        if not choice.subtitle_id:
            raise ActionError("invalid", "no subtitle chosen")
        if case.item_id is None:
            raise ActionError("invalid", f"intervention {case.id} has no film in Radarr")
        async with _subtitle_errors():
            picked = await self._subtitles.load(
                _scope(case), Target.movie(case.item_id), choice.subtitle_id
            )
        language = picked.language
        return _Done(
            "subtitle loaded",
            SUBTITLE_DOWNLOADED,
            f"{who} hat für {case.label} Untertitel ({language}) von {picked.provider} geladen",
            {"language": language, "provider": picked.provider},
            sources=("bazarr.subtitles",),
        )

    async def _check_service(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        if case.connection_id is None:
            raise ActionError("gone", f"intervention {case.id} names no connection")
        try:
            _status, outcome = await self._services.check_now(case.connection_id)
        except LookupError as exc:  # the connection was deleted meanwhile
            raise ActionError("gone", str(exc)) from exc
        # The check writes ``connection.up`` or ``connection.down`` itself.
        return _Done(
            "reachable" if outcome.ok else f"still failing: {outcome.message}",
            ok=outcome.ok,
        )

    async def _resolve_issue(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        issue_id = self._issue(case)
        await self._need(ServiceKind.SEERR)
        async with _asking("seerr"), _reported(), self._services.seerr() as seerr:
            await seerr.resolve_issue(issue_id)
        return _Done(
            "the report is resolved",
            ISSUE_RESOLVED,
            f"{who} hat die Meldung zu {case.label} in Seerr als erledigt markiert",
            ask_reports=True,
        )

    async def _comment(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        issue_id = self._issue(case)
        if not choice.comment:
            raise ActionError("invalid", "a comment needs a text")
        await self._need(ServiceKind.SEERR)
        async with _asking("seerr"), _reported(), self._services.seerr() as seerr:
            await seerr.comment_issue(issue_id, choice.comment)
        return _Done(
            "comment sent",
            ISSUE_COMMENTED,
            f"{who} hat auf die Meldung zu {case.label} geantwortet",
            ask_reports=True,
        )

    @staticmethod
    def _issue(case: _Case) -> int:
        issue_id = case.data.get("issue")
        if not isinstance(issue_id, int):
            raise ActionError("invalid", f"intervention {case.id} names no report")
        return issue_id

    async def _test_indexer(self, case: _Case, choice: Choice, actor: str, who: str) -> _Done:
        indexer_id = case.data.get("indexer_id")
        if not isinstance(indexer_id, int):
            raise ActionError("invalid", f"intervention {case.id} names no indexer")
        await self._need(ServiceKind.PROWLARR)
        async with _asking("prowlarr"), self._services.prowlarr() as prowlarr:
            result = await prowlarr.test_indexer(indexer_id)
        if result is None:
            raise ActionError("gone", f"Prowlarr has no indexer {indexer_id} any more")
        name = case.data.get("indexer") or f"#{indexer_id}"
        outcome = "bestanden" if result.ok else "nicht bestanden"
        return _Done(
            "the indexer passed the test" if result.ok else "the indexer failed the test",
            INDEXER_TESTED,
            f"{who} hat den Indexer „{name}“ in Prowlarr testen lassen: {outcome}",
            {"indexer": name, "ok": result.ok, "messages": list(result.messages[:3])},
            ok=result.ok,
            ask_services=True,
        )


_DECISION_CODES = {"unknown_request": "gone", "no_seerr": "no_connection"}


def _removed_text(removed: Sequence[str]) -> str:
    if len(removed) == 1:
        return f"den Download „{removed[0]}“"
    return f"{len(removed)} Downloads"


def _scope(case: _Case) -> str:
    """Where the hits of the subtitle providers were offered: this intervention."""
    return f"problem:{case.id}"


@asynccontextmanager
async def _subtitle_errors() -> AsyncIterator[None]:
    """``SubtitleError`` s as ``ActionError`` s: the codes are the same."""
    try:
        yield
    except SubtitleError as exc:
        raise ActionError(exc.code, str(exc)) from exc


def _release_choice(key: str, release: Release) -> ReleaseChoice:
    return ReleaseChoice(
        id=key,
        title=release.title,
        indexer=release.indexer,
        protocol=release.protocol.value,
        size_bytes=release.size_bytes,
        age=release.age,
        seeders=release.seeders,
        leechers=release.leechers,
        quality=_quality(release.quality),
        languages=tuple(language.name for language in release.languages),
        custom_formats=release.custom_formats,
        custom_format_score=release.custom_format_score,
        approved=release.approved,
        rejections=release.rejections,
        download_allowed=release.download_allowed,
        season_number=release.season_number,
        episode_numbers=release.episode_numbers,
        full_season=release.full_season,
    )


def _choose(
    case: _Case, candidates: Sequence[ImportCandidate], entries: Sequence[QueueItem]
) -> list[tuple[ImportCandidate, ImportChoice]]:
    """The files "import" takes, with what they are imported as: the largest file of the film,
    or the largest file per set of episodes (so no sample goes in). Files the service cannot
    tell the episodes of, or the quality, stay out."""
    fallback = next((entry.quality for entry in entries if entry.quality is not None), None)
    if case.service == "radarr":
        movie_id = case.item_id
        usable = [
            c
            for c in candidates
            if (movie_id is not None or (c.movie is not None and c.movie.id is not None))
            and (c.quality or fallback) is not None
        ]
        if not usable:
            return []
        best = max(usable, key=lambda c: c.size_bytes)
        if movie_id is None and best.movie is not None:
            movie_id = best.movie.id
        return [(best, best.choose(movie_id=movie_id, quality=best.quality or fallback))]
    largest: dict[tuple[int, ...], ImportCandidate] = {}
    for candidate in candidates:
        episodes = tuple(sorted(episode.id for episode in candidate.episodes))
        if not episodes or (candidate.quality or fallback) is None:
            continue
        known = largest.get(episodes)
        if known is None or candidate.size_bytes > known.size_bytes:
            largest[episodes] = candidate
    chosen: list[tuple[ImportCandidate, ImportChoice]] = []
    for candidate in largest.values():
        series_id = (
            candidate.series.id
            if candidate.series is not None and candidate.series.id is not None
            else case.item_id
        )
        if series_id is None:
            continue
        chosen.append(
            (
                candidate,
                candidate.choose(series_id=series_id, quality=candidate.quality or fallback),
            )
        )
    return chosen
