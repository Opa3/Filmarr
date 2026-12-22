"""What was watched in Jellyfin, and what nobody ever watched (from ``core/playback``).

The playbacks are Filmarr's own history (``playbacks``): a playback counts in the span it began
in, an episode for its series. Only films and episodes count.

"Never watched" is not bound to the span: a title in Jellyfin that nobody ever started, neither
in Filmarr's history nor in what Jellyfin keeps per account (``last_watched``). How long it is
there is the earliest Filmarr knows: when Jellyfin added a film, for a series the newest episode,
or when Filmarr first saw the entry.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.playback.queries import last_watched, plays_per_title
from filmarr.core.stats.periods import Period, span
from filmarr.core.titles.events import display_name
from filmarr.db.models.playback import Playback
from filmarr.db.models.titles import LibraryItem, Title, TitleKind, TitleStatus

LIMIT = 8
"""Titles per list."""


@dataclass(frozen=True)
class Watched:
    title_id: int
    name: str
    year: int | None
    plays: int
    people: int
    """Accounts that watched it in the span."""
    last_at: datetime


@dataclass(frozen=True)
class Unwatched:
    title_id: int
    kind: TitleKind
    name: str
    year: int | None
    there_since: datetime | None


@dataclass(frozen=True)
class Watching:
    period: Period
    start: datetime
    end: datetime
    movie_plays: int
    episode_plays: int
    accounts: int
    """Accounts with at least one playback in the span."""
    completed: int
    """Playbacks watched to the end."""
    movies: list[Watched]
    """Most played first."""
    series: list[Watched]
    in_library: dict[TitleKind, int]
    """Titles in Jellyfin, by kind."""
    never: dict[TitleKind, int]
    """Of those, never watched by anybody."""
    never_longest: list[Unwatched]
    """Never watched, longest there first."""
    since: datetime | None
    """The oldest playback in Filmarr's history."""


async def _plays(
    session: AsyncSession, start: datetime, end: datetime
) -> tuple[int, int, int, int]:
    in_span = (
        Playback.started_at >= start,
        Playback.started_at < end,
        Playback.item_kind.in_(("movie", "episode")),
    )
    rows = await session.execute(
        select(Playback.item_kind, func.count(Playback.id))
        .where(*in_span)
        .group_by(Playback.item_kind)
    )
    per_kind: dict[str, int] = dict(rows.all())
    accounts = await session.scalar(
        select(func.count(func.distinct(Playback.user_id))).where(*in_span)
    )
    completed = await session.scalar(
        select(func.count(Playback.id)).where(*in_span, Playback.completed.is_(True))
    )
    return (
        per_kind.get("movie", 0),
        per_kind.get("episode", 0),
        accounts or 0,
        completed or 0,
    )


async def _most(
    session: AsyncSession, start: datetime, end: datetime
) -> dict[TitleKind, list[Watched]]:
    plays = await plays_per_title(session, since=start, until=end)
    titles = {
        title.id: title
        for title in (
            await session.scalars(select(Title).where(Title.id.in_([p.title_id for p in plays])))
        ).all()
    }
    result: dict[TitleKind, list[Watched]] = {TitleKind.MOVIE: [], TitleKind.SERIES: []}
    for entry in plays:
        title = titles.get(entry.title_id)
        if title is None or len(result[title.kind]) >= LIMIT:
            continue
        result[title.kind].append(
            Watched(
                title_id=title.id,
                name=display_name(title),
                year=title.year,
                plays=entry.plays,
                people=entry.people,
                last_at=entry.last_at,
            )
        )
    return result


def _earliest(*moments: datetime | None) -> datetime | None:
    known = [moment for moment in moments if moment is not None]
    return min(known) if known else None


async def _never(
    session: AsyncSession,
) -> tuple[dict[TitleKind, int], dict[TitleKind, int], list[Unwatched]]:
    rows = (
        await session.execute(
            select(
                Title,
                func.min(LibraryItem.added_at),
                func.min(LibraryItem.first_seen_at),
            )
            .join(LibraryItem, LibraryItem.title_id == Title.id)
            .where(Title.status != TitleStatus.REMOVED)
            .group_by(Title.id)
        )
    ).all()
    watched = await last_watched(session)
    in_library = {TitleKind.MOVIE: 0, TitleKind.SERIES: 0}
    never = {TitleKind.MOVIE: 0, TitleKind.SERIES: 0}
    unwatched: list[Unwatched] = []
    for title, added_at, first_seen_at in rows:
        in_library[title.kind] += 1
        if title.id in watched:
            continue
        never[title.kind] += 1
        unwatched.append(
            Unwatched(
                title_id=title.id,
                kind=title.kind,
                name=display_name(title),
                year=title.year,
                there_since=_earliest(added_at, first_seen_at),
            )
        )
    unwatched.sort(
        key=lambda entry: (
            entry.there_since is None,
            entry.there_since or datetime.max.replace(tzinfo=UTC),
            entry.name.casefold(),
        )
    )
    return in_library, never, unwatched[:LIMIT]


async def watching_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> Watching:
    """Playbacks in the last ``SPANS[period]`` days, weeks or months up to ``now``, and what
    nobody ever watched."""
    counted = span(period, zone, now)
    start = counted.start.astimezone(UTC)
    end = counted.end.astimezone(UTC)
    movie_plays, episode_plays, accounts, completed = await _plays(session, start, end)
    most = await _most(session, start, end)
    in_library, never, never_longest = await _never(session)
    since = await session.scalar(select(func.min(Playback.started_at)))
    return Watching(
        period=period,
        start=counted.start,
        end=counted.end,
        movie_plays=movie_plays,
        episode_plays=episode_plays,
        accounts=accounts,
        completed=completed,
        movies=most[TitleKind.MOVIE],
        series=most[TitleKind.SERIES],
        in_library=in_library,
        never=never,
        never_longest=never_longest,
        since=since,
    )
