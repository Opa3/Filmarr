"""Converting big files down (``docs/verkleinern.md``): the settings are the section
``transcoding``; here is where things stand, which files are waiting, and the choices for a
title.

* ``GET /transcoding`` the state, what runs, how many files wait and how much room was gained.
* ``GET /transcoding/stats`` what was gained: films and episodes, week by week, the biggest ones.
* ``GET /transcoding/items`` the files, page by page: ``open``, ``done`` or ``left``.
* ``POST /transcoding/scan`` reads the files of Radarr and Sonarr again now.
* ``POST /transcoding/items/{id}/convert`` converts one file now.
* ``GET /transcoding/titles/{id}`` the files of one film or series,
  ``POST .../convert`` converts them now, ``PUT`` / ``DELETE .../exclusion`` never / again.

A file asked for with ``convert`` ignores the night window and the seed time of its torrent; it
still waits while someone watches.
"""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.api.v1.stats import PeriodQuery, ZoneQuery
from filmarr.connections import get_connections
from filmarr.core.settings.sections.transcoding import TranscodingSettings
from filmarr.core.stats.periods import Period
from filmarr.core.stats.savings import Largest, Tally, savings_numbers
from filmarr.core.transcoding import queries
from filmarr.core.transcoding.rules import limits
from filmarr.db.base import utcnow
from filmarr.db.models.titles import Title, TitleKind
from filmarr.db.models.transcoding import TranscodeState
from filmarr.integrations.base import IntegrationError, ServiceKind
from filmarr.jobs.handlers.transcoding import get_converter

router = APIRouter(prefix="/transcoding", tags=["transcoding"])


class ItemOut(BaseModel):
    id: int
    title_id: int | None
    kind: TitleKind
    name: str
    label: str
    """Episodes: ``S01E02``."""
    state: TranscodeState
    reason: str | None
    """A code: why it waits (``streaming``, ``seeding``, ``queued``, ``manager``, ``held``),
    was left (``small_enough``, ``dolby_vision``, ``no_video``, ``bigger``) or failed
    (``not_found``, ``duration``, ...)."""
    detail: str | None
    """A service's own words."""
    size_bytes: int
    size_after: int | None
    width: int
    height: int
    progress: float | None
    """0 to 100 while converting."""
    eta: str | None
    encoder: str | None
    seed_until: datetime | None
    requested: bool
    finished_at: datetime | None
    excluded: bool


class OverviewOut(BaseModel):
    enabled: bool
    tdarr: bool
    """A Tdarr connection is set up and on."""
    automatic_new: bool
    automatic_existing: bool
    target_resolution: int
    large_gb_per_hour: int
    """Files at the target are converted too from this many GB an hour, 0: none."""
    waiting: str | None
    """Why nothing is converted: ``no_tdarr``, ``unreachable``, ``credentials``,
    ``streaming``, ``jellyfin`` (cannot say who watches), ``window``, ``seeding``,
    ``no_qbittorrent``, ``auto_accept``, ``tdarr_paused``, ``manual`` (no automatic is on),
    ``nothing``."""
    detail: str | None
    checked_at: datetime | None
    discovered_at: datetime | None
    active: list[ItemOut]
    counts: dict[str, int]
    """By state, without the excluded titles."""
    excluded: int
    open_bytes: int
    saved_bytes: int


class PageOut(BaseModel):
    items: list[ItemOut]
    total: int
    page: int
    page_size: int


class SavedTallyOut(BaseModel):
    files: int
    before_bytes: int
    after_bytes: int
    seconds: float
    """Converting time of the ``timed`` files it is known for."""
    timed: int


class SavedBucketOut(BaseModel):
    start: date
    """First day of the day, week (Monday) or month."""
    files: int
    films: int
    """Bytes saved."""
    episodes: int


class SavedFileOut(BaseModel):
    title_id: int | None
    kind: TitleKind
    name: str
    label: str
    before_bytes: int
    after_bytes: int


class SavingsOut(BaseModel):
    period: Period
    zone: str
    films: SavedTallyOut
    episodes: SavedTallyOut
    earlier_films: int
    """Bytes saved on films before the first bucket."""
    earlier_episodes: int
    buckets: list[SavedBucketOut]
    largest: list[SavedFileOut]
    """The five files that gained the most."""
    speed: float | None
    """Playing time over converting time: 4 means four times as fast as watching."""
    gpu_files: int
    """Converted with the graphics unit (Quick Sync, VA-API, NVENC)."""
    cpu_files: int
    open_files: int
    open_bytes: int
    expected_bytes: int | None
    """What the open files may gain if they shrink like the others did (from 3 files on)."""
    since: datetime | None


class TitleOut(BaseModel):
    enabled: bool
    excluded: bool
    items: list[ItemOut]


class Failure(BaseModel):
    code: str
    """``disabled`` (converting is off), ``unreachable`` (a service cannot be asked)."""
    message: str
    """English, for the logs."""


class _Error(BaseModel):
    detail: Failure


_ERRORS: dict[int | str, dict[str, Any]] = {
    409: {"model": _Error, "description": "Converting is switched off (`disabled`)."},
    502: {"model": _Error, "description": "Radarr or Sonarr cannot be asked."},
}


def _item(item: queries.Item) -> ItemOut:
    row = item.row
    return ItemOut(
        id=row.id,
        title_id=row.title_id,
        kind=row.kind,
        name=row.name,
        label=row.label,
        state=row.state,
        reason=row.reason,
        detail=row.detail,
        size_bytes=row.size_bytes,
        size_after=row.size_after,
        width=row.width,
        height=row.height,
        progress=row.progress,
        eta=row.eta,
        encoder=row.encoder,
        seed_until=row.seed_until,
        requested=row.requested_at is not None,
        finished_at=row.finished_at,
        excluded=item.excluded,
    )


def _enabled(context: ContextDep) -> TranscodingSettings:
    settings = context.settings_store.get(TranscodingSettings)
    if not settings.enabled:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "disabled", "message": "converting is switched off"},
        )
    return settings


@router.get("")
async def get_overview(context: ContextDep, session: SessionDep) -> OverviewOut:
    settings = context.settings_store.get(TranscodingSettings)
    found = await queries.overview(session)
    tdarr = await get_connections(context).config(ServiceKind.TDARR) is not None
    current = found.status
    return OverviewOut(
        enabled=settings.enabled,
        tdarr=tdarr,
        automatic_new=settings.automatic_new,
        automatic_existing=settings.automatic_existing,
        target_resolution=settings.target_resolution,
        large_gb_per_hour=limits(settings).large,
        waiting=current.waiting if current and settings.enabled else None,
        detail=current.detail if current and settings.enabled else None,
        checked_at=current.checked_at if current else None,
        discovered_at=current.discovered_at if current else None,
        active=[_item(item) for item in found.active],
        counts={state.value: number for state, number in found.counts.items()},
        excluded=found.excluded,
        open_bytes=found.open_bytes,
        saved_bytes=found.saved_bytes,
    )


def _tally(tally: Tally) -> SavedTallyOut:
    return SavedTallyOut(
        files=tally.files,
        before_bytes=tally.before_bytes,
        after_bytes=tally.after_bytes,
        seconds=tally.seconds,
        timed=tally.timed,
    )


def _saved_file(entry: Largest) -> SavedFileOut:
    return SavedFileOut(
        title_id=entry.title_id,
        kind=entry.kind,
        name=entry.name,
        label=entry.label,
        before_bytes=entry.before_bytes,
        after_bytes=entry.after_bytes,
    )


@router.get("/stats")
async def get_stats(
    session: SessionDep, period: PeriodQuery = Period.WEEKS, zone: ZoneQuery = "UTC"
) -> SavingsOut:
    """How much room converting has gained, per day, week or month."""
    try:
        calendar = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown time zone") from error
    numbers = await savings_numbers(session, period=period, zone=calendar, now=utcnow())
    return SavingsOut(
        period=numbers.period,
        zone=zone,
        films=_tally(numbers.films),
        episodes=_tally(numbers.episodes),
        earlier_films=numbers.earlier_films,
        earlier_episodes=numbers.earlier_episodes,
        buckets=[
            SavedBucketOut(
                start=bucket.start,
                files=bucket.files,
                films=bucket.films,
                episodes=bucket.episodes,
            )
            for bucket in numbers.buckets
        ],
        largest=[_saved_file(entry) for entry in numbers.largest],
        speed=numbers.speed,
        gpu_files=numbers.gpu_files,
        cpu_files=numbers.cpu_files,
        open_files=numbers.open_files,
        open_bytes=numbers.open_bytes,
        expected_bytes=numbers.expected_bytes,
        since=numbers.since,
    )


@router.get("/items")
async def list_items(
    session: SessionDep,
    group: queries.Group = queries.Group.OPEN,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> PageOut:
    items, total = await queries.page(session, group, number=page, size=page_size)
    return PageOut(
        items=[_item(item) for item in items], total=total, page=page, page_size=page_size
    )


@router.post("/scan", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
async def scan(context: ContextDep) -> None:
    """Read the files of Radarr and Sonarr again now."""
    _enabled(context)
    await get_converter(context).discover_now()


@router.post("/items/{item_id}/convert", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
async def convert_item(
    item_id: int, context: ContextDep, session: SessionDep, user: CurrentUserDep
) -> None:
    """Convert this file as soon as nobody watches."""
    _enabled(context)
    if not await queries.ask(session, [item_id], utcnow(), actor=user.actor):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no file to convert")
    await session.commit()


async def _title(context: ContextDep, session: SessionDep, title_id: int) -> TitleOut:
    items, excluded = await queries.of_title(session, title_id)
    return TitleOut(
        enabled=context.settings_store.get(TranscodingSettings).enabled,
        excluded=excluded,
        items=[_item(item) for item in items],
    )


async def _require_title(session: SessionDep, title_id: int) -> None:
    if await session.get(Title, title_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such title")


@router.get("/titles/{title_id}")
async def get_title(title_id: int, context: ContextDep, session: SessionDep) -> TitleOut:
    await _require_title(session, title_id)
    return await _title(context, session, title_id)


@router.post("/titles/{title_id}/convert", responses=_ERRORS)
async def convert_title(
    title_id: int, context: ContextDep, session: SessionDep, user: CurrentUserDep
) -> TitleOut:
    """Convert every file of this title that is found for it, as soon as nobody watches.
    Ends an exclusion."""
    _enabled(context)
    await _require_title(session, title_id)
    try:
        await get_converter(context).discover_title(title_id)
    except (IntegrationError, LookupError) as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, {"code": "unreachable", "message": str(exc)}
        ) from exc
    await queries.include(session, title_id)
    items, _ = await queries.of_title(session, title_id)
    await queries.ask(session, [item.row.id for item in items], utcnow(), actor=user.actor)
    await session.commit()
    return await _title(context, session, title_id)


@router.put("/titles/{title_id}/exclusion")
async def exclude_title(title_id: int, context: ContextDep, session: SessionDep) -> TitleOut:
    """Never convert this title. A running conversion of it stops within a minute."""
    await _require_title(session, title_id)
    await queries.exclude(session, title_id, utcnow())
    await session.commit()
    return await _title(context, session, title_id)


@router.delete("/titles/{title_id}/exclusion")
async def include_title(title_id: int, context: ContextDep, session: SessionDep) -> TitleOut:
    await _require_title(session, title_id)
    await queries.include(session, title_id)
    await session.commit()
    return await _title(context, session, title_id)
