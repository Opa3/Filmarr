"""The tools a chat agent calls: search, request, cancel, how the services are, and (in
``status.py``) where requests and titles stand.

Plain functions over Seerr and the stored connections. They return JSON-ready dictionaries
with English keys and a finished sentence (``text``) in the language of the settings
(``hermes.language``); ``api/mcp.py`` serves them over the Model Context Protocol.

Requests of the agent go to Seerr for the one account chosen in the settings
(``hermes.seerr_user_id``) and need no approval: Filmarr asks as the owner
of the API key for that account, which Seerr approves at once, and approves itself if Seerr
lets a request wait anyway. Every change in a service is written to the history as
``action.*`` with the actor ``hermes``.

The tools that say where things stand (list requests, one title, queue, what is new, what
comes) are in ``status.py``, the one that has Bazarr search subtitles in ``subtitles.py``. A
tool is a ``ToolSpec`` in ``TOOLS`` and a handler in ``HermesTools._handlers``.

The tools that answer interventions and the one that deletes (``decisions.py``) come on top,
each group only while its switch is on (``ToolSpec.switch``: ``hermes.decisions``,
``hermes.deletions``). Switched off, ``available`` leaves them out and ``call`` refuses them.

With ``hermes.people`` on, every tool takes ``person`` (who wrote) and runs for that person
(``caller.py``): ``call`` finds them before anything happens and refuses anyone Filmarr does not
know or who may not; the tools ask ``current_caller()`` for whom they act.
"""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.kinds import KINDS
from filmarr.core.connections.store import UnreadableCredentialsError, list_connections
from filmarr.core.events import HERMES, record
from filmarr.core.hermes.base import Args, Services, ToolError, ToolSpec, compact, optional
from filmarr.core.hermes.caller import (
    OPERATOR,
    PERSON_ARG,
    Caller,
    acting_as,
    current_caller,
    find_caller,
    person_schema,
)
from filmarr.core.hermes.decisions import DECISION_TOOLS, DELETE_TOOLS, DecisionTools
from filmarr.core.hermes.follow import follow
from filmarr.core.hermes.limits import Hourly
from filmarr.core.hermes.status import STATUS_TOOLS, StatusTools
from filmarr.core.hermes.subtitles import SUBTITLE_TOOLS, SubtitleTools
from filmarr.core.hermes.texts import label, listing, say
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.hermes import (
    HermesLanguage,
    HermesReportSettings,
    HermesSettings,
)
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.people import HermesAccess
from filmarr.db.models.titles import TitleKind as LocalKind
from filmarr.integrations.base import IntegrationError
from filmarr.integrations.managers.base import MovieManager, SeriesManager
from filmarr.integrations.portal.base import (
    MediaRequest,
    MediaStatus,
    MovieDetails,
    NewRequest,
    PortalNotFoundError,
    PortalRefusedError,
    RefusalReason,
    RequestPortal,
    RequestStatus,
    SearchResult,
    SeriesDetails,
    TitleKind,
)

logger = logging.getLogger(__name__)

MANAGER_NAMES = {TitleKind.MOVIE: "Radarr", TitleKind.SERIES: "Sonarr"}
OVERVIEW_LENGTH = 300
CANCELLATIONS_PER_HOUR = 20
"""For each person, or for the agent itself when it does not tell people apart."""
"""Seerr's overview is a paragraph; the agent needs enough to tell two hits apart."""
_OPEN_REQUEST = frozenset({RequestStatus.PENDING, RequestStatus.APPROVED, RequestStatus.FAILED})
_FOLLOWED_RESULTS = frozenset({"requested", "already_requested", "nothing_to_request"})


# ---------------------------------------------------------------------------- arguments


class SearchArgs(Args):
    query: str = Field(min_length=2, max_length=200, description="Title of the film or series.")
    kind: Literal["movie", "series"] | None = Field(
        default=None, description="Only films or only series. Leave out to search both."
    )
    limit: int = Field(default=8, ge=1, le=20, description="How many hits at most.")


class RequestArgs(Args):
    kind: Literal["movie", "series"] = Field(description="kind of the hit from search_media.")
    tmdb_id: int = Field(ge=1, description="tmdb_id of the hit from search_media.")
    seasons: list[int] | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description=(
            "Series only: the numbers of the seasons to request. Leave out for every season "
            "that is missing. Use it only when the person names seasons."
        ),
    )

    @model_validator(mode="after")
    def _seasons_belong_to_series(self) -> "RequestArgs":
        if self.seasons is not None:
            if self.kind == "movie":
                raise ValueError("a film has no seasons")
            if any(number < 0 for number in self.seasons):
                raise ValueError("season numbers start at 0 (specials)")
        return self


class CancelArgs(Args):
    request_id: int = Field(ge=1, description="request_id from request_media.")


class NoArgs(Args):
    pass


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="search_media",
        title="Search films and series",
        description=(
            "Search films and series in Seerr. Each hit tells whether it is in Jellyfin "
            "already (state available, or partially_available for a series with seasons "
            "missing), requested already (requested), can be requested (not_requested) or is "
            "blocked (blocklisted). Call this first when someone asks for a film or a series, "
            "then show the fitting hit and request it by kind and tmdb_id once the person "
            "says yes."
        ),
        arguments=SearchArgs,
        read_only=True,
    ),
    ToolSpec(
        name="request_media",
        title="Request a film or series",
        description=(
            "Request a film, a whole series or some seasons of it in Seerr. An admin's request "
            "is approved at once; one of a person who may only request can wait for approval "
            "(request.status pending). Once approved Radarr or Sonarr looks for it, which can "
            "take minutes or days. If the title is in Jellyfin or requested already, nothing "
            "new is made and the answer says so. Only call it after the person said yes to the "
            "hit."
        ),
        arguments=RequestArgs,
        read_only=False,
    ),
    ToolSpec(
        name="cancel_request",
        title="Cancel a request",
        description=(
            "Cancel a request that has not arrived yet: one of this agent's Seerr account (also "
            "made directly in Seerr with it), with `person` also the sender's own. It is "
            "removed from Seerr, and Radarr or Sonarr stops looking for the title (a download "
            "that is running already finishes). Requests of other people are not touched, "
            "unless interventions through the agent are allowed: then an admin can cancel any "
            "open request. Titles that are there already are not touched. Only call it when "
            "the person asks for it."
        ),
        arguments=CancelArgs,
        read_only=False,
    ),
    ToolSpec(
        name="service_status",
        title="State of the services",
        description=(
            "Whether Seerr, Radarr, Sonarr, Jellyfin, the download clients, Prowlarr and Bazarr "
            "are reachable, as Filmarr checked them in the last minutes. Use it when something "
            "does not seem to work or the person asks."
        ),
        arguments=NoArgs,
        read_only=True,
    ),
    *STATUS_TOOLS,
    *SUBTITLE_TOOLS,
)
"""The tools that are always there while the agent is switched on."""
ALL_TOOLS: tuple[ToolSpec, ...] = (*TOOLS, *DECISION_TOOLS, *DELETE_TOOLS)
"""With those that need a switch of their own."""
_SPECS = {spec.name: spec for spec in ALL_TOOLS}


def spec_args(name: str) -> type[BaseModel]:
    return _SPECS[name].arguments


type _Details = MovieDetails | SeriesDetails


class HermesTools:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        settings_store: SettingsStore,
        services: Callable[[], Services],
        decisions: DecisionTools | None = None,
        subtitles: SubtitleTools | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        """``services`` is read at each call, so tests can put fakes in. Without
        ``decisions`` the tools that need a switch are never served, without ``subtitles``
        not ``search_subtitles``."""
        self._sessions = session_factory
        self._store = settings_store
        self._services = services
        self._cancellations = Hourly(CANCELLATIONS_PER_HOUR, clock)
        status = StatusTools(
            session_factory=session_factory,
            settings_store=settings_store,
            services=services,
            clock=clock,
        )
        self._handlers: dict[
            str, tuple[type[BaseModel], Callable[[Any], Awaitable[dict[str, Any]]]]
        ] = {
            "search_media": (SearchArgs, self.search),
            "request_media": (RequestArgs, self.request),
            "cancel_request": (CancelArgs, self.cancel),
            "service_status": (NoArgs, self.service_status),
            "list_requests": (spec_args("list_requests"), status.list_requests),
            "get_status": (spec_args("get_status"), status.get_status),
            "queue": (spec_args("queue"), status.queue),
            "whats_new": (spec_args("whats_new"), status.whats_new),
            "whats_coming": (spec_args("whats_coming"), status.whats_coming),
        }
        if decisions is not None:
            self._handlers.update(decisions.handlers())
        if subtitles is not None:
            self._handlers.update(subtitles.handlers())

    def _switched_on(self, spec: ToolSpec) -> bool:
        if spec.name not in self._handlers:
            return False
        if spec.switch is None:
            return True
        hermes = self._hermes
        return hermes.decisions if spec.switch == "decisions" else hermes.deletions

    def available(self) -> list[ToolSpec]:
        """The tools the agent gets now: without those whose switch is off."""
        return [spec for spec in ALL_TOOLS if self._switched_on(spec)]

    def input_schema(self, spec: ToolSpec) -> dict[str, Any]:
        """The arguments of ``spec`` as the agent sees them now: with ``person`` while the
        agent tells people apart."""
        schema = spec.input_schema
        if not self._hermes.people:
            return schema
        return {
            **schema,
            "properties": {PERSON_ARG: person_schema(), **schema.get("properties", {})},
            "required": [PERSON_ARG, *schema.get("required", [])],
        }

    async def call(self, name: str, arguments: Mapping[str, Any] | None) -> dict[str, Any]:
        """Run the tool ``name``. Raises ``ToolError`` with a sentence for the agent."""
        entry = self._handlers.get(name)
        spec = _SPECS.get(name)
        if spec is None or (entry is None and spec.switch is None):
            raise ToolError(f"Unknown tool: {name}")
        if entry is None or not self._switched_on(spec):
            raise ToolError(self._say(f"error.{spec.switch}_off"))
        model, handler = entry
        values = dict(arguments or {})
        # Taken out always: an agent that names the sender while Filmarr does not tell people
        # apart is not refused for it.
        person = values.pop(PERSON_ARG, None)
        caller = await self._caller(spec, person)
        try:
            args = model.model_validate(values)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(part) for part in error['loc']) or 'arguments'}: {error['msg']}"
                for error in exc.errors()
            )
            raise ToolError(f"Invalid arguments: {problems}") from None
        try:
            with acting_as(caller):
                return await handler(args)
        except IntegrationError as exc:
            raise ToolError(say(self._language, "error.seerr", error=str(exc))) from None

    async def _caller(self, spec: ToolSpec, person: object) -> Caller:
        """For whom the tool runs. Refuses, before anything happens, anyone who may not."""
        if not self._hermes.people:
            return OPERATOR
        if not isinstance(person, str) or not person.strip():
            raise ToolError(self._say("error.who"))
        async with self._sessions() as session:
            caller = await find_caller(session, person)
        if caller is None:
            logger.info("Chat agent: %s is no person in Filmarr, refused %s", person, spec.name)
            raise ToolError(self._say("error.unknown_person", person=person.strip()))
        if caller.access is HermesAccess.NONE:
            raise ToolError(self._say("error.not_allowed", name=caller.name))
        if spec.switch is not None and not caller.admin:
            raise ToolError(self._say("error.admins_only"))
        return caller

    @property
    def _hermes(self) -> HermesSettings:
        return self._store.get(HermesSettings)

    @property
    def _language(self) -> HermesLanguage:
        return self._hermes.language

    def _reports(self) -> bool:
        return self._store.get(HermesReportSettings).enabled

    def _say(self, key: str, **params: Any) -> str:
        return say(self._language, key, **params)

    def _label(self, title: str, kind: TitleKind, year: int | None) -> str:
        return label(self._language, title, kind.value, year)

    @asynccontextmanager
    async def _seerr(self) -> AsyncIterator[RequestPortal]:
        async with AsyncExitStack() as stack:
            try:
                portal = await stack.enter_async_context(self._services().seerr())
            except LookupError:
                raise ToolError(self._say("error.no_seerr")) from None
            except UnreadableCredentialsError as exc:
                raise ToolError(self._say("error.seerr", error=str(exc))) from None
            yield portal

    async def _record(self, event_type: str, message: str, data: dict[str, Any]) -> None:
        async with self._sessions() as session:
            record(session, event_type, message, actor=HERMES, data=compact(data))
            await session.commit()

    # --- search ----------------------------------------------------------------------------

    async def search(self, args: SearchArgs) -> dict[str, Any]:
        async with self._seerr() as seerr:
            page = await seerr.search(args.query, language=self._language.value)
        hits = [hit for hit in page.items if args.kind is None or hit.kind.value == args.kind]
        hits = hits[: args.limit]
        links = await self._jellyfin_links(
            [hit.media.standard.jellyfin_media_id for hit in hits if hit.media is not None]
        )
        results = [self._hit(hit, links) for hit in hits]
        key = "search.found" if results else "search.none"
        return {"text": self._say(key, count=len(results), query=args.query), "results": results}

    def _hit(self, hit: SearchResult, links: Mapping[str, str]) -> dict[str, Any]:
        state = _state(hit.status())
        label = self._label(hit.title, hit.kind, hit.year)
        overview = hit.overview.strip()
        if len(overview) > OVERVIEW_LENGTH:
            overview = overview[: OVERVIEW_LENGTH - 1].rstrip() + "…"
        media_id = hit.media.standard.jellyfin_media_id if hit.media else None
        return compact(
            {
                "kind": hit.kind.value,
                "tmdb_id": hit.tmdb_id,
                "title": hit.title,
                "original_title": hit.original_title
                if hit.original_title and hit.original_title != hit.title
                else None,
                "year": hit.year,
                "overview": overview or None,
                "state": state,
                "text": self._say(f"hit.{state}", title=label),
                "jellyfin_url": links.get(media_id) if media_id else None,
            }
        )

    async def _jellyfin_links(self, media_ids: Sequence[str | None]) -> dict[str, str]:
        """Links into Jellyfin for titles Seerr found there. Without Jellyfin: none."""
        wanted = [media_id for media_id in media_ids if media_id]
        if not wanted:
            return {}
        async with optional(self._services().jellyfin()) as jellyfin:
            if jellyfin is None:
                return {}
            return {media_id: jellyfin.item_url(media_id) for media_id in wanted}

    # --- request ---------------------------------------------------------------------------

    async def request(self, args: RequestArgs) -> dict[str, Any]:
        answer = await self._request(args)
        if answer.get("result") in _FOLLOWED_RESULTS and current_caller().admin:
            # The agent hears what becomes of it (follow.py), also of a request made before.
            # Not for a person who only requests: the reports go to the one room of the
            # agent's webhook, which is not theirs.
            name = answer.get("title", {}).get("title") or str(args.tmdb_id)
            async with self._sessions() as session:
                await follow(
                    session,
                    kind=LocalKind(args.kind),
                    tmdb_id=args.tmdb_id,
                    name=name,
                    reason="requested",
                )
                await session.commit()
            answer["followed"] = True
            # A report comes only with reports switched on: the answer says so, or nothing.
            if answer["result"] != "nothing_to_request" and self._reports():
                answer["text"] = f"{answer['text']} {self._say('title.follow')}"
        return answer

    async def _request(self, args: RequestArgs) -> dict[str, Any]:
        caller = current_caller()
        account = caller.request_account(self._hermes.seerr_user_id)
        if account is None:
            if caller.is_person:
                raise ToolError(self._say("error.no_person_account", name=caller.name))
            raise ToolError(self._say("error.no_account"))
        # An admin's request is approved at once, as the agent's always were. A person who
        # only requests asks as themselves: their rights in Seerr decide whether it waits.
        approve = caller.admin
        kind = TitleKind(args.kind)
        async with self._seerr() as seerr:
            details = await _details(seerr, kind, args.tmdb_id, self._language)
            label = self._label(details.title, kind, details.year)
            title = _title_view(details, kind)
            status = details.status()
            if status is MediaStatus.AVAILABLE or (kind is TitleKind.MOVIE and status.in_library):
                media_id = _jellyfin_id(details)
                links = await self._jellyfin_links([media_id])
                return {
                    "result": "available",
                    "text": self._say("request.available", title=label),
                    "title": compact(
                        {**title, "jellyfin_url": links.get(media_id) if media_id else None}
                    ),
                }
            if status is MediaStatus.BLOCKLISTED:
                raise ToolError(self._say("error.blocklisted", title=label))
            if kind is TitleKind.MOVIE and status.requested:
                return self._already(details, title, label, "already_requested")
            seasons = tuple(sorted(set(args.seasons))) if args.seasons else None
            try:
                created = await seerr.create_request(
                    NewRequest(
                        kind=kind,
                        tmdb_id=args.tmdb_id,
                        seasons=seasons,
                        user_id=account,
                        approve=approve,
                    )
                )
            except PortalRefusedError as exc:
                if exc.reason is RefusalReason.ALREADY_REQUESTED:
                    return self._already(details, title, label, "already_requested")
                if exc.reason is RefusalReason.NOTHING_TO_REQUEST:
                    return self._already(details, title, label, "nothing_to_request")
                raise ToolError(self._refusal(exc, label, caller)) from None
            data = {
                "request_id": created.id,
                "kind": kind.value,
                "tmdb_id": args.tmdb_id,
                "title": details.title,
                "seasons": [season.season_number for season in created.seasons],
                "seerr_user_id": account,
                "person": caller.name,
                "person_id": caller.person_id,
            }
            for_whom = f" für {caller.name}" if caller.is_person else ""
            await self._record(
                "action.request_created",
                f"Hermes hat{for_whom} {_german_label(details, kind)} in Seerr angefragt",
                data,
            )
            waiting: str | None = None
            if created.status is RequestStatus.PENDING and approve:
                # Requests of the agent need no approval. Seerr may still let one wait
                # (the owner of the API key may not approve), then Filmarr approves it.
                try:
                    created = await seerr.approve_request(created.id)
                except IntegrationError as exc:
                    waiting = str(exc)
                else:
                    await self._record(
                        "action.request_approved",
                        f"Hermes hat die Anfrage für {_german_label(details, kind)} freigegeben",
                        data,
                    )
        manager = MANAGER_NAMES[kind]
        requested = [season.season_number for season in created.seasons]
        if waiting is not None:
            text = self._say("request.pending", title=label, error=waiting)
        elif created.status is RequestStatus.PENDING:
            # A person's own request that waits for someone in Seerr to approve it.
            text = self._say("request.waiting", title=label, manager=manager)
        elif kind is TitleKind.SERIES and seasons is not None:
            numbers = listing(self._language, [str(number) for number in requested or seasons])
            text = self._say(
                "request.created_seasons", title=label, seasons=numbers, manager=manager
            )
        else:
            text = self._say("request.created", title=label, manager=manager)
        return {
            "result": "requested",
            "text": text,
            "title": title,
            "request": _request_view(created),
        }

    def _already(
        self, details: _Details, title: dict[str, Any], label: str, result: str
    ) -> dict[str, Any]:
        existing = next(
            (
                request
                for request in details.requests
                if not request.is_4k and request.status in _OPEN_REQUEST
            ),
            None,
        )
        return compact(
            {
                "result": result,
                "text": self._say(f"request.{result}", title=label),
                "title": title,
                "request": _request_view(existing) if existing else None,
            }
        )

    def _refusal(self, exc: PortalRefusedError, label: str, caller: Caller) -> str:
        whose = ".person" if caller.is_person else ""
        if exc.reason is RefusalReason.NO_PERMISSION:
            return self._say(f"error.no_permission{whose}", title=label, name=caller.name)
        if exc.reason is RefusalReason.QUOTA_EXCEEDED:
            return self._say(f"error.quota_exceeded{whose}", name=caller.name)
        if exc.reason is RefusalReason.BLOCKLISTED:
            return self._say("error.blocklisted", title=label)
        return self._say("error.refused", error=exc.detail or str(exc))

    # --- cancel ----------------------------------------------------------------------------

    async def cancel(self, args: CancelArgs) -> dict[str, Any]:
        caller = current_caller()
        account = self._hermes.seerr_user_id
        # Whoever may decide interventions may take back any request, as in Seerr itself.
        any_request = self._hermes.decisions and caller.admin
        if account is None and not caller.is_person and not any_request:
            raise ToolError(self._say("error.no_account"))
        async with self._seerr() as seerr:
            request = await seerr.get_request(args.request_id)
            if request is None:
                raise ToolError(self._say("error.no_request", request_id=args.request_id))
            owner = request.requested_by.id if request.requested_by else None
            if not any_request and not caller.owns(owner, account):
                key = "error.not_yours" if caller.is_person else "error.not_agents"
                raise ToolError(self._say(key, request_id=args.request_id))
            details = await _details(seerr, request.kind, request.tmdb_id, self._language)
            label = self._label(details.title, request.kind, details.year)
            if request.status is RequestStatus.DECLINED:
                raise ToolError(self._say("error.declined", request_id=request.id))
            if _arrived(request):
                raise ToolError(self._say("error.arrived", title=label))
            if not self._cancellations.take(str(caller.person_id)):
                raise ToolError(self._say("error.cancel_limit", limit=CANCELLATIONS_PER_HOUR))
            try:
                await seerr.delete_request(request.id)
            except PortalNotFoundError:
                raise ToolError(self._say("error.no_request", request_id=request.id)) from None
            by_whom = f" von {caller.name}" if caller.is_person else ""
            await self._record(
                "action.request_cancelled",
                f"Hermes hat die Anfrage{by_whom} für {_german_label(details, request.kind)} "
                "abgebrochen",
                {
                    "request_id": request.id,
                    "kind": request.kind.value,
                    "tmdb_id": request.tmdb_id,
                    "title": details.title,
                    "seasons": [season.season_number for season in request.seasons],
                    "person": caller.name,
                    "person_id": caller.person_id,
                },
            )
        sentences = [self._say("cancel.done", title=label)]
        sentences += await self._stop_looking(request, details)
        return {
            "result": "cancelled",
            "text": " ".join(sentences),
            "title": _title_view(details, request.kind),
            "request_id": request.id,
        }

    async def _stop_looking(self, request: MediaRequest, details: _Details) -> list[str]:
        """Radarr or Sonarr stops looking for what the request asked for: the film, or the
        seasons of the request that have not arrived. Nothing is deleted, monitoring is
        switched off, so a later request switches it on again."""
        manager = MANAGER_NAMES[request.kind]
        services = self._services()
        try:
            if request.kind is TitleKind.MOVIE:
                async with optional(services.radarr()) as radarr:
                    if radarr is not None:
                        return await self._stop_movie(radarr, request, details)
            else:
                async with optional(services.sonarr()) as sonarr:
                    if sonarr is not None:
                        return await self._stop_seasons(sonarr, request, details)
        except IntegrationError as exc:
            logger.warning("Chat agent: %s did not stop looking: %s", manager, exc)
            return [self._say("cancel.manager_failed", manager=manager, error=str(exc))]
        return [self._say("cancel.no_manager", manager=manager)]

    async def _stop_movie(
        self, radarr: MovieManager, request: MediaRequest, details: _Details
    ) -> list[str]:
        movie = await radarr.movie_by_tmdb(request.tmdb_id)
        if movie is None or movie.id is None:
            return [self._say("cancel.not_there", manager="Radarr")]
        if movie.has_file:
            return []
        if movie.monitored:
            await radarr.set_monitored([movie.id], monitored=False)
            await self._record(
                "action.monitoring_stopped",
                f"Hermes hat {_german_label(details, TitleKind.MOVIE)} in Radarr nicht mehr "
                "überwachen lassen",
                {"request_id": request.id, "tmdb_id": request.tmdb_id, "movie_id": movie.id},
            )
        return [self._say("cancel.stopped", manager="Radarr"), self._say("cancel.running")]

    async def _stop_seasons(
        self, sonarr: SeriesManager, request: MediaRequest, details: _Details
    ) -> list[str]:
        series = await sonarr.series_by_tvdb(request.tvdb_id) if request.tvdb_id else None
        if series is None or series.id is None:
            return [self._say("cancel.not_there", manager="Sonarr")]
        arrived = {
            season.season_number
            for season in request.media.seasons
            if season.status is MediaStatus.AVAILABLE
        }
        monitored = {season.season_number for season in series.seasons if season.monitored}
        asked = [season.season_number for season in request.seasons]
        to_stop = [number for number in asked if number not in arrived and number in monitored]
        for number in to_stop:
            await sonarr.set_season_monitored(series.id, number, monitored=False)
        if to_stop:
            await self._record(
                "action.monitoring_stopped",
                f"Hermes hat {_german_label(details, TitleKind.SERIES)} in Sonarr für Staffel "
                f"{', '.join(str(number) for number in to_stop)} nicht mehr überwachen lassen",
                {
                    "request_id": request.id,
                    "tmdb_id": request.tmdb_id,
                    "series_id": series.id,
                    "seasons": to_stop,
                },
            )
        stopped = [number for number in asked if number not in arrived]
        if not stopped:
            return []
        numbers = listing(self._language, [str(number) for number in stopped])
        return [
            self._say("cancel.stopped_seasons", manager="Sonarr", seasons=numbers),
            self._say("cancel.running"),
        ]

    # --- service status --------------------------------------------------------------------

    async def service_status(self, _args: NoArgs) -> dict[str, Any]:
        async with self._sessions() as session:
            rows = await list_connections(session)
        services = [_service_view(row) for row in rows]
        problems = [
            self._say(f"state.{service['state']}", name=row.name)
            for row, service in zip(rows, services, strict=True)
            if service["state"] != ConnectionState.OK.value
        ]
        present = {row.kind for row in rows}
        missing = [info.label for info in KINDS if info.kind not in present and not info.add_on]
        if not rows:
            sentences = [self._say("status.nothing")]
        elif not problems:
            sentences = [self._say("status.ok")]
        else:
            ok = len(rows) - len(problems)
            sentences = [
                self._say("status.some", ok=ok, count=len(rows)),
                _sentence(listing(self._language, problems)),
            ]
        if rows and missing:
            sentences.append(self._say("status.not_set_up", kinds=", ".join(missing)))
        return compact({"text": " ".join(sentences), "services": services, "not_set_up": missing})


# ------------------------------------------------------------------------------ helpers


async def _details(
    seerr: RequestPortal, kind: TitleKind, tmdb_id: int, language: HermesLanguage
) -> _Details:
    if kind is TitleKind.MOVIE:
        return await seerr.get_movie(tmdb_id, language=language.value)
    return await seerr.get_series(tmdb_id, language=language.value)


def _state(status: MediaStatus) -> str:
    if status is MediaStatus.AVAILABLE:
        return "available"
    if status is MediaStatus.PARTIALLY_AVAILABLE:
        return "partially_available"
    if status.requested:
        return "requested"
    if status is MediaStatus.BLOCKLISTED:
        return "blocklisted"
    return "not_requested"


def _jellyfin_id(details: _Details) -> str | None:
    return details.media.standard.jellyfin_media_id if details.media else None


def _title_view(details: _Details, kind: TitleKind) -> dict[str, Any]:
    return compact(
        {
            "kind": kind.value,
            "tmdb_id": details.tmdb_id,
            "title": details.title,
            "year": details.year,
            "state": _state(details.status()),
        }
    )


def _request_view(request: MediaRequest) -> dict[str, Any]:
    return compact(
        {
            "request_id": request.id,
            "status": request.status.value,
            "seasons": [season.season_number for season in request.seasons],
            "created_at": request.created_at.isoformat(),
        }
    )


def _arrived(request: MediaRequest) -> bool:
    """Whether what the request asked for is there: nothing left to cancel."""
    if request.status is RequestStatus.COMPLETED:
        return True
    status = request.state.status
    if request.kind is TitleKind.MOVIE:
        return status.in_library
    if status is MediaStatus.AVAILABLE:
        return True
    arrived = {
        season.season_number
        for season in request.media.seasons
        if season.status is MediaStatus.AVAILABLE
    }
    asked = {season.season_number for season in request.seasons}
    return bool(asked) and asked <= arrived


def _german_label(details: _Details, kind: TitleKind) -> str:
    """For the history, which is German like the rest of the web UI."""
    word = "Film" if kind is TitleKind.MOVIE else "Serie"
    return f"„{details.title}“ ({word})"


def _service_view(row: Connection) -> dict[str, Any]:
    state = row.state.value if row.enabled else "disabled"
    failing = row.enabled and row.state in (ConnectionState.DOWN, ConnectionState.AUTH_FAILED)
    return compact(
        {
            "kind": row.kind.value,
            "name": row.name,
            "state": state,
            "version": row.version,
            "checked_at": row.checked_at.isoformat() if row.checked_at else None,
            "last_ok_at": row.last_ok_at.isoformat() if failing and row.last_ok_at else None,
            "problem": row.last_error if failing else None,
        }
    )


def _sentence(text: str) -> str:
    return f"{text[:1].upper()}{text[1:]}."
