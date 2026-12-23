"""Interventions (FP-14): what waits for a person, and deciding about it. See
``docs/eingriffe.md``.

Reading: the list (open and put off ones by default), one intervention, the counts for the
sidebar. Deciding: put off, leave, open again, and the options of the intervention
(``POST /problems/{id}/actions/{option}``). What an option is about to do can be looked at
first: the hits of the interactive search (with what they replace), the files a manual import
takes, the file that "delete and search again" deletes, the subtitles of the providers.
"""

from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.core.ai.advice import advisable
from filmarr.core.problems import bulk, store, texts
from filmarr.core.problems.actions import COMMENT_LENGTH, ActionError, Choice
from filmarr.core.problems.options import PRIMARY, Option
from filmarr.core.problems.scan import Phase, ScanWatch
from filmarr.core.problems.store import ProblemError, ProblemQuery
from filmarr.core.requests.decide import REASON_LENGTH
from filmarr.db.base import utcnow
from filmarr.db.models.problems import ACTIVE_STATES, Problem, ProblemKind, ProblemState
from filmarr.jobs.handlers.problems import (
    ask_reports_soon,
    ask_services_soon,
    detect_soon,
    follow_up,
    get_actions,
)

from ._titles import TitleOut, titles_out_by_id

router = APIRouter(prefix="/problems", tags=["problems"])

type Language = Literal["de", "en"]

_HIDDEN_DATA = {"marker", "queue_ids", "covers"}
"""What stays inside: the marker of a standstill, the queue entries of the service and what a
cause about several things covers."""


class ProgressOut(BaseModel):
    """What the service says about the option that was carried out (``scan_library``)."""

    phase: Phase
    """``starting`` (asked for, not begun), ``running``, ``reading`` (over, Filmarr reads what it
    brought) or ``over``: everything is done and the intervention is still there."""
    share: float | None
    """0 to 1 while it runs, if the service says so."""
    finished_at: datetime | None
    ok: bool | None
    """Once it is finished: ``False`` if it was stopped or failed."""


class ProblemOut(BaseModel):
    id: int
    kind: ProblemKind
    state: ProblemState
    """``open``, ``snoozed`` (put off), ``resolved`` (the cause is gone) or ``dismissed`` (left
    alone; with ``closed_at`` once the cause is gone too)."""
    reason: str
    """Why, in one sentence, in the language asked for."""
    detail: str | None
    """The service's own words."""
    data: dict[str, Any]
    """What the cause is about, for a page to say it in its own words: ``service``, ``release``,
    ``quality``, ``size_bytes``, ``seasons``, ``episodes``, ``messages``, ``requested_by``,
    ``languages``, ``reason`` (``no_data`` or ``no_progress``), ``progress``, ``subject``
    (``connection``, ``health``, ``disk``, ``indexer``), ``path``, ``free_bytes`` ..."""
    title: TitleOut | None
    since: datetime
    """When the cause began, as far as Filmarr can tell."""
    opened_at: datetime | None
    closed_at: datetime | None
    snoozed_until: datetime | None
    decided_by: str | None
    """Who decided last (``user:<login>``, ``hermes``)."""
    decided_at: datetime | None
    action: Option | None
    """The option carried out last."""
    action_at: datetime | None
    action_error: str | None
    """Why that option failed, in the service's words."""
    working: bool
    """An option was carried out a moment ago and the services are on it: show it as being
    done instead of offering the options again."""
    progress: ProgressOut | None
    """How far that option is, for one the service reports about. ``None``: it says nothing."""
    options: list[Option]
    """In the order a page shows them: the first ``primary`` as buttons, the rest behind
    "more". Putting off and leaving go for every intervention and are not listed."""
    primary: int
    advisable: bool
    """The choice between the options is not obvious, so a page may offer "Rat der KI"
    (``POST /problems/{id}/advice``, docs/ki.md). Whether the switch for it is on, the page
    reads from the settings."""


class ProblemPage(BaseModel):
    items: list[ProblemOut]
    total: int
    limit: int
    offset: int


class SummaryOut(BaseModel):
    open: int
    """For the number in the sidebar."""
    snoozed: int
    by_kind: dict[ProblemKind, int]
    """Open ones, by kind."""
    unmatched: int = 0
    """Open ones about a download Radarr or Sonarr cannot match to a film or series: they have
    a download but no title. ``unmatched`` of the list narrows it to these."""


class ProblemFailure(BaseModel):
    """Why a decision did not go through, as ``detail`` of the error."""

    code: str
    """``unknown_problem``, ``closed``, ``not_offered``, ``invalid``, ``expired``, ``changed``,
    ``not_allowed``, ``no_connection``, ``gone``, ``nothing_to_import``, ``refused``, ``csrf``,
    ``auth``, ``unreachable``, ``confirm_required``. The page says it in its own words."""
    message: str
    """What the service or Filmarr said, in English, for the logs."""
    done: str | None = None
    """What had been done before it failed. ``removed``: the old download is already removed and
    blocked, the new release did not come. ``file_deleted``: the file is gone, but its release
    was not blocked or no other one searched."""
    reason: str | None = None
    """Seerr's reason for a refusal."""


class _Error(BaseModel):
    detail: ProblemFailure


_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": _Error, "description": "No such intervention."},
    409: {
        "model": _Error,
        "description": "Not open any more, not an option of it, or the service says no.",
    },
    422: {"model": _Error, "description": "Something the option needs is missing."},
    502: {"model": _Error, "description": "The service cannot be reached or lets nobody in."},
}

_STATUS = {
    "unknown_problem": status.HTTP_404_NOT_FOUND,
    "invalid": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "confirm_required": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "csrf": status.HTTP_502_BAD_GATEWAY,
    "auth": status.HTTP_502_BAD_GATEWAY,
    "unreachable": status.HTTP_502_BAD_GATEWAY,
}
"""Everything else is 409."""


def _error(exc: ActionError | ProblemError) -> HTTPException:
    body = ProblemFailure(
        code=exc.code,
        message=str(exc),
        done=getattr(exc, "done", None),
        reason=getattr(exc, "reason", None),
    )
    return HTTPException(_STATUS.get(exc.code, status.HTTP_409_CONFLICT), body.model_dump())


def _out(
    row: Problem, title: TitleOut | None, language: Language, now: datetime, scans: ScanWatch
) -> ProblemOut:
    options = store.options(row)
    progress = scans.progress_of(row, now)
    return ProblemOut(
        id=row.id,
        kind=row.kind,
        state=row.state,
        reason=texts.reason(
            language,
            row.kind,
            row.data,
            name=title.name if title else None,
            year=title.year if title else None,
            detail=row.detail,
            since=row.since,
            now=row.closed_at or now,
        ),
        detail=row.detail,
        data={key: value for key, value in row.data.items() if key not in _HIDDEN_DATA},
        title=title,
        since=row.since,
        opened_at=row.opened_at,
        closed_at=row.closed_at,
        snoozed_until=row.snoozed_until,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        action=Option(row.action) if row.action in set(Option) else None,
        action_at=row.action_at,
        action_error=row.action_error,
        working=store.working(row, now, progress),
        progress=ProgressOut(
            phase=progress.phase,
            share=progress.share,
            finished_at=progress.finished_at,
            ok=progress.ok,
        )
        if progress is not None
        else None,
        options=list(options),
        primary=PRIMARY,
        advisable=advisable(row, options),
    )


async def _many(
    session: SessionDep, context: ContextDep, rows: list[Problem], language: Language
) -> list[ProblemOut]:
    titles = await titles_out_by_id(session, {row.title_id for row in rows if row.title_id})
    now = utcnow()
    scans = get_actions(context).scans
    if any(scans.asks(row) for row in rows):
        await scans.look()
    return [_out(row, titles.get(row.title_id or 0), language, now, scans) for row in rows]


async def _one(
    session: SessionDep, context: ContextDep, problem_id: int, language: Language
) -> ProblemOut:
    try:
        row = await store.load(session, problem_id)
    except ProblemError as exc:
        raise _error(exc) from exc
    return (await _many(session, context, [row], language))[0]


LanguageQuery = Annotated[Language, Query(alias="lang", description="Language of ``reason``.")]


# ------------------------------------------------------------------------------ reading


@router.get("")
async def list_problems(
    session: SessionDep,
    context: ContextDep,
    state: Annotated[
        list[Literal["open", "snoozed", "resolved", "dismissed"]] | None,
        Query(description="One or more; left out: ``open`` and ``snoozed``."),
    ] = None,
    kind: Annotated[list[ProblemKind] | None, Query()] = None,
    title_id: int | None = None,
    unmatched: Annotated[
        bool,
        Query(description="Only downloads Radarr or Sonarr cannot match to a film or series."),
    ] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    language: LanguageQuery = "de",
) -> ProblemPage:
    """The interventions, the longest waiting first (closed ones: the latest first)."""
    states = tuple(ProblemState(value) for value in state) if state else ACTIVE_STATES
    rows, total = await store.find(
        session,
        ProblemQuery(
            states=states,
            kinds=tuple(kind or ()),
            title_id=title_id,
            unmatched=unmatched,
            limit=limit,
            offset=offset,
        ),
    )
    return ProblemPage(
        items=await _many(session, context, rows, language),
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/summary")
async def summary(session: SessionDep) -> SummaryOut:
    """How many wait: the number in the sidebar and on the overview."""
    counts = await store.counts(session)
    return SummaryOut(
        open=counts.open,
        snoozed=counts.snoozed,
        by_kind=counts.by_kind,
        unmatched=counts.unmatched,
    )


class ScanOut(BaseModel):
    """The scan of all libraries of Jellyfin, whoever started it."""

    known: bool
    """``False``: Jellyfin is not connected, does not answer or does not say."""
    running: bool = False
    share: float | None = None
    """0 to 1 while it runs: the share of the folders, not of the time."""
    finished_at: datetime | None = None
    """When the last one ended."""


@router.get("/scan")
async def library_scan(context: ContextDep) -> ScanOut:
    """How far the scan of Jellyfin is right now. Asks Jellyfin, at most every two seconds
    however many pages ask."""
    scan = await get_actions(context).scans.look()
    if scan is None:
        return ScanOut(known=False)
    return ScanOut(
        known=True, running=scan.running, share=scan.progress, finished_at=scan.finished_at
    )


class DetectStarted(BaseModel):
    queued: bool = True


@router.post("/detect", status_code=status.HTTP_202_ACCEPTED)
async def detect(context: ContextDep) -> DetectStarted:
    """Look for interventions now, in Filmarr's copy and at the services."""
    await detect_soon(context)
    await ask_services_soon(context)
    await ask_reports_soon(context)
    return DetectStarted()


# ------------------------------------------------------------------------ several at once


class BulkIn(BaseModel):
    ids: Annotated[list[int], Field(min_length=1, max_length=bulk.MAX_IDS)]
    """The interventions, at most ``50``: each one asks a service, one after the other."""
    action: str
    """``snooze``, ``dismiss``, ``reopen`` or an option that needs nothing but the click:
    ``retry_import``, ``blocklist_search``, ``remove``, ``wait``, ``search``, ``approve``,
    ``retry_request``, ``scan_library``, ``search_subtitles``, ``check_service``,
    ``test_indexer``."""
    hours: Annotated[int | None, Field(ge=1, le=720)] = None
    """``snooze``: for how many hours. Left out: 24 hours."""
    confirm: bool = False
    """Must be ``true`` for ``remove`` and ``blocklist_search``: they take the downloads out of
    the service and the download client, files included."""


class BulkDone(BaseModel):
    id: int
    ok: bool
    """``False``: carried out, but the answer is bad news (a test failed)."""
    message: str


class BulkFailure(ProblemFailure):
    id: int


class BulkOut(BaseModel):
    """Each intervention on its own: one that cannot be decided does not stop the others."""

    done: list[BulkDone]
    failed: list[BulkFailure]


@router.post("/bulk", responses={422: _ERRORS[422]})
async def decide_many(
    body: BulkIn, session: SessionDep, context: ContextDep, user: CurrentUserDep
) -> BulkOut:
    """Carry out one answer on several interventions: an option, or putting them off, leaving
    them, opening them again. Each goes as if it had been chosen alone and stands in the
    history with the login as actor. Taking downloads away needs ``confirm``."""
    try:
        action = bulk.parse(body.action)
    except ValueError as exc:
        raise _error(ProblemError("invalid", str(exc))) from exc
    if bulk.needs_confirmation(action) and not body.confirm:
        message = f"{body.action} removes downloads: confirm it"
        raise _error(ProblemError("confirm_required", message))
    if isinstance(action, bulk.Quiet):
        result = await bulk.decide_quietly(
            context.session_factory,
            body.ids,
            action,
            actor=user.actor,
            now=utcnow(),
            hours=body.hours,
        )
    else:
        result = await bulk.carry_out(
            get_actions(context), body.ids, action, actor=user.actor, who=user.name
        )
    for done in result.done:
        if done.outcome is not None:
            await follow_up(context, done.outcome)
    session.expire_all()
    return BulkOut(
        done=[BulkDone(id=d.problem_id, ok=d.ok, message=d.message) for d in result.done],
        failed=[
            BulkFailure(
                id=f.problem_id, code=f.code, message=f.message, done=f.done, reason=f.reason
            )
            for f in result.failed
        ],
    )


@router.get("/{problem_id}", responses={404: _ERRORS[404]})
async def get_problem(
    problem_id: int, session: SessionDep, context: ContextDep, language: LanguageQuery = "de"
) -> ProblemOut:
    return await _one(session, context, problem_id, language)


# ----------------------------------------------------------------------- putting off


class SnoozeIn(BaseModel):
    until: datetime | None = None
    """Until when; at most 30 days ahead."""
    hours: Annotated[int | None, Field(ge=1, le=720)] = None
    """Or for how many hours. Neither: 24 hours."""


@router.post("/{problem_id}/snooze", responses=_ERRORS)
async def snooze(
    problem_id: int,
    session: SessionDep,
    context: ContextDep,
    user: CurrentUserDep,
    body: SnoozeIn | None = None,
    language: LanguageQuery = "de",
) -> ProblemOut:
    """Put it off: it disappears from the open ones and comes back when the time has passed,
    if the cause is still there."""
    now = utcnow()
    body = body or SnoozeIn()
    until = body.until or now + timedelta(hours=body.hours or 24)
    try:
        await store.snooze(session, problem_id, until=until, actor=user.actor, now=now)
    except ProblemError as exc:
        raise _error(exc) from exc
    await session.commit()
    return await _one(session, context, problem_id, language)


@router.post("/{problem_id}/dismiss", responses=_ERRORS)
async def dismiss(
    problem_id: int,
    session: SessionDep,
    context: ContextDep,
    user: CurrentUserDep,
    language: LanguageQuery = "de",
) -> ProblemOut:
    """Leave it: it is not shown again while this cause lasts."""
    try:
        await store.dismiss(session, problem_id, actor=user.actor, now=utcnow())
    except ProblemError as exc:
        raise _error(exc) from exc
    await session.commit()
    return await _one(session, context, problem_id, language)


@router.post("/{problem_id}/reopen", responses=_ERRORS)
async def reopen(
    problem_id: int,
    session: SessionDep,
    context: ContextDep,
    user: CurrentUserDep,
    language: LanguageQuery = "de",
) -> ProblemOut:
    """Take back putting it off or leaving it, while the cause lasts."""
    try:
        await store.reopen(session, problem_id, actor=user.actor, now=utcnow())
    except ProblemError as exc:
        raise _error(exc) from exc
    await session.commit()
    return await _one(session, context, problem_id, language)


# ------------------------------------------------------------------- what is offered


class ReleaseOut(BaseModel):
    id: str
    """For ``release_id``: valid for 30 minutes."""
    title: str
    indexer: str | None
    protocol: str
    size_bytes: int
    age_hours: float | None
    seeders: int | None
    leechers: int | None
    quality: str | None
    languages: list[str]
    custom_formats: list[str]
    custom_format_score: int
    approved: bool
    """The service would take it on its own."""
    rejections: list[str]
    """Why it would not, in its own words."""
    download_allowed: bool
    """``False``: the service refuses to load it even on request."""
    season_number: int | None
    episode_numbers: list[int]
    full_season: bool


class ReleasesOut(BaseModel):
    releases: list[ReleaseOut]
    replaces: list[str]
    """Downloads of the title in the queue that are removed and blocked before the chosen
    release is loaded. Say so before anyone chooses."""
    season: int | None
    seasons: list[int]


@router.get("/{problem_id}/releases", responses=_ERRORS)
async def releases(
    problem_id: int,
    context: ContextDep,
    season: Annotated[int | None, Query(ge=0)] = None,
) -> ReleasesOut:
    """Search the indexers now (interactive search): every hit, rejected ones too. Takes a
    while."""
    try:
        found = await get_actions(context).releases(problem_id, season=season)
    except ActionError as exc:
        raise _error(exc) from exc
    return ReleasesOut(
        releases=[
            ReleaseOut(
                id=release.id,
                title=release.title,
                indexer=release.indexer,
                protocol=release.protocol,
                size_bytes=release.size_bytes,
                age_hours=round(release.age.total_seconds() / 3600, 1) if release.age else None,
                seeders=release.seeders,
                leechers=release.leechers,
                quality=release.quality,
                languages=list(release.languages),
                custom_formats=list(release.custom_formats),
                custom_format_score=release.custom_format_score,
                approved=release.approved,
                rejections=list(release.rejections),
                download_allowed=release.download_allowed,
                season_number=release.season_number,
                episode_numbers=list(release.episode_numbers),
                full_season=release.full_season,
            )
            for release in found.releases
        ],
        replaces=list(found.replaces),
        season=found.season,
        seasons=list(found.seasons),
    )


class ReplacedFileOut(BaseModel):
    quality: str | None
    size_bytes: int


class ImportFileOut(BaseModel):
    name: str
    size_bytes: int
    quality: str | None
    target: str | None
    """What it is imported as: the film, or episodes like ``S01E02``."""
    rejections: list[str]
    """Why the service did not import it itself."""
    chosen: bool
    """Imported by "import" (the largest file per film or episode)."""
    replaces: list[ReplacedFileOut]
    """The files of the film or of its episodes that the import replaces."""


@router.get("/{problem_id}/import", responses=_ERRORS)
async def import_preview(problem_id: int, context: ContextDep) -> list[ImportFileOut]:
    """The files of the finished download, and which of them "import" takes."""
    try:
        files = await get_actions(context).import_preview(problem_id)
    except ActionError as exc:
        raise _error(exc) from exc
    return [
        ImportFileOut(
            name=file.name,
            size_bytes=file.size_bytes,
            quality=file.quality,
            target=file.target,
            rejections=list(file.rejections),
            chosen=file.chosen,
            replaces=[
                ReplacedFileOut(quality=old.quality, size_bytes=old.size_bytes)
                for old in file.replaces
            ],
        )
        for file in files
    ]


class CurrentFileOut(BaseModel):
    id: int
    """For ``file_id``."""
    name: str | None
    quality: str | None
    size_bytes: int
    episodes: list[str]
    """Every episode in the file (``S01E02``); empty for a film."""


class ReplacementOut(BaseModel):
    file: CurrentFileOut | None
    """Deleted from disk by ``replace_file``. ``None``: there is no file, only the search is
    left."""
    release: str | None
    """The release the file came from. ``None``: the service does not know it any more."""
    blocks: bool
    """The release goes on the blocklist of the service. ``False`` with a ``release``: it is on
    it already."""


@router.get("/{problem_id}/replace", responses=_ERRORS)
async def replacement(problem_id: int, context: ContextDep) -> ReplacementOut:
    """What "delete and search again" would delete and block now. Changes nothing."""
    try:
        found = await get_actions(context).replacement(problem_id)
    except ActionError as exc:
        raise _error(exc) from exc
    file = found.file
    return ReplacementOut(
        file=CurrentFileOut(
            id=file.id,
            name=file.name,
            quality=file.quality,
            size_bytes=file.size_bytes,
            episodes=list(file.episodes),
        )
        if file is not None
        else None,
        release=found.release,
        blocks=found.grab_id is not None,
    )


class SubtitleOut(BaseModel):
    id: str
    """For ``subtitle_id``: valid for 30 minutes."""
    provider: str
    language: str
    score: float
    release_names: list[str]
    uploader: str | None
    matches: list[str]
    misses: list[str]


@router.get("/{problem_id}/subtitles", responses=_ERRORS)
async def subtitles(problem_id: int, context: ContextDep) -> list[SubtitleOut]:
    """What the subtitle providers have for the film. Takes a while."""
    try:
        found = await get_actions(context).subtitles(problem_id)
    except ActionError as exc:
        raise _error(exc) from exc
    return [
        SubtitleOut(
            id=choice.id,
            provider=choice.provider,
            language=choice.language,
            score=choice.score,
            release_names=list(choice.release_names),
            uploader=choice.uploader,
            matches=list(choice.matches),
            misses=list(choice.misses),
        )
        for choice in found
    ]


# --------------------------------------------------------------------------- deciding


class ActionIn(BaseModel):
    release_id: Annotated[str | None, Field(max_length=64)] = None
    """``other_release``, ``pick_release``: an ``id`` of ``GET …/releases``."""
    subtitle_id: Annotated[str | None, Field(max_length=64)] = None
    """``pick_subtitles``: an ``id`` of ``GET …/subtitles``."""
    reason: Annotated[str | None, Field(max_length=REASON_LENGTH)] = None
    """``decline``: why, for Filmarr's history."""
    comment: Annotated[str | None, Field(max_length=COMMENT_LENGTH)] = None
    """``comment``: the answer to the report, sent to Seerr."""
    file_id: int | None = None
    """``replace_file``: ``file.id`` of ``GET …/replace``. Left out only when that named no
    file. If the title has another file by now, nothing happens (``changed``)."""


class ActionOut(BaseModel):
    ok: bool
    """``False``: carried out, but the answer is bad news (a test failed)."""
    message: str
    """What happened, in English, for the logs; the page says it in its own words."""
    problem: ProblemOut


@router.post("/{problem_id}/actions/{option}", responses=_ERRORS)
async def act(
    problem_id: int,
    option: Option,
    session: SessionDep,
    context: ContextDep,
    user: CurrentUserDep,
    body: ActionIn | None = None,
    language: LanguageQuery = "de",
) -> ActionOut:
    """Carry out one option of the intervention in the service. It stands in the history as
    ``action.*`` with the login as actor."""
    body = body or ActionIn()
    try:
        outcome = await get_actions(context).run(
            problem_id,
            option,
            actor=user.actor,
            who=user.name,
            choice=Choice(
                release_id=body.release_id,
                subtitle_id=body.subtitle_id,
                reason=(body.reason or "").strip() or None,
                comment=(body.comment or "").strip() or None,
                file_id=body.file_id,
            ),
        )
    except ActionError as exc:
        raise _error(exc) from exc
    await follow_up(context, outcome)
    session.expire_all()
    return ActionOut(
        ok=outcome.ok,
        message=outcome.message,
        problem=await _one(session, context, problem_id, language),
    )
