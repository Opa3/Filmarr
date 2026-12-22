"""Subtitles (FP-16): what is missing, whether Bazarr's providers deliver, and the orders of
the page "Untertitel". See ``docs/untertitel.md``.

Reading what is missing comes from Filmarr's copy (``GET /subtitles``); the providers, the
queue of Bazarr and the episodes of a series are asked live. Films go by their ID in Radarr,
series by their ID in Sonarr and episodes by Sonarr's episode ID, as Bazarr knows them.
Searching, loading a hit and lifting the blocks of the providers stand in the history as
``action.*`` with the login as actor.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.subtitles.desk import SubtitleChoice, SubtitleError, Target
from filmarr.core.subtitles.orders import Search
from filmarr.core.subtitles.queries import Gap, GapSort, find_gaps, gap_of_title
from filmarr.db.models.problems import ACTIVE_STATES, Problem, ProblemKind
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.subtitles.base import SubtitleJobState
from filmarr.jobs.handlers.subtitles import get_subtitles, recheck_soon

from ._titles import TitleOut, titles_out_by_id

router = APIRouter(prefix="/subtitles", tags=["subtitles"])

LANGUAGE = r"^[a-z]{2,3}(:(forced|hi))?$"
"""``de``, ``en:forced``, ``en:hi``."""


# ------------------------------------------------------------------------------ errors


class SubtitleFailure(BaseModel):
    """Why an order did not go through, as ``detail`` of the error."""

    code: str
    """``no_connection``, ``invalid``, ``expired`` (search the hits again), ``gone`` (Bazarr does
    not know it), ``nothing_missing``, ``refused``, ``csrf``, ``auth``, ``unreachable``. The page
    says it in its own words."""
    message: str
    """What Bazarr or Filmarr said, in English, for the logs."""
    reason: str | None = None
    """Bazarr's own sentence (``All providers are throttled``)."""


class _Error(BaseModel):
    detail: SubtitleFailure


_ERRORS: dict[int | str, dict[str, Any]] = {
    409: {"model": _Error, "description": "No Bazarr, nothing to do, or Bazarr says no."},
    422: {"model": _Error, "description": "Something the order needs is missing."},
    502: {"model": _Error, "description": "Bazarr cannot be reached or lets nobody in."},
}

_STATUS = {
    "invalid": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "csrf": status.HTTP_502_BAD_GATEWAY,
    "auth": status.HTTP_502_BAD_GATEWAY,
    "unreachable": status.HTTP_502_BAD_GATEWAY,
}
"""Everything else is 409, as with the interventions."""


def _error(exc: SubtitleError) -> HTTPException:
    body = SubtitleFailure(code=exc.code, message=str(exc), reason=exc.reason)
    return HTTPException(_STATUS.get(exc.code, status.HTTP_409_CONFLICT), body.model_dump())


# ----------------------------------------------------------------------------- missing


class SeasonGapOut(BaseModel):
    season: int
    episodes: int
    """Episodes of this season that miss a subtitle."""


class GapOut(BaseModel):
    id: int
    kind: TitleKind
    service_id: int
    """The film in Radarr or the series in Sonarr: what the orders go by."""
    name: str
    title: TitleOut | None
    """``None``: Filmarr has no title for what Bazarr reports."""
    missing: list[str]
    """``de``, ``en:forced``, ``en:hi``."""
    episodes_missing: int
    seasons: list[SeasonGapOut]
    since: datetime
    """When Filmarr first saw something missing."""
    problem_id: int | None
    """The open or put off intervention "subtitles missing" of the title."""


class LanguageCount(BaseModel):
    language: str
    titles: int


class BazarrOut(BaseModel):
    """The active Bazarr connection."""

    id: int
    name: str
    link_url: str
    """For links a person clicks."""


class GapPage(BaseModel):
    items: list[GapOut]
    total: int
    limit: int
    offset: int
    movies: int
    series: int
    episodes: int
    """Episodes with a gap, all series together."""
    languages: list[LanguageCount]
    """Every missing language and how many films and series miss it, most first."""
    bazarr: BazarrOut | None
    """``None``: no active Bazarr connection, nothing can be searched."""


@router.get("")
async def list_gaps(
    session: SessionDep,
    context: ContextDep,
    kind: Annotated[TitleKind | None, Query(description="Only films or only series.")] = None,
    language: Annotated[str | None, Query(pattern=LANGUAGE, description="Missing this.")] = None,
    q: Annotated[str | None, Query(max_length=200, description="Part of the name.")] = None,
    sort: Annotated[GapSort, Query(description="``since``: longest missing first.")] = "since",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> GapPage:
    """Films and series Bazarr misses subtitles for, from Filmarr's copy."""
    gaps = await find_gaps(
        session, kind=kind, language=language, q=q, sort=sort, limit=limit, offset=offset
    )
    return GapPage(
        items=await _gaps_out(session, gaps.items),
        total=gaps.total,
        limit=limit,
        offset=offset,
        movies=gaps.movies,
        series=gaps.series,
        episodes=gaps.episodes,
        languages=[
            LanguageCount(language=code, titles=count) for code, count in gaps.languages.items()
        ],
        bazarr=await _bazarr_out(context),
    )


class TitleGapOut(BaseModel):
    gap: GapOut | None
    """``None``: the title misses nothing, or Bazarr does not look after it."""
    bazarr: BazarrOut | None


@router.get("/titles/{title_id}")
async def title_gap(title_id: int, session: SessionDep, context: ContextDep) -> TitleGapOut:
    """What one title misses, for its page."""
    gap = await gap_of_title(session, title_id)
    items = await _gaps_out(session, [gap]) if gap is not None else []
    return TitleGapOut(gap=items[0] if items else None, bazarr=await _bazarr_out(context))


async def _gaps_out(session: AsyncSession, gaps: Sequence[Gap]) -> list[GapOut]:
    title_ids = {gap.title.id for gap in gaps if gap.title is not None}
    titles = await titles_out_by_id(session, title_ids)
    problems: dict[int, int] = {}
    if title_ids:
        rows = await session.execute(
            select(Problem.title_id, Problem.id).where(
                Problem.kind == ProblemKind.SUBTITLES_MISSING,
                Problem.state.in_(ACTIVE_STATES),
                Problem.closed_at.is_(None),
                Problem.title_id.in_(title_ids),
            )
        )
        problems = {title_id: problem_id for title_id, problem_id in rows.all() if title_id}
    return [
        GapOut(
            id=gap.id,
            kind=gap.kind,
            service_id=gap.service_id,
            name=gap.name,
            title=titles.get(gap.title.id) if gap.title is not None else None,
            missing=list(gap.missing),
            episodes_missing=gap.episodes_missing,
            seasons=[
                SeasonGapOut(season=season, episodes=count) for season, count in gap.seasons.items()
            ],
            since=gap.since,
            problem_id=problems.get(gap.title.id) if gap.title is not None else None,
        )
        for gap in gaps
    ]


async def _bazarr_out(context: AppContext) -> BazarrOut | None:
    try:
        config = await get_connections(context).config(ServiceKind.BAZARR)
    except UnreadableCredentialsError:
        config = None
    if config is None:
        return None
    return BazarrOut(id=config.id, name=config.name, link_url=config.link_url)


class EpisodeOut(BaseModel):
    episode_id: int
    """Sonarr's ID of the episode: what the orders go by."""
    season: int
    episode: int
    title: str
    missing: list[str]
    present: list[str]
    """The subtitles it has, embedded ones included."""


@router.get("/series/{sonarr_series_id}/episodes", responses=_ERRORS)
async def episodes(sonarr_series_id: int, context: ContextDep) -> list[EpisodeOut]:
    """The episodes of a series that miss subtitles, live from Bazarr, first season first."""
    try:
        found = await get_subtitles(context).episodes(sonarr_series_id)
    except SubtitleError as exc:
        raise _error(exc) from exc
    return [
        EpisodeOut(
            episode_id=episode.episode_id,
            season=episode.season,
            episode=episode.episode,
            title=episode.title,
            missing=list(episode.missing),
            present=list(episode.present),
        )
        for episode in found
    ]


# --------------------------------------------------------------------------- providers


class ProviderOut(BaseModel):
    name: str
    ok: bool
    reason: str | None
    """Why it is blocked, in Bazarr's word (``TooManyRequests``)."""
    blocked_until: datetime | None
    """When Bazarr asks it again, estimated from Bazarr's words."""


class JobOut(BaseModel):
    id: int
    name: str
    """What the job does, in Bazarr's words."""
    state: SubtitleJobState
    updated_at: datetime | None
    progress: float | None
    message: str


class BazarrStateOut(BaseModel):
    providers: list[ProviderOut]
    """Blocked ones first."""
    jobs: list[JobOut]
    """What waits and runs first, then the latest that ended."""


_JOB_ORDER = {SubtitleJobState.RUNNING: 0, SubtitleJobState.PENDING: 1}


@router.get("/bazarr", responses=_ERRORS)
async def bazarr_state(context: ContextDep) -> BazarrStateOut:
    """Which providers deliver, and what Bazarr is working on. Asked live."""
    try:
        state = await get_subtitles(context).state()
    except SubtitleError as exc:
        raise _error(exc) from exc
    providers = sorted(state.providers, key=lambda provider: (provider.ok, provider.name.lower()))
    jobs = sorted(
        state.jobs,
        key=lambda job: (
            _JOB_ORDER.get(job.state, 2),
            -(job.updated_at.timestamp() if job.updated_at else 0),
        ),
    )
    return BazarrStateOut(
        providers=[
            ProviderOut(
                name=provider.name,
                ok=provider.ok,
                reason=provider.reason,
                blocked_until=provider.blocked_until,
            )
            for provider in providers
        ],
        jobs=[
            JobOut(
                id=job.id,
                name=job.name,
                state=job.state,
                updated_at=job.updated_at,
                progress=job.progress,
                message=job.message,
            )
            for job in jobs[:20]
        ],
    )


class ResetOut(BaseModel):
    reset: list[str]
    """The providers that were blocked."""


@router.post("/providers/reset", responses=_ERRORS)
async def reset_providers(context: ContextDep, user: CurrentUserDep) -> ResetOut:
    """Lift the blocks of all providers, so Bazarr asks them again at once."""
    try:
        blocked = await get_subtitles(context).reset_providers(actor=user.actor, who=user.name)
    except SubtitleError as exc:
        raise _error(exc) from exc
    return ResetOut(reset=list(blocked))


# ------------------------------------------------------------------------------ search


class SearchIn(BaseModel):
    kind: Literal["movie", "series"]
    id: int
    """``radarr_id`` or ``sonarr_series_id``."""
    season: Annotated[int | None, Field(ge=0)] = None
    """Series: only this season."""
    episode: Annotated[int | None, Field(ge=0)] = None
    """Series: only this episode of ``season``."""
    episode_id: int | None = None
    """Series: only this episode, by Sonarr's ID."""
    language: Annotated[str | None, Field(pattern=LANGUAGE)] = None
    """Only this language, whether it is missing or not."""

    @model_validator(mode="after")
    def _fits(self) -> "SearchIn":
        narrowed = (self.season, self.episode, self.episode_id) != (None, None, None)
        if self.kind == "movie" and narrowed:
            raise ValueError("a film has no seasons or episodes")
        if self.episode is not None and self.season is None:
            raise ValueError("an episode needs its season")
        return self


class EpisodeNumber(BaseModel):
    season: int
    episode: int


class SearchedOut(BaseModel):
    name: str
    title_id: int | None
    episodes: list[EpisodeNumber]
    """Searched one by one; empty: the film or the whole series."""
    left_out: int
    """Episodes beyond the 50 one search orders."""
    languages: list[str]


@router.post("/search", status_code=status.HTTP_202_ACCEPTED, responses=_ERRORS)
async def search(body: SearchIn, context: ContextDep, user: CurrentUserDep) -> SearchedOut:
    """Have Bazarr search the missing subtitles (or one language) and load the best hits. It
    works on it in the background; Filmarr looks again two minutes later."""
    what = Search(
        kind=TitleKind(body.kind),
        service_id=body.id,
        season=body.season,
        episode=body.episode,
        episode_id=body.episode_id,
        language=body.language,
    )
    try:
        searched = await get_subtitles(context).search(what, actor=user.actor, who=user.name)
    except SubtitleError as exc:
        raise _error(exc) from exc
    await recheck_soon(context)
    return SearchedOut(
        name=searched.name,
        title_id=searched.title_id,
        episodes=[EpisodeNumber(season=s, episode=e) for s, e in searched.episodes],
        left_out=searched.left_out,
        languages=list(searched.languages),
    )


# -------------------------------------------------------------------------- by hand


class CandidateOut(BaseModel):
    id: str
    """To load it: valid for 30 minutes."""
    provider: str
    language: str
    score: float
    """How well it fits the file, 0 to 1."""
    forced: bool
    hearing_impaired: bool
    release_names: list[str]
    uploader: str | None
    matches: list[str]
    misses: list[str]


def _candidates(found: list[SubtitleChoice]) -> list[CandidateOut]:
    return [
        CandidateOut(
            id=choice.id,
            provider=choice.provider,
            language=choice.language,
            score=choice.score,
            forced=choice.forced,
            hearing_impaired=choice.hearing_impaired,
            release_names=list(choice.release_names),
            uploader=choice.uploader,
            matches=list(choice.matches),
            misses=list(choice.misses),
        )
        for choice in found
    ]


@router.get("/movies/{radarr_id}/candidates", responses=_ERRORS)
async def movie_candidates(radarr_id: int, context: ContextDep) -> list[CandidateOut]:
    """What the providers have for a film, best first. Takes a while."""
    try:
        return _candidates(await get_subtitles(context).candidates(Target.movie(radarr_id)))
    except SubtitleError as exc:
        raise _error(exc) from exc


@router.get("/episodes/{sonarr_episode_id}/candidates", responses=_ERRORS)
async def episode_candidates(sonarr_episode_id: int, context: ContextDep) -> list[CandidateOut]:
    """What the providers have for an episode, best first. Takes a while."""
    target = Target.episode(sonarr_episode_id)
    try:
        return _candidates(await get_subtitles(context).candidates(target))
    except SubtitleError as exc:
        raise _error(exc) from exc


class PickedOut(BaseModel):
    name: str
    title_id: int | None
    language: str
    provider: str
    episode: EpisodeNumber | None


async def _pick(
    target: Target, candidate_id: str, context: ContextDep, user: CurrentUserDep
) -> PickedOut:
    try:
        picked = await get_subtitles(context).pick(
            target, candidate_id, actor=user.actor, who=user.name
        )
    except SubtitleError as exc:
        raise _error(exc) from exc
    await recheck_soon(context)
    return PickedOut(
        name=picked.name,
        title_id=picked.title_id,
        language=picked.choice.language,
        provider=picked.choice.provider,
        episode=(
            EpisodeNumber(season=picked.episode[0], episode=picked.episode[1])
            if picked.episode
            else None
        ),
    )


@router.post("/movies/{radarr_id}/candidates/{candidate_id}", responses=_ERRORS)
async def pick_movie(
    radarr_id: int,
    candidate_id: Annotated[str, Path(max_length=64)],
    context: ContextDep,
    user: CurrentUserDep,
) -> PickedOut:
    """Load a hit of ``GET …/candidates`` for the film."""
    return await _pick(Target.movie(radarr_id), candidate_id, context, user)


@router.post("/episodes/{sonarr_episode_id}/candidates/{candidate_id}", responses=_ERRORS)
async def pick_episode(
    sonarr_episode_id: int,
    candidate_id: Annotated[str, Path(max_length=64)],
    context: ContextDep,
    user: CurrentUserDep,
) -> PickedOut:
    """Load a hit of ``GET …/candidates`` for the episode."""
    return await _pick(Target.episode(sonarr_episode_id), candidate_id, context, user)
