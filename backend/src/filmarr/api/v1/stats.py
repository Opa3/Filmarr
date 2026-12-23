"""The statistics page (FP-19): the library of Radarr and Sonarr, what was loaded when, the
requests in Seerr and what was watched in Jellyfin.

Read only, from Filmarr's own rows; only the size of the disks comes from what Radarr and Sonarr
said last (``core/system/readings.py``). Who watched what is private: like every route under
``/api``, these answer admins only, and they give numbers of accounts, never their names. See
``docs/statistik.md``.
"""

from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, SessionDep, SettingsStoreDep
from filmarr.core.playback.watcher import watched_outdated
from filmarr.core.settings.sections.playback import PlaybackSettings
from filmarr.core.stats.downloads import Protocol, Tally, download_numbers
from filmarr.core.stats.library import library_stock
from filmarr.core.stats.periods import Period
from filmarr.core.stats.requests import request_numbers
from filmarr.core.stats.watching import Watched, watching_numbers
from filmarr.core.system.readings import get_readings, library_capacity
from filmarr.db.base import utcnow
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.base import ServiceKind

router = APIRouter(prefix="/stats", tags=["stats"])

_MANAGER = {TitleKind.MOVIE: ServiceKind.RADARR, TitleKind.SERIES: ServiceKind.SONARR}


class GroupOut(BaseModel):
    name: str | None
    """The quality of the files (films) or the quality profile (series); ``None``: unnamed."""
    titles: int
    size_bytes: int


class KindStockOut(BaseModel):
    kind: TitleKind
    titles: int
    """Films in Radarr or series in Sonarr, without removed ones."""
    with_files: int
    """Films whose file is there, series with at least one episode file."""
    episode_files: int
    """Series: episode files. Films: 0."""
    size_bytes: int
    disk_bytes: int | None
    """Size of the disks with Radarr's or Sonarr's root folders, so ``size_bytes`` can be told as
    a share of it; ``None``: not known (yet)."""
    groups: list[GroupOut]
    """Titles with files: films by the quality of their file, series by quality profile."""


class LibraryStatsOut(BaseModel):
    kinds: list[KindStockOut]
    disk_bytes: int | None
    """The disks of both kinds, one they share counted once."""


class TallyOut(BaseModel):
    count: int
    size_bytes: int


class BucketOut(BaseModel):
    start: date
    """First day of the day, week (Monday) or month."""
    grabbed: dict[Protocol, TallyOut]
    """Downloads started, by ``usenet``, ``torrent`` and ``unknown``."""
    imported: int
    failed: int


class DownloadStatsOut(BaseModel):
    period: Period
    zone: str
    start: datetime
    end: datetime
    buckets: list[BucketOut]
    grabbed: dict[Protocol, TallyOut]
    imported: int
    failed: int
    since: datetime | None
    """The oldest download in Filmarr's history: the numbers count from there."""


class PersonOut(BaseModel):
    name: str | None
    """The person the Seerr account belongs to, else Seerr's name; ``None``: Seerr named
    nobody."""
    requests: int
    available: int
    declined: int
    median_seconds: int | None


class SlowestOut(BaseModel):
    title_id: int
    name: str
    seconds: int


class RequestStatsOut(BaseModel):
    period: Period
    zone: str
    start: datetime
    end: datetime
    requests: int
    """Made in the span."""
    available: int
    pending: int
    """Waiting for a decision."""
    underway: int
    """Approved, not in Jellyfin yet."""
    declined: int
    measured: int
    """Available requests with a known duration."""
    median_seconds: int | None
    """From the request until it was in Jellyfin."""
    slowest: SlowestOut | None
    spread: list[int]
    """Requests per band of duration: under 1 hour, 6 hours, 1 day, 3 days, 7 days, more."""
    people: list[PersonOut]
    since: datetime | None
    """Durations are known from here (Filmarr's first sync)."""


class WatchedOut(BaseModel):
    title_id: int
    name: str
    year: int | None
    plays: int
    people: int
    """Accounts, never their names."""
    last_at: datetime


class UnwatchedOut(BaseModel):
    title_id: int
    kind: TitleKind
    name: str
    year: int | None
    there_since: datetime | None


class WatchStatsOut(BaseModel):
    period: Period
    zone: str
    start: datetime
    end: datetime
    movie_plays: int
    episode_plays: int
    accounts: int
    completed: int
    movies: list[WatchedOut]
    series: list[WatchedOut]
    in_library: dict[TitleKind, int]
    never: dict[TitleKind, int]
    """Not bound to the span: in Jellyfin and never watched by anybody."""
    never_longest: list[UnwatchedOut]
    since: datetime | None
    """The oldest playback in Filmarr's history."""
    outdated: Literal["off", "stale"] | None
    """Why the playbacks here may be missing: they are not written down (``off``), or what the
    accounts have watched was not read for two days (``stale``)."""
    watched_read_at: datetime | None


PeriodQuery = Annotated[Period, Query(description="Per day (30), week (12) or month (12).")]
ZoneQuery = Annotated[str, Query(alias="tz", description="IANA time zone the days are counted in.")]


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown time zone") from error


def _tallies(tallies: dict[Protocol, Tally]) -> dict[Protocol, TallyOut]:
    return {
        protocol: TallyOut(count=tally.count, size_bytes=tally.size_bytes)
        for protocol, tally in tallies.items()
    }


@router.get("/library")
async def get_library_stats(context: ContextDep, session: SessionDep) -> LibraryStatsOut:
    """Films and series in Radarr and Sonarr: how many, how many with files, how large, by
    quality. The size of their disks comes from the readings of the job ``problems.services``;
    no service is asked here."""
    stock = await library_stock(session)
    readings = get_readings(context).latest
    disks = {
        kind.kind: _fitting(library_capacity(readings, [_MANAGER[kind.kind]]), kind.size_bytes)
        for kind in stock
    }
    # A share of the disks of only one kind would be too large.
    known = all(disks[kind.kind] is not None for kind in stock if kind.size_bytes)
    together = library_capacity(readings, list(_MANAGER.values())) if known else None
    return LibraryStatsOut(
        kinds=[
            KindStockOut(
                kind=kind.kind,
                titles=kind.titles,
                with_files=kind.with_files,
                episode_files=kind.episode_files,
                size_bytes=kind.size_bytes,
                disk_bytes=disks[kind.kind],
                groups=[
                    GroupOut(name=group.name, titles=group.titles, size_bytes=group.size_bytes)
                    for group in kind.groups
                ],
            )
            for kind in stock
        ],
        disk_bytes=_fitting(together, sum(kind.size_bytes for kind in stock)),
    )


def _fitting(disk_bytes: int | None, size_bytes: int) -> int | None:
    """A disk smaller than what is said to lie on it is not the right one."""
    return disk_bytes if disk_bytes is not None and disk_bytes >= size_bytes else None


@router.get("/downloads")
async def get_download_stats(
    session: SessionDep, period: PeriodQuery = Period.WEEKS, zone: ZoneQuery = "UTC"
) -> DownloadStatsOut:
    """Downloads started, by Usenet and Torrent, with imports and failures, per day, week or
    month, from Filmarr's history."""
    numbers = await download_numbers(session, period=period, zone=_zone(zone), now=utcnow())
    return DownloadStatsOut(
        period=numbers.period,
        zone=zone,
        start=numbers.start,
        end=numbers.end,
        buckets=[
            BucketOut(
                start=bucket.start,
                grabbed=_tallies(bucket.grabbed),
                imported=bucket.imported,
                failed=bucket.failed,
            )
            for bucket in numbers.buckets
        ],
        grabbed=_tallies(numbers.grabbed),
        imported=numbers.imported,
        failed=numbers.failed,
        since=numbers.since,
    )


@router.get("/requests")
async def get_request_stats(
    session: SessionDep, period: PeriodQuery = Period.WEEKS, zone: ZoneQuery = "UTC"
) -> RequestStatsOut:
    """Requests in Seerr made in the span, per person, and how long they took until they were
    in Jellyfin."""
    numbers = await request_numbers(session, period=period, zone=_zone(zone), now=utcnow())
    return RequestStatsOut(
        period=numbers.period,
        zone=zone,
        start=numbers.start,
        end=numbers.end,
        requests=numbers.requests,
        available=numbers.available,
        pending=numbers.pending,
        underway=numbers.underway,
        declined=numbers.declined,
        measured=numbers.measured,
        median_seconds=numbers.median_seconds,
        slowest=(
            SlowestOut(
                title_id=numbers.slowest.title_id,
                name=numbers.slowest.name,
                seconds=numbers.slowest.seconds,
            )
            if numbers.slowest
            else None
        ),
        spread=numbers.spread,
        people=[
            PersonOut(
                name=person.name,
                requests=person.requests,
                available=person.available,
                declined=person.declined,
                median_seconds=person.median_seconds,
            )
            for person in numbers.people
        ],
        since=numbers.since,
    )


@router.get("/watching")
async def get_watch_stats(
    session: SessionDep,
    store: SettingsStoreDep,
    period: PeriodQuery = Period.WEEKS,
    zone: ZoneQuery = "UTC",
) -> WatchStatsOut:
    """Playbacks in Jellyfin in the span, the most watched films and series, and what nobody
    ever watched."""
    now = utcnow()
    numbers = await watching_numbers(session, period=period, zone=_zone(zone), now=now)
    outdated, read_at = await watched_outdated(
        session, enabled=store.get(PlaybackSettings).enabled, now=now
    )

    def watched(entries: list[Watched]) -> list[WatchedOut]:
        return [
            WatchedOut(
                title_id=entry.title_id,
                name=entry.name,
                year=entry.year,
                plays=entry.plays,
                people=entry.people,
                last_at=entry.last_at,
            )
            for entry in entries
        ]

    return WatchStatsOut(
        period=numbers.period,
        zone=zone,
        start=numbers.start,
        end=numbers.end,
        movie_plays=numbers.movie_plays,
        episode_plays=numbers.episode_plays,
        accounts=numbers.accounts,
        completed=numbers.completed,
        movies=watched(numbers.movies),
        series=watched(numbers.series),
        in_library=numbers.in_library,
        never=numbers.never,
        never_longest=[
            UnwatchedOut(
                title_id=entry.title_id,
                kind=entry.kind,
                name=entry.name,
                year=entry.year,
                there_since=entry.there_since,
            )
            for entry in numbers.never_longest
        ],
        since=numbers.since,
        outdated=outdated,
        watched_read_at=read_at,
    )
