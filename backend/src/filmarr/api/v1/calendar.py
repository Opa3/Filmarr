"""The calendar (FP-17.1): what comes out when, and whether it loads or is there already.

Radarr and Sonarr are asked for their calendars (with a short cache, ``core/calendar/read.py``),
everything else comes from Filmarr's own rows. See ``docs/kalender.md``.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, SessionDep
from filmarr.connections import get_connections
from filmarr.core.calendar.entries import (
    CalendarEntry,
    EntryState,
    ReleaseKind,
    calendar_entries,
    change_stamp,
)
from filmarr.core.calendar.read import Answer, get_calendar_reader
from filmarr.db.base import utcnow
from filmarr.db.models.titles import TitleKind, TitleStatus
from filmarr.integrations.managers.base import Episode, Movie

router = APIRouter(prefix="/calendar", tags=["calendar"])

MAX_DAYS = 93
"""The longest period one call may ask for (a month view with the weeks around it fits)."""


class CalendarEpisodeOut(BaseModel):
    season: int
    number: int
    name: str | None
    state: EntryState


class CalendarEntryOut(BaseModel):
    key: str
    kind: TitleKind
    date: date | None
    """Films: the day of the release (Radarr knows only the day)."""
    airs_at: datetime | None
    """Episodes: when they air. The web UI puts them on the day of its own time zone."""
    release: ReleaseKind | None
    """Films: ``cinema``, ``digital`` or ``physical``."""
    name: str
    year: int | None
    tmdb_id: int | None
    tvdb_id: int | None
    imdb_id: str | None
    title_id: int | None
    """The title in Filmarr (link, poster), if the sync knows it."""
    title_status: TitleStatus | None
    season: int | None
    episodes: list[CalendarEpisodeOut]
    """Series: the episodes airing at this moment, mostly one."""
    state: EntryState
    """``upcoming``, ``cinema``, ``missing``, ``loading`` or ``there``. For several episodes:
    ``there`` when all are there, ``loading`` when one loads, ``upcoming`` when none is out."""
    progress: float | None
    """0.0 to 1.0 while it loads."""
    problem: str | None
    """While it loads: why the download is stuck (``import_blocked`` ...), as on the title."""
    jellyfin_url: str | None
    poster: str | None
    """Address of the poster in Filmarr, for titles the sync knows."""


class CalendarServiceOut(BaseModel):
    """How the asking of Radarr or Sonarr went."""

    kind: Literal["radarr", "sonarr"]
    connected: bool
    """``False``: no active connection of this kind."""
    error: str | None
    asked_at: datetime | None
    """When the service was asked; the answer is used again for a while."""


class CalendarOut(BaseModel):
    start: datetime
    end: datetime
    entries: list[CalendarEntryOut]
    services: list[CalendarServiceOut]


def _entry_out(entry: CalendarEntry) -> CalendarEntryOut:
    return CalendarEntryOut(
        key=entry.key,
        kind=entry.kind,
        date=entry.day,
        airs_at=entry.at if entry.kind is TitleKind.SERIES else None,
        release=entry.release,
        name=entry.name,
        year=entry.year,
        tmdb_id=entry.tmdb_id,
        tvdb_id=entry.tvdb_id,
        imdb_id=entry.imdb_id,
        title_id=entry.title_id,
        title_status=entry.title_status,
        season=entry.season,
        episodes=[
            CalendarEpisodeOut(
                season=episode.season,
                number=episode.number,
                name=episode.name,
                state=episode.state,
            )
            for episode in entry.episodes
        ],
        state=entry.state,
        progress=entry.progress,
        problem=entry.problem,
        jellyfin_url=entry.jellyfin_url,
        poster=f"/api/v1/titles/{entry.title_id}/poster" if entry.title_id is not None else None,
    )


def _service_out(answer: Answer[Movie] | Answer[Episode]) -> CalendarServiceOut:
    return CalendarServiceOut(
        kind="radarr" if answer.kind.value == "radarr" else "sonarr",
        connected=answer.connected,
        error=answer.error,
        asked_at=answer.asked_at,
    )


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


@router.get("")
async def get_calendar(
    session: SessionDep,
    context: ContextDep,
    start: Annotated[datetime, Query(description="Beginning of the period (with time zone).")],
    end: Annotated[datetime, Query(description="End of the period, not included.")],
    kind: Annotated[TitleKind | None, Query(description="Only films or only series.")] = None,
) -> CalendarOut:
    """What Radarr and Sonarr expect in the period, and where each entry stands. Radarr and
    Sonarr answer from a short cache; a service that is down is named in ``services``."""
    start, end = _aware(start), _aware(end)
    if end <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "end must be after start")
    if end - start > timedelta(days=MAX_DAYS):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"at most {MAX_DAYS} days at once"
        )
    stamp = await change_stamp(session)
    # No database connection is held while Radarr and Sonarr answer.
    await session.close()
    reader = get_calendar_reader(context)
    managers = get_connections(context)
    answers: list[Answer[Movie] | Answer[Episode]] = []
    movies: Answer[Movie] | None = None
    episodes: Answer[Episode] | None = None
    if kind is not TitleKind.SERIES:
        movies = await reader.movies(managers, start, end, stamp=stamp)
        answers.append(movies)
    if kind is not TitleKind.MOVIE:
        episodes = await reader.episodes(managers, start, end, stamp=stamp)
        answers.append(episodes)
    entries = await calendar_entries(
        session,
        movies=movies.items if movies is not None else (),
        episodes=episodes.items if episodes is not None else (),
        start=start,
        end=end,
        now=utcnow(),
    )
    return CalendarOut(
        start=start,
        end=end,
        entries=[_entry_out(entry) for entry in entries],
        services=[_service_out(answer) for answer in answers],
    )
