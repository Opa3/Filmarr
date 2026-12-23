"""The entries of the calendar and where each one stands.

Radarr names films with a release in a period (in cinemas, digital, on disc), Sonarr the
episodes airing in it. Each release of a film is an entry of its own; the episodes of a series
that air at the same moment (one episode a week, or a whole season at once) are one entry.

Where an entry stands comes from Filmarr's own rows, not from a second look at the services:

- **there**: the file is there (Radarr or Sonarr say so; for films also Filmarr's copy of Radarr)
- **loading**: the title (for series: the episode) is in the queue of Radarr or Sonarr
- **upcoming**: not out yet
- **cinema**: in cinemas, nothing to load yet
- **missing**: out (digital, on disc, aired) and nothing is there or loading
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from enum import StrEnum

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.titles.events import TITLE_ADDED, TITLE_AVAILABLE, TITLE_IMPORTED, TITLE_REMOVED
from filmarr.core.titles.queries import jellyfin_links
from filmarr.db.models.events import Event
from filmarr.db.models.titles import QueueItem, Title, TitleInstance, TitleKind, TitleStatus
from filmarr.integrations.managers.base import Episode, Movie

CHANGES = (TITLE_ADDED, TITLE_REMOVED, TITLE_IMPORTED, TITLE_AVAILABLE)
"""Events after which Radarr's and Sonarr's calendars are asked again: a title came or went, a
file arrived."""


class EntryState(StrEnum):
    UPCOMING = "upcoming"
    """Not out yet."""
    CINEMA = "cinema"
    """In cinemas: out, but there is nothing to load yet."""
    MISSING = "missing"
    """Out (digital, on disc, aired), and nothing is there or loading."""
    LOADING = "loading"
    """In the queue of Radarr or Sonarr."""
    THERE = "there"
    """The file is there."""


class ReleaseKind(StrEnum):
    """Which release of a film an entry is (Radarr knows three)."""

    CINEMA = "cinema"
    DIGITAL = "digital"
    PHYSICAL = "physical"


@dataclass(frozen=True)
class EpisodeEntry:
    season: int
    number: int
    name: str | None
    state: EntryState


@dataclass(frozen=True)
class CalendarEntry:
    key: str
    """Stays the same for the same entry across calls (for the web UI)."""
    kind: TitleKind
    at: datetime
    """Films: the day of the release at midnight UTC (Radarr knows only the day). Episodes: when
    they air."""
    day: date | None
    """Films: the day of the release. Episodes: ``None``, the day depends on the time zone."""
    release: ReleaseKind | None
    name: str
    year: int | None
    tmdb_id: int | None
    tvdb_id: int | None
    imdb_id: str | None
    title_id: int | None
    """The title in Filmarr, if the sync knows it."""
    title_status: TitleStatus | None
    season: int | None
    episodes: tuple[EpisodeEntry, ...]
    state: EntryState
    progress: float | None
    """0.0 to 1.0 while it loads (the title's progress)."""
    problem: str | None
    """Why the download is stuck, while it loads (the title's problem, ``import_blocked`` ...)."""
    jellyfin_url: str | None

    @property
    def there(self) -> int:
        """Episodes whose file is there."""
        return sum(1 for episode in self.episodes if episode.state is EntryState.THERE)


async def change_stamp(session: AsyncSession) -> int:
    """A number that grows whenever the sync notices a change the calendars of Radarr and
    Sonarr show (``CHANGES``): the reader asks again after it."""
    newest = await session.scalar(select(func.max(Event.id)).where(Event.event_type.in_(CHANGES)))
    return newest or 0


@dataclass(frozen=True)
class _Known:
    """What Filmarr holds about the titles in the calendar."""

    movies: dict[int, Title]
    """By TMDB ID."""
    series_tvdb: dict[int, Title]
    series_tmdb: dict[int, Title]
    films_there: set[int]
    """Title IDs of films whose file Radarr has, as the sync saw it last."""
    loading_films: set[int]
    loading_episodes: set[tuple[int, int, int]]
    """``(title_id, season, episode)``."""
    links: dict[int, str]

    def series(self, episode: Episode) -> Title | None:
        series = episode.series
        if series is None:
            return None
        if series.tvdb_id is not None and series.tvdb_id in self.series_tvdb:
            return self.series_tvdb[series.tvdb_id]
        if series.tmdb_id is not None:
            return self.series_tmdb.get(series.tmdb_id)
        return None


async def _known(
    session: AsyncSession, movies: Sequence[Movie], episodes: Sequence[Episode]
) -> _Known:
    movie_ids = {movie.tmdb_id for movie in movies if movie.tmdb_id is not None}
    shows = [episode.series for episode in episodes if episode.series is not None]
    tvdb_ids = {show.tvdb_id for show in shows if show.tvdb_id is not None}
    tmdb_ids = {show.tmdb_id for show in shows if show.tmdb_id is not None}
    titles: list[Title] = []
    if movie_ids:
        titles += (
            await session.scalars(
                select(Title).where(
                    Title.kind == TitleKind.MOVIE, Title.tmdb_id.in_(list(movie_ids))
                )
            )
        ).all()
    if tvdb_ids or tmdb_ids:
        titles += (
            await session.scalars(
                select(Title).where(
                    Title.kind == TitleKind.SERIES,
                    or_(Title.tvdb_id.in_(list(tvdb_ids)), Title.tmdb_id.in_(list(tmdb_ids))),
                )
            )
        ).all()
    ids = {title.id for title in titles}
    films_there: set[int] = set()
    loading_films: set[int] = set()
    loading_episodes: set[tuple[int, int, int]] = set()
    if ids:
        films_there = set(
            (
                await session.scalars(
                    select(TitleInstance.title_id).where(
                        TitleInstance.title_id.in_(list(ids)), TitleInstance.has_file.is_(True)
                    )
                )
            ).all()
        )
        queued = await session.execute(
            select(QueueItem.title_id, QueueItem.season_number, QueueItem.episode_number).where(
                QueueItem.title_id.in_(list(ids))
            )
        )
        for title_id, season, number in queued:
            if title_id is None:
                continue
            loading_films.add(title_id)
            if season is not None and number is not None:
                loading_episodes.add((title_id, season, number))
    by_kind: dict[TitleKind, list[Title]] = defaultdict(list)
    for title in titles:
        by_kind[title.kind].append(title)
    return _Known(
        movies={
            title.tmdb_id: title for title in by_kind[TitleKind.MOVIE] if title.tmdb_id is not None
        },
        series_tvdb={
            title.tvdb_id: title for title in by_kind[TitleKind.SERIES] if title.tvdb_id is not None
        },
        series_tmdb={
            title.tmdb_id: title for title in by_kind[TitleKind.SERIES] if title.tmdb_id is not None
        },
        films_there=films_there,
        loading_films=loading_films,
        loading_episodes=loading_episodes,
        links=await jellyfin_links(session, ids),
    )


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=UTC)


def _film_entries(
    movies: Iterable[Movie], known: _Known, start: datetime, end: datetime, now: datetime
) -> list[CalendarEntry]:
    found: list[CalendarEntry] = []
    for movie in movies:
        title = known.movies.get(movie.tmdb_id) if movie.tmdb_id is not None else None
        title_id = title.id if title is not None else None
        there = movie.has_file or (title_id is not None and title_id in known.films_there)
        loading = title_id is not None and title_id in known.loading_films
        # Out to buy or stream by now, on any of the two: the cinema date is history then.
        out = any(
            later is not None and later.astimezone(UTC).date() <= now.astimezone(UTC).date()
            for later in (movie.digital_release, movie.physical_release)
        )
        for release, when in (
            (ReleaseKind.CINEMA, movie.in_cinemas),
            (ReleaseKind.DIGITAL, movie.digital_release),
            (ReleaseKind.PHYSICAL, movie.physical_release),
        ):
            if when is None:
                continue
            day = when.astimezone(UTC).date()
            if not start.astimezone(UTC).date() <= day <= end.astimezone(UTC).date():
                continue
            if there:
                state = EntryState.THERE
            elif loading:
                state = EntryState.LOADING
            elif day > now.astimezone(UTC).date():
                state = EntryState.UPCOMING
            elif release is ReleaseKind.CINEMA and not out:
                state = EntryState.CINEMA
            else:
                state = EntryState.MISSING
            found.append(
                CalendarEntry(
                    key=f"movie:{movie.id or movie.tmdb_id}:{release.value}",
                    kind=TitleKind.MOVIE,
                    at=_midnight(day),
                    day=day,
                    release=release,
                    name=movie.title,
                    year=movie.year,
                    tmdb_id=movie.tmdb_id,
                    tvdb_id=None,
                    imdb_id=movie.imdb_id,
                    title_id=title_id,
                    title_status=title.status if title is not None else None,
                    season=None,
                    episodes=(),
                    state=state,
                    progress=title.progress if title is not None and loading else None,
                    problem=title.problem if title is not None and loading else None,
                    jellyfin_url=known.links.get(title_id) if title_id is not None else None,
                )
            )
    return found


def _episode_state(
    episode: Episode, title_id: int | None, known: _Known, now: datetime
) -> EntryState:
    if episode.has_file:
        return EntryState.THERE
    if (
        title_id is not None
        and (title_id, episode.season_number, episode.episode_number) in known.loading_episodes
    ):
        return EntryState.LOADING
    if episode.air_date_utc is not None and episode.air_date_utc > now:
        return EntryState.UPCOMING
    return EntryState.MISSING


def _together(states: Collection[EntryState]) -> EntryState:
    """Where episodes that air together stand as one entry: there when all are, else loading
    when one loads, missing when one is out and missing, else upcoming."""
    if all(state is EntryState.THERE for state in states):
        return EntryState.THERE
    for state in (EntryState.LOADING, EntryState.MISSING):
        if state in states:
            return state
    return EntryState.UPCOMING


def _episode_entries(
    episodes: Iterable[Episode], known: _Known, start: datetime, end: datetime, now: datetime
) -> list[CalendarEntry]:
    grouped: dict[tuple[int, int, datetime], list[Episode]] = defaultdict(list)
    for episode in episodes:
        aired = episode.air_date_utc
        if aired is None or not start <= aired < end:
            continue
        grouped[(episode.series_id, episode.season_number, aired)].append(episode)
    found: list[CalendarEntry] = []
    for (series_id, season, aired), group in grouped.items():
        group.sort(key=lambda episode: episode.episode_number)
        series = group[0].series
        title = known.series(group[0])
        title_id = title.id if title is not None else None
        parts = tuple(
            EpisodeEntry(
                season=episode.season_number,
                number=episode.episode_number,
                name=episode.title,
                state=_episode_state(episode, title_id, known, now),
            )
            for episode in group
        )
        state = _together([part.state for part in parts])
        found.append(
            CalendarEntry(
                key=f"series:{series_id}:{season}:{aired.isoformat()}",
                kind=TitleKind.SERIES,
                at=aired,
                day=None,
                release=None,
                name=series.title if series is not None else (title.name if title else "?"),
                year=series.year if series is not None else None,
                tmdb_id=series.tmdb_id if series is not None else None,
                tvdb_id=series.tvdb_id if series is not None else None,
                imdb_id=series.imdb_id if series is not None else None,
                title_id=title_id,
                title_status=title.status if title is not None else None,
                season=season,
                episodes=parts,
                state=state,
                progress=title.progress
                if title is not None and state is EntryState.LOADING
                else None,
                problem=title.problem
                if title is not None and state is EntryState.LOADING
                else None,
                jellyfin_url=known.links.get(title_id) if title_id is not None else None,
            )
        )
    return found


async def calendar_entries(
    session: AsyncSession,
    *,
    movies: Sequence[Movie] = (),
    episodes: Sequence[Episode] = (),
    start: datetime,
    end: datetime,
    now: datetime,
) -> list[CalendarEntry]:
    """The entries of the period from ``start`` up to ``end``, earliest first."""
    known = await _known(session, movies, episodes)
    entries = _film_entries(movies, known, start, end, now) + _episode_entries(
        episodes, known, start, end, now
    )
    entries.sort(key=lambda entry: (entry.at, entry.name.casefold(), entry.season or 0))
    return entries
