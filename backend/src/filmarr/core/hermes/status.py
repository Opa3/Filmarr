"""The tools that tell the agent where things stand: requests, one title, the downloads, what
is new in Jellyfin and what comes out soon.

They read Filmarr's own copy of the services through the queries of FP-11
(``core/titles/queries.py``), never the tables of the sync themselves and never a service for
what the sync mirrors. Only ``whats_coming`` asks Radarr and Sonarr, for their calendars, which
Filmarr does not keep.

``get_status`` lets the agent follow the title it asked about (``follow.py``): from then on
it hears what becomes of it (``reports/``).

For a person who may only request (``caller.py``), the requests are only their own and the
agent follows nothing for them: the reports go to the agent's one room, not to theirs.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import list_connections
from filmarr.core.hermes.base import Args, Services, ToolError, ToolSpec, compact, optional
from filmarr.core.hermes.caller import Caller, current_caller
from filmarr.core.hermes.follow import follow_title
from filmarr.core.hermes.texts import (
    TEXTS,
    day,
    duration,
    label,
    listing,
    numbers,
    percent,
    say,
)
from filmarr.core.people.names import PeopleNames, people_names
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.hermes import (
    HermesLanguage,
    HermesReportSettings,
    HermesSettings,
)
from filmarr.core.titles.events import TITLE_AVAILABLE, display_name
from filmarr.core.titles.queries import (
    EpisodeCount,
    QueueGroup,
    RequestFilter,
    TitleQuery,
    episode_counts,
    find_requests,
    find_titles,
    group_queue,
    jellyfin_links,
    queue_groups,
    title_events,
    title_view,
    titles_by_id,
    unmatched,
)
from filmarr.core.titles.track import SeasonTrack, Track
from filmarr.db.models.titles import DownloadItem, Title, TitleKind, TitleRequest, TitleStatus
from filmarr.integrations.base import IntegrationError, ServiceKind
from filmarr.integrations.managers.base import Episode, Movie

MAX_DETAIL = 200
"""The words of a service about a problem are cut there."""
_IN_JELLYFIN = (TitleStatus.AVAILABLE, TitleStatus.COMPLETE)
_SETTLED = (*_IN_JELLYFIN, TitleStatus.REMOVED, TitleStatus.DECLINED)
"""Nothing more to report about such a title."""
_ACTIVE_DOWNLOADS = ("queued", "downloading", "stalled", "paused", "processing")
_QUEUE_ORDER = (
    "downloading",
    "stalled",
    "importing",
    "import_blocked",
    "queued",
    "paused",
    "delayed",
    "failed",
)

type Kind = Literal["movie", "series"]


# ---------------------------------------------------------------------------- arguments


class ListRequestsArgs(Args):
    only: Literal["open", "problem", "all"] = Field(
        default="open",
        description=(
            "open: waiting for approval or not in Jellyfin yet; problem: failed or stuck; "
            "all: also those that arrived or were declined."
        ),
    )
    query: str | None = Field(
        default=None, max_length=200, description="Only requests for a title with this name."
    )
    kind: Kind | None = Field(default=None, description="Only films or only series.")
    limit: int = Field(default=10, ge=1, le=50, description="How many, newest first.")


class StatusArgs(Args):
    query: str | None = Field(
        default=None,
        min_length=2,
        max_length=200,
        description="Name of the film or series as the person said it.",
    )
    kind: Kind | None = Field(default=None, description="Film or series, if known.")
    tmdb_id: int | None = Field(
        default=None, ge=1, description="tmdb_id from search_media or list_requests."
    )
    title_id: int | None = Field(
        default=None, ge=1, description="title_id from an earlier answer of Filmarr."
    )

    @model_validator(mode="after")
    def _something_to_look_for(self) -> "StatusArgs":
        if self.query is None and self.tmdb_id is None and self.title_id is None:
            raise ValueError("name the title: query, tmdb_id or title_id")
        return self


class QueueArgs(Args):
    limit: int = Field(default=20, ge=1, le=50, description="How many downloads at most.")


class NewArgs(Args):
    days: int = Field(default=7, ge=1, le=60, description="How many days back.")
    kind: Kind | None = Field(default=None, description="Only films or only series.")
    limit: int = Field(default=15, ge=1, le=50, description="How many titles at most.")


class ComingArgs(Args):
    days: int = Field(default=14, ge=1, le=60, description="How many days ahead.")
    kind: Kind | None = Field(default=None, description="Only films or only series.")
    limit: int = Field(default=20, ge=1, le=50, description="How many entries at most.")


STATUS_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="list_requests",
        title="List requests",
        description=(
            "The requests in Seerr with where each title stands in one word (status), the "
            "download progress and a problem if it is stuck. Newest first. Use it for 'what "
            "did I request?' or 'what is still missing?', with query for the requests of one "
            "title (their request_id is what cancel_request takes)."
        ),
        arguments=ListRequestsArgs,
        read_only=True,
    ),
    ToolSpec(
        name="get_status",
        title="Where a title stands",
        description=(
            "Where one film or series stands: status in one word, the steps from request to "
            "Jellyfin, download progress, a problem, the link in Jellyfin, for a series each "
            "season. Name it by query (its name), tmdb_id or title_id. If several titles fit, "
            "the answer lists them: ask which one is meant. Only when the text of an answer "
            "says that Filmarr will report does it tell the agent on its own what becomes of a "
            "title; without that, look again when the person asks. Do not poll."
        ),
        arguments=StatusArgs,
        read_only=True,
    ),
    ToolSpec(
        name="queue",
        title="What is downloading",
        description=(
            "What Radarr and Sonarr are downloading right now, across SABnzbd and qBittorrent: "
            "progress, time left, and what is stuck."
        ),
        arguments=QueueArgs,
        read_only=True,
    ),
    ToolSpec(
        name="whats_new",
        title="New in Jellyfin",
        description=(
            "Films and series that arrived in Jellyfin in the last days (default 7), newest "
            "first, with the number of new episodes for series."
        ),
        arguments=NewArgs,
        read_only=True,
    ),
    ToolSpec(
        name="whats_coming",
        title="Coming soon",
        description=(
            "What comes out in the next days (default 14) of what Radarr and Sonarr monitor: "
            "episodes as they air, films in cinemas, digital or on disc."
        ),
        arguments=ComingArgs,
        read_only=True,
    ),
)


@dataclass(frozen=True, slots=True)
class _Coming:
    when: date
    kind: Kind
    title: str
    year: int | None
    facts: dict[str, Any]
    text: str


class StatusTools:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        settings_store: SettingsStore,
        services: Callable[[], Services],
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = session_factory
        self._store = settings_store
        self._services = services
        self._clock = clock

    @property
    def _language(self) -> HermesLanguage:
        return self._store.get(HermesSettings).language

    def _say(self, key: str, **params: Any) -> str:
        return say(self._language, key, **params)

    def _label(self, title: Title) -> str:
        return label(self._language, display_name(title), title.kind.value, title.year)

    def _state(self, status: TitleStatus, progress: float | None = None) -> str:
        if status is TitleStatus.DOWNLOADING and progress is not None:
            return self._say("title_state.downloading_progress", percent=percent(progress))
        return self._say(f"title_state.{status.value}")

    def _problem(self, problem: str | None, detail: str | None) -> str | None:
        if not problem:
            return None
        key = f"problem.{problem}"
        phrase = self._say(key) if key in TEXTS[self._language] else problem
        if detail and detail.strip():
            return self._say("problem.detail", problem=phrase, detail=_cut(detail))
        return self._say("problem", problem=phrase)

    # --- list_requests ---------------------------------------------------------------------

    async def list_requests(self, args: ListRequestsArgs) -> dict[str, Any]:
        account = self._store.get(HermesSettings).seerr_user_id
        caller = current_caller()
        own = _only_own(caller)
        query = (args.query or "").strip()
        async with self._sessions() as session:
            rows, total = await find_requests(
                session,
                only=RequestFilter(args.only),
                text=query,
                kind=TitleKind(args.kind) if args.kind else None,
                requested_by_ids=caller.seerr_ids if own else None,
                limit=args.limit,
            )
            links = await jellyfin_links(session, {title.id for _, title in rows})
            names = await people_names(session)
        items = [
            self._request_item(request, title, links, account, names, caller)
            for request, title in rows
        ]
        scope = [self._say("requests.own", name=caller.name)] if own else []
        if not items:
            none = (
                self._say("requests.none.query", query=query)
                if query
                else self._say(f"requests.none.{args.only}")
            )
            return {"text": " ".join([*scope, none]), "requests": [], "total": 0}
        sentences = [*scope, self._say(f"requests.{args.only}", total=total)]
        if total > len(items):
            sentences.append(self._say("requests.newest", shown=len(items)))
        sentences += [item["text"] for item in items]
        return {"text": " ".join(sentences), "requests": items, "total": total}

    def _request_item(
        self,
        request: TitleRequest,
        title: Title,
        links: dict[int, str],
        account: int | None,
        names: PeopleNames,
        caller: Caller,
    ) -> dict[str, Any]:
        if request.status == "pending":
            status = TitleStatus.REQUESTED
        elif request.status == "declined":
            status = TitleStatus.DECLINED
        else:
            status = title.status
        sentences = [f"{self._label(title)} {self._state(status, title.progress)}."]
        problem = None if status is TitleStatus.DECLINED else title.problem
        if (sentence := self._problem(problem, title.problem_detail)) is not None:
            sentences.append(sentence)
        return compact(
            {
                "request_id": request.service_id,
                "request_status": request.status,
                "title_id": title.id,
                "kind": title.kind.value,
                "tmdb_id": title.tmdb_id,
                "title": display_name(title),
                "year": title.year,
                "status": status.value,
                "progress": title.progress if status is TitleStatus.DOWNLOADING else None,
                "problem": problem,
                "seasons": list(request.seasons),
                "requested_by": names.requester(request.requested_by_id, request.requested_by_name),
                "requested_at": request.requested_at.isoformat(),
                "by_agent": account is not None and request.requested_by_id == account,
                "own": caller.owns(request.requested_by_id, account) if caller.is_person else None,
                "jellyfin_url": links.get(title.id),
                "text": " ".join(sentences),
            }
        )

    # --- get_status ------------------------------------------------------------------------

    async def get_status(self, args: StatusArgs) -> dict[str, Any]:
        now = self._clock()
        caller = current_caller()
        own = _only_own(caller)
        async with self._sessions() as session:
            found = await self._find(session, args)
            if isinstance(found, dict):
                return found
            view = await title_view(
                session,
                found.id,
                now=now,
                subtitles_known=await _bazarr_connected(session),
                timeline_limit=0,
            )
            if view is None:  # pragma: no cover - found a moment ago
                raise ToolError(self._say("title.unknown_id", title_id=found.id))
            counts = await episode_counts(session, [found.id])
            names = await people_names(session)
            if not own:
                await follow_title(
                    session,
                    found,
                    kind=found.kind,
                    tmdb_id=found.tmdb_id,
                    name=display_name(found),
                    reason="asked",
                )
                await session.commit()
        title, track = view.title, view.track
        groups = group_queue(
            sorted(view.rows.queue, key=lambda entry: (entry.added_at is None, entry.added_at)),
            view.rows.downloads,
            {title.id: title},
        )
        downloads = [self._download(group, now) for group in groups]
        text = self._title_text(title, track, counts.get(title.id), downloads, follows=not own)
        requests = sorted(
            (
                request
                for request in view.rows.requests
                if not own or request.requested_by_id in caller.seerr_ids
            ),
            key=lambda request: request.requested_at,
            reverse=True,
        )
        return {
            "result": "found",
            "text": text,
            "title": compact(
                {
                    "title_id": title.id,
                    "kind": title.kind.value,
                    "title": display_name(title),
                    "original_title": title.original_name
                    if title.original_name and title.original_name != title.name
                    else None,
                    "year": title.year,
                    "tmdb_id": title.tmdb_id,
                    "tvdb_id": title.tvdb_id,
                    "imdb_id": title.imdb_id,
                    "status": track.status.value,
                    "stage": track.stage.value if track.stage else None,
                    "progress": track.progress,
                    "problem": track.problem.value if track.problem else None,
                    "problem_detail": _cut(track.problem_detail) if track.problem_detail else None,
                    "jellyfin_url": view.jellyfin_url,
                }
            ),
            "steps": [
                compact(
                    {
                        "step": step.stage.value,
                        "state": step.state.value,
                        "at": step.at.isoformat() if step.at else None,
                        "done": step.done,
                        "total": step.total,
                    }
                )
                for step in track.steps
            ],
            "seasons": [_season_view(season) for season in track.seasons],
            "downloads": downloads,
            "requests": [
                compact(
                    {
                        "request_id": request.service_id,
                        "status": request.status,
                        "seasons": list(request.seasons),
                        "requested_by": names.requester(
                            request.requested_by_id, request.requested_by_name
                        ),
                        "requested_at": request.requested_at.isoformat(),
                    }
                )
                for request in requests
            ],
            "followed": not own,
        }

    async def _find(self, session: AsyncSession, args: StatusArgs) -> Title | dict[str, Any]:
        """The one title meant, or the answer that there is none or several."""
        kind = TitleKind(args.kind) if args.kind else None
        if args.title_id is not None:
            title = await session.get(Title, args.title_id)
            if title is None:
                return {
                    "result": "unknown",
                    "text": self._say("title.unknown_id", title_id=args.title_id),
                }
            return title
        query = TitleQuery(
            text=args.query if args.tmdb_id is None else None,
            kind=kind,
            tmdb_id=args.tmdb_id,
            limit=10,
        )
        titles, _total = await find_titles(session, query)
        wanted = (args.query or str(args.tmdb_id)).strip()
        if not titles:
            return {"result": "unknown", "text": self._say("title.unknown", query=wanted)}
        if len(titles) > 1 and args.query:
            same = [
                title
                for title in titles
                if args.query.strip().casefold()
                in (title.name.casefold(), (title.original_name or "").casefold())
            ]
            titles = same if len(same) == 1 else titles
        if len(titles) == 1:
            return titles[0]
        return {
            "result": "several",
            "text": self._say(
                "title.several",
                query=wanted,
                titles=listing(self._language, [self._label(title) for title in titles]),
            ),
            "titles": [
                compact(
                    {
                        "title_id": title.id,
                        "kind": title.kind.value,
                        "title": display_name(title),
                        "year": title.year,
                        "tmdb_id": title.tmdb_id,
                        "status": title.status.value,
                    }
                )
                for title in titles
            ],
        }

    def _title_text(
        self,
        title: Title,
        track: Track,
        counts: EpisodeCount | None,
        downloads: Sequence[dict[str, Any]],
        *,
        follows: bool = True,
    ) -> str:
        sentences = [f"{self._label(title)} {self._state(track.status)}."]
        if counts is not None and counts.episodes and counts.files < counts.episodes:
            sentences.append(
                self._say("episodes.there", files=counts.files, episodes=counts.episodes)
            )
        for season in [
            season
            for season in track.seasons
            if season.status not in _IN_JELLYFIN and (season.monitored or season.files)
        ][:4]:
            if season.status is TitleStatus.UPCOMING and season.next_airing is not None:
                sentences.append(
                    self._say(
                        "title.season_starts",
                        season=season.season_number,
                        date=day(self._language, season.next_airing),
                    )
                )
            elif season.status is not track.status or len(track.seasons) > 1:
                sentences.append(
                    self._say(
                        "title.season",
                        season=season.season_number,
                        state=self._state(season.status),
                    )
                )
        if track.progress is not None and track.status is TitleStatus.DOWNLOADING:
            etas = [item["eta_seconds"] for item in downloads if item.get("eta_seconds")]
            if etas:
                sentences.append(
                    self._say(
                        "title.download",
                        percent=percent(track.progress),
                        eta=duration(self._language, max(etas)),
                    )
                )
            else:
                sentences.append(
                    self._say("title.download_no_eta", percent=percent(track.progress))
                )
        problem = track.problem.value if track.problem else None
        if (sentence := self._problem(problem, track.problem_detail)) is not None:
            sentences.append(sentence)
        reports = self._store.get(HermesReportSettings).enabled
        if follows and reports and track.status not in _SETTLED:
            sentences.append(self._say("title.follow"))
        return " ".join(sentences)

    # --- queue -----------------------------------------------------------------------------

    async def queue(self, args: QueueArgs) -> dict[str, Any]:
        now = self._clock()
        async with self._sessions() as session:
            groups = await queue_groups(session)
            loose = (await unmatched(session)).downloads
        items = [self._download(group, now) for group in groups]
        named = {group.first.download_id for group in groups if group.first.download_id}
        items += [
            self._loose_download(download)
            for download in loose
            if download.state in _ACTIVE_DOWNLOADS and download.download_id not in named
        ]
        items.sort(key=lambda item: _QUEUE_ORDER.index(item["state"]))
        total = len(items)
        items = items[: args.limit]
        if not items:
            return {"text": self._say("queue.none"), "downloads": []}
        sentences = [self._say("queue.some", count=total)]
        if total > len(items):
            sentences.append(self._say("queue.shown", shown=len(items)))
        sentences += [item["text"] for item in items]
        return {"text": " ".join(sentences), "downloads": items}

    def _download(self, group: QueueGroup, now: datetime) -> dict[str, Any]:
        first, download = group.first, group.download
        state = _queue_state(group)
        progress = download.progress if download is not None else first.progress
        if download is not None and download.eta_seconds:
            eta: float | None = float(download.eta_seconds)
        elif first.estimated_completion is not None and first.estimated_completion > now:
            eta = (first.estimated_completion - now).total_seconds()
        else:
            eta = None
        title = group.title
        name = (
            self._label(title)
            if title is not None
            else self._say("queue.unmatched", name=first.release)
        )
        episodes = sorted(
            {
                (entry.season_number, entry.episode_number)
                for entry in group.entries
                if entry.season_number is not None and entry.episode_number is not None
            }
        )
        seasons = sorted(
            {entry.season_number for entry in group.entries if entry.season_number is not None}
        )
        detail = first.error or (first.messages[0] if first.messages else None)
        if download is not None and download.error:
            detail = download.error
        text = self._say(
            "queue.item",
            title=name,
            scope=self._scope(seasons, episodes),
            state=self._queue_phrase(state, progress, eta),
        )
        return compact(
            {
                "title_id": title.id if title is not None else None,
                "kind": title.kind.value if title is not None else None,
                "title": display_name(title) if title is not None else None,
                "year": title.year if title is not None else None,
                "seasons": seasons,
                "episodes": [{"season": s, "episode": e} for s, e in episodes],
                "release": first.release,
                "quality": first.quality,
                "state": state,
                "progress": round(progress, 4),
                "size_bytes": (download.size_bytes if download else None)
                or first.size_bytes
                or None,
                "remaining_bytes": download.remaining_bytes
                if download is not None
                else first.size_left_bytes,
                "speed": download.speed if download is not None else None,
                "eta_seconds": round(eta) if eta else None,
                "client": first.download_client,
                "protocol": first.protocol,
                "problem_detail": _cut(detail)
                if detail and state in ("stalled", "import_blocked", "failed")
                else None,
                "text": text,
            }
        )

    def _loose_download(self, download: DownloadItem) -> dict[str, Any]:
        """A download in a client that no queue of Radarr or Sonarr names."""
        state = {"processing": "importing"}.get(download.state, download.state)
        eta = float(download.eta_seconds) if download.eta_seconds else None
        text = self._say(
            "queue.item",
            title=self._say("queue.unmatched", name=download.name),
            scope="",
            state=self._queue_phrase(state, download.progress, eta),
        )
        return compact(
            {
                "release": download.name,
                "state": state,
                "progress": round(download.progress, 4),
                "size_bytes": download.size_bytes,
                "remaining_bytes": download.remaining_bytes,
                "speed": download.speed,
                "eta_seconds": round(eta) if eta else None,
                "protocol": download.protocol,
                "text": text,
            }
        )

    def _queue_phrase(self, state: str, progress: float, eta: float | None) -> str:
        eta_text = self._say("queue.eta", eta=duration(self._language, eta)) if eta else ""
        if state == "downloading":
            return self._say("queue_state.downloading", percent=percent(progress), eta=eta_text)
        if state == "stalled":
            return self._say("queue_state.stalled", percent=percent(progress))
        return self._say(f"queue_state.{state}")

    def _scope(self, seasons: Sequence[int], episodes: Sequence[tuple[int, int]]) -> str:
        if len(seasons) != 1:
            return ""
        numbers_of = [episode for _season, episode in episodes]
        if not numbers_of:
            return self._say("scope.season", season=seasons[0])
        if len(numbers_of) == 1:
            return self._say("scope.episode", season=seasons[0], episode=numbers_of[0])
        return self._say(
            "scope.episodes", season=seasons[0], episodes=numbers(self._language, numbers_of)
        )

    # --- whats_new -------------------------------------------------------------------------

    async def whats_new(self, args: NewArgs) -> dict[str, Any]:
        since = self._clock() - timedelta(days=args.days)
        async with self._sessions() as session:
            arrivals = await title_events(
                session, event_types=(TITLE_AVAILABLE,), since=since, limit=500
            )
            ids = {event.title_id for event in arrivals if event.title_id is not None}
            titles = await titles_by_id(session, ids)
            links = await jellyfin_links(session, ids)
        found: dict[int, dict[str, Any]] = {}
        for event in arrivals:  # newest first
            title = titles.get(event.title_id or 0)
            if title is None or (args.kind and title.kind.value != args.kind):
                continue
            new = event.data.get("new_episodes")
            entry = found.setdefault(
                title.id,
                {
                    "title": title,
                    "arrived_at": event.occurred_at,
                    "new_episodes": 0,
                },
            )
            if isinstance(new, int):
                entry["new_episodes"] += new
        items = []
        for entry in list(found.values())[: args.limit]:
            title = entry["title"]
            count = entry["new_episodes"] if title.kind is TitleKind.SERIES else 0
            name = self._label(title)
            if count == 1:
                text = self._say("new.episode", title=name)
            elif count > 1:
                text = self._say("new.episodes", title=name, count=count)
            else:
                text = name
            items.append(
                compact(
                    {
                        "title_id": title.id,
                        "kind": title.kind.value,
                        "title": display_name(title),
                        "year": title.year,
                        "tmdb_id": title.tmdb_id,
                        "arrived_at": entry["arrived_at"].isoformat(),
                        "new_episodes": count or None,
                        "jellyfin_url": links.get(title.id),
                        "text": text,
                    }
                )
            )
        if not items:
            return {"text": self._say("new.none", days=args.days), "titles": []}
        text = self._say(
            "new.some", days=args.days, titles="; ".join(item["text"] for item in items)
        )
        return {"text": text, "titles": items}

    # --- whats_coming ----------------------------------------------------------------------

    async def whats_coming(self, args: ComingArgs) -> dict[str, Any]:
        start = self._clock()
        end = start + timedelta(days=args.days)
        services = self._services()
        entries: list[_Coming] = []
        failures: list[str] = []
        connected = 0
        if args.kind != "series":
            async with optional(services.radarr()) as radarr:
                if radarr is not None:
                    connected += 1
                    try:
                        movies = await radarr.calendar(start, end)
                    except IntegrationError as exc:
                        failures.append(
                            self._say("coming.failed", manager="Radarr", error=str(exc))
                        )
                    else:
                        entries += self._films(movies, start, end)
        if args.kind != "movie":
            async with optional(services.sonarr()) as sonarr:
                if sonarr is not None:
                    connected += 1
                    try:
                        episodes = await sonarr.calendar(start, end)
                    except IntegrationError as exc:
                        failures.append(
                            self._say("coming.failed", manager="Sonarr", error=str(exc))
                        )
                    else:
                        entries += self._episodes(episodes)
        if not connected:
            raise ToolError(self._say("error.no_managers"))
        entries.sort(key=lambda entry: (entry.when, entry.title.casefold()))
        entries = entries[: args.limit]
        items = [{**entry.facts, "text": entry.text} for entry in entries]
        if entries:
            sentences = [
                self._say(
                    "coming.some",
                    days=args.days,
                    items="; ".join(entry.text for entry in entries),
                )
            ]
        else:
            sentences = [self._say("coming.none", days=args.days)]
        sentences += [_end(failure) for failure in failures]
        return compact({"text": " ".join(sentences), "entries": items})

    def _films(self, movies: Iterable[Movie], start: datetime, end: datetime) -> list[_Coming]:
        found: list[_Coming] = []
        for movie in movies:
            name = label(self._language, movie.title, "movie", movie.year)
            for release, when in (
                ("cinema", movie.in_cinemas),
                ("digital", movie.digital_release),
                ("physical", movie.physical_release),
            ):
                if when is None or not start.date() <= when.date() <= end.date():
                    continue
                text = self._say(
                    "coming.movie",
                    date=day(self._language, when.date()),
                    title=name,
                    release=self._say(f"release.{release}"),
                )
                found.append(
                    _Coming(
                        when=when.date(),
                        kind="movie",
                        title=movie.title,
                        year=movie.year,
                        facts=compact(
                            {
                                "kind": "movie",
                                "title": movie.title,
                                "year": movie.year,
                                "tmdb_id": movie.tmdb_id,
                                "date": when.date().isoformat(),
                                "release": release,
                                "has_file": movie.has_file,
                            }
                        ),
                        text=text,
                    )
                )
        return found

    def _episodes(self, episodes: Iterable[Episode]) -> list[_Coming]:
        grouped: dict[tuple[int, date, int], list[Episode]] = {}
        for episode in episodes:
            aired = (
                episode.air_date_utc.astimezone().date()
                if episode.air_date_utc is not None
                else episode.air_date
            )
            if aired is None:
                continue
            grouped.setdefault((episode.series_id, aired, episode.season_number), []).append(
                episode
            )
        found: list[_Coming] = []
        for (_series_id, aired, season), group in grouped.items():
            series = group[0].series
            name = series.title if series is not None else "?"
            year = series.year if series is not None else None
            numbers_of = sorted(episode.episode_number for episode in group)
            if len(numbers_of) == 1:
                scope = self._say("scope.episode", season=season, episode=numbers_of[0])
            else:
                scope = self._say(
                    "scope.episodes", season=season, episodes=numbers(self._language, numbers_of)
                )
            text = self._say(
                "coming.episodes",
                date=day(self._language, aired),
                title=label(self._language, name, "series", year),
                scope=scope,
            )
            found.append(
                _Coming(
                    when=aired,
                    kind="series",
                    title=name,
                    year=year,
                    facts=compact(
                        {
                            "kind": "series",
                            "title": name,
                            "year": year,
                            "tmdb_id": series.tmdb_id if series is not None else None,
                            "tvdb_id": series.tvdb_id if series is not None else None,
                            "date": aired.isoformat(),
                            "season": season,
                            "episodes": numbers_of,
                            "episode_titles": [episode.title for episode in group if episode.title],
                        }
                    ),
                    text=text,
                )
            )
        return found


# ------------------------------------------------------------------------------ helpers


def _only_own(caller: Caller) -> bool:
    """A person who may only request sees their own requests and gets no reports."""
    return caller.is_person and not caller.admin


def _cut(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_DETAIL else text[: MAX_DETAIL - 1].rstrip() + "…"


def _end(sentence: str) -> str:
    return sentence if sentence.endswith((".", "!", "?")) else f"{sentence}."


def _queue_state(group: QueueGroup) -> str:
    """Where one download stands, in one word for the agent."""
    first, download = group.first, group.download
    tracked = {entry.tracked_state for entry in group.entries}
    if "importBlocked" in tracked:
        return "import_blocked"
    if tracked & {"importPending", "importing"}:
        return "importing"
    if (
        first.status == "failed"
        or first.tracked_status == "error"
        or (download is not None and download.state == "error")
    ):
        return "failed"
    if not first.download_id or first.status == "delay":
        return "delayed"
    if download is not None:
        return {
            "queued": "queued",
            "downloading": "downloading",
            "stalled": "stalled",
            "paused": "paused",
            "processing": "importing",
            "seeding": "importing",
            "completed": "importing",
        }.get(download.state, "downloading")
    return {
        "queued": "queued",
        "paused": "paused",
        "completed": "importing",
    }.get(first.status, "downloading")


def _season_view(season: SeasonTrack) -> dict[str, Any]:
    return compact(
        {
            "season": season.season_number,
            "status": season.status.value,
            "monitored": season.monitored,
            "episodes": season.episodes,
            "files": season.files,
            "total": season.total,
            "in_jellyfin": season.in_library,
            "downloading": season.downloading or None,
            "subtitles_missing": season.subtitles_missing or None,
            "next_airing": season.next_airing.isoformat() if season.next_airing else None,
        }
    )


async def _bazarr_connected(session: AsyncSession) -> bool:
    return any(
        row.kind is ServiceKind.BAZARR and row.enabled for row in await list_connections(session)
    )
