"""What nobody has watched for a while, and how much room it takes (FP-25.4).

The view "Nicht mehr angeschaut" and later the cleanup (FP-21) read this. It lists films and
series that have files, each with its size, when it was added, when it was watched last and by
whom, and who asked for it in Seerr; a series as a whole or one row per season. Nothing here
deletes anything.

Files count wherever they are known: what Radarr or Sonarr have, and what only Jellyfin has (a
film copied there by hand, or from before Radarr). For the latter Jellyfin says the size and
when it came, and the row carries ``only_in_jellyfin``: Radarr and Sonarr cannot delete it.

Watched means started, from the playbacks and from what Jellyfin keeps per account
(``queries.py``). A title watched at a time Jellyfin did not say counts as watched long ago.
A title Filmarr does not find in Jellyfin, and no playback names, is neither: nobody knows
whether it was watched, so it carries ``in_jellyfin = False``, does not count as "never
watched", and the cleanup does not suggest it (``UnwatchedQuery.known_only``).
See ``docs/wiedergaben.md``.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.playback import Playback, WatchStateRow
from filmarr.db.models.titles import (
    LibraryItem,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
)

from .queries import _played_state, account_names


class UnwatchedSort(StrEnum):
    SIZE = "size"
    WATCHED = "watched"
    """When it was watched last; never watched counts as the oldest."""
    ADDED = "added"


@dataclass(frozen=True)
class UnwatchedQuery:
    """Which titles the view lists. Empty fields do not filter; all filters combine."""

    not_since: datetime | None = None
    """Not watched at or after this moment (or never)."""
    never: bool = False
    """Only what was never watched."""
    by: str | None = None
    """Only the watching of this account (its id in Jellyfin) counts. ``None``: anybody's."""
    kind: TitleKind | None = None
    added_before: datetime | None = None
    min_size: int | None = None
    """Bytes."""
    requested_by: str | None = None
    """Name of the person who asked for it in Seerr (case does not matter)."""
    per_season: bool = False
    """A series as one row per season instead of one row in all."""
    known_only: bool = False
    """Leave out what nobody can say was watched or not (``Unwatched.unknown``)."""
    sort: UnwatchedSort = UnwatchedSort.SIZE
    descending: bool = True
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class Unwatched:
    """A film, a series or a season of a series, and when it was watched last."""

    title: Title
    season_number: int | None
    """Only with ``per_season``; ``None``: the whole title."""
    size_bytes: int | None
    """``None``: not known (before the sync has written it)."""
    episodes: int | None
    """Episodes with a file: of the series, or of the season."""
    added_at: datetime | None
    watched: bool
    last_watched_at: datetime | None
    """``None`` with ``watched``: watched, but Jellyfin did not say when."""
    last_watched_by: str | None
    requested_by: tuple[str, ...]
    only_in_jellyfin: bool = False
    """Jellyfin has it, but neither Radarr nor Sonarr have a file of it."""
    in_jellyfin: bool = True
    """Jellyfin has an entry Filmarr recognises as this title."""

    @property
    def unknown(self) -> bool:
        """Whether it was watched cannot be told: Filmarr does not find it in Jellyfin."""
        return not self.in_jellyfin and not self.watched


@dataclass(frozen=True)
class UnwatchedPage:
    items: list[Unwatched]
    total: int
    total_size_bytes: int
    """Room all matches take, not only this page."""


@dataclass
class _Seen:
    """When something was watched last, and by whom."""

    at: datetime | None = None
    user_id: str | None = None
    watched: bool = False

    def add(self, at: datetime | None, user_id: str) -> None:
        """One more account that watched it; the latest known moment wins."""
        if not self.watched or (at is not None and (self.at is None or at > self.at)):
            self.at = at
            self.user_id = user_id
        self.watched = True


@dataclass
class _Candidate:
    title: Title
    size: int | None = None
    episodes: int = 0
    added_at: datetime | None = None
    seasons: dict[int, dict[str, Any]] = field(default_factory=dict)
    only_in_jellyfin: bool = False
    in_jellyfin: bool = False

    def came(self, at: datetime | None) -> None:
        """The earliest known moment counts."""
        if at is not None and (self.added_at is None or at < self.added_at):
            self.added_at = at

    def season(self, number: int, files: int, size: object) -> None:
        known = self.seasons.setdefault(number, {"files": 0, "size": None})
        known["files"] = int(known["files"]) + files
        if isinstance(size, int):
            known["size"] = (known["size"] or 0) + size


_GONE = (TitleStatus.REMOVED,)


async def find_unwatched(session: AsyncSession, query: UnwatchedQuery) -> UnwatchedPage:
    candidates = await _candidates(session, query.kind)
    ids = list(candidates)
    seen_titles, seen_seasons = await _seen(session, ids, query.by)
    requests = await _requesters(session, ids)
    names = await account_names(session)

    rows: list[Unwatched] = []
    for title_id, candidate in candidates.items():
        asked = requests.get(title_id, ())
        if query.requested_by and query.requested_by.casefold() not in {
            name.casefold() for name in asked
        }:
            continue
        if query.added_before is not None and (
            candidate.added_at is None or candidate.added_at >= query.added_before
        ):
            continue
        if query.per_season and candidate.title.kind is TitleKind.SERIES:
            parts = [
                (number, season.get("size"), int(season.get("files") or 0))
                for number, season in sorted(candidate.seasons.items())
                if int(season.get("files") or 0) > 0
            ]
            for number, size, files in parts:
                seen = seen_seasons.get((title_id, number), _Seen())
                rows.append(_row(candidate, number, size, files, seen, names, asked))
        else:
            seen = seen_titles.get(title_id, _Seen())
            episodes = candidate.episodes if candidate.title.kind is TitleKind.SERIES else None
            rows.append(_row(candidate, None, candidate.size, episodes, seen, names, asked))

    matches = [row for row in rows if _matches(row, query)]
    matches.sort(key=lambda row: row.title.sort_name)
    matches.sort(key=lambda row: _sort_key(row, query.sort), reverse=query.descending)
    total_size = sum(row.size_bytes or 0 for row in matches)
    return UnwatchedPage(
        items=matches[query.offset : query.offset + query.limit],
        total=len(matches),
        total_size_bytes=total_size,
    )


def _row(
    candidate: _Candidate,
    season: int | None,
    size: Any,
    episodes: int | None,
    seen: _Seen,
    names: dict[str, str],
    asked: Sequence[str],
) -> Unwatched:
    return Unwatched(
        title=candidate.title,
        season_number=season,
        size_bytes=int(size) if isinstance(size, int | float) else None,
        episodes=episodes,
        added_at=candidate.added_at,
        watched=seen.watched,
        last_watched_at=seen.at,
        last_watched_by=names.get(seen.user_id, seen.user_id) if seen.user_id else None,
        requested_by=tuple(asked),
        only_in_jellyfin=candidate.only_in_jellyfin,
        in_jellyfin=candidate.in_jellyfin,
    )


def _matches(row: Unwatched, query: UnwatchedQuery) -> bool:
    if query.never and (row.watched or row.unknown):
        return False
    if query.known_only and row.unknown:
        return False
    if (
        query.not_since is not None
        and row.watched
        and row.last_watched_at is not None
        and row.last_watched_at >= query.not_since
    ):
        return False
    return query.min_size is None or (row.size_bytes or 0) >= query.min_size


_NEVER = datetime.min.replace(tzinfo=UTC)


def _sort_key(row: Unwatched, sort: UnwatchedSort) -> Any:
    match sort:
        case UnwatchedSort.SIZE:
            return row.size_bytes or 0
        case UnwatchedSort.WATCHED:
            # Never watched is the oldest, then watched at a time nobody knows.
            if not row.watched:
                return (0, _NEVER)
            return (1, row.last_watched_at or _NEVER)
        case UnwatchedSort.ADDED:
            return row.added_at or _NEVER


async def _candidates(session: AsyncSession, kind: TitleKind | None) -> dict[int, _Candidate]:
    """Films and series with files, with their size, episodes and when they were added: those
    of Radarr and Sonarr, then those only Jellyfin has."""
    query = (
        select(Title, TitleInstance)
        .join(TitleInstance, TitleInstance.title_id == Title.id)
        .where(TitleInstance.has_file.is_(True), Title.status.not_in(_GONE))
    )
    if kind is not None:
        query = query.where(Title.kind == kind)
    found: dict[int, _Candidate] = {}
    for title, instance in await session.execute(query):
        candidate = found.setdefault(title.id, _Candidate(title))
        candidate.size = (candidate.size or 0) + instance.size_bytes
        candidate.episodes += instance.episode_file_count
        # The file's day, not the day Radarr or Sonarr first heard of it: one wished for long
        # ago and downloaded yesterday is new. A series has the day of its oldest file.
        candidate.came(instance.file_added_at or instance.added_at)
        for season in instance.seasons or ():
            number = season.get("season")
            if isinstance(number, int):
                candidate.season(number, int(season.get("files") or 0), season.get("size"))
    await _add_only_in_jellyfin(session, kind, found)
    return found


async def _add_only_in_jellyfin(
    session: AsyncSession, kind: TitleKind | None, found: dict[int, _Candidate]
) -> None:
    """What Jellyfin has and ``found`` (the files of Radarr and Sonarr) does not.

    A film both have has been there since the earlier of the two dates: Radarr names the day
    its file arrived there, which is late for a film that was in the library before."""
    query = select(Title, LibraryItem).join(LibraryItem, LibraryItem.title_id == Title.id)
    if kind is not None:
        query = query.where(Title.kind == kind)
    managed = set(found)
    for title, item in await session.execute(query.order_by(LibraryItem.id)):
        if title.id in found:
            found[title.id].in_jellyfin = True
        if title.id in managed:
            if title.kind is TitleKind.MOVIE:  # a series only has the date of its newest episode
                found[title.id].came(item.added_at)
            continue
        if title.kind is TitleKind.SERIES and not item.episode_count:
            continue
        candidate = found.setdefault(
            title.id, _Candidate(title, only_in_jellyfin=True, in_jellyfin=True)
        )
        if item.size_bytes is not None:
            candidate.size = (candidate.size or 0) + item.size_bytes
        candidate.episodes += item.episode_count
        candidate.came(item.added_at)
        for number, episodes in item.seasons.items():
            candidate.season(int(number), episodes, item.season_sizes.get(number))


async def _seen(
    session: AsyncSession, title_ids: Iterable[int], by: str | None
) -> tuple[dict[int, _Seen], dict[tuple[int, int], _Seen]]:
    """When each title, and each season of a series, was watched last, and by whom."""
    wanted = list(title_ids)
    titles: dict[int, _Seen] = {}
    seasons: dict[tuple[int, int], _Seen] = {}
    if not wanted:
        return titles, seasons
    from_playbacks = select(
        Playback.title_id,
        Playback.season_number,
        Playback.user_id,
        func.max(Playback.last_seen_at),
    ).where(Playback.title_id.in_(wanted))
    from_states = select(
        WatchStateRow.title_id,
        WatchStateRow.season_number,
        WatchStateRow.user_id,
        func.max(WatchStateRow.last_played_at),
    ).where(WatchStateRow.title_id.in_(wanted), _played_state())
    if by is not None:
        from_playbacks = from_playbacks.where(Playback.user_id == by)
        from_states = from_states.where(WatchStateRow.user_id == by)
    for query in (
        from_playbacks.group_by(Playback.title_id, Playback.season_number, Playback.user_id),
        from_states.group_by(
            WatchStateRow.title_id, WatchStateRow.season_number, WatchStateRow.user_id
        ),
    ):
        for title_id, season, user_id, at in await session.execute(query):
            if title_id is None:
                continue
            titles.setdefault(title_id, _Seen()).add(at, user_id)
            if season is not None:
                seasons.setdefault((title_id, season), _Seen()).add(at, user_id)
    return titles, seasons


async def _requesters(
    session: AsyncSession, title_ids: Iterable[int]
) -> dict[int, tuple[str, ...]]:
    wanted = list(title_ids)
    if not wanted:
        return {}
    rows = await session.execute(
        select(TitleRequest.title_id, TitleRequest.requested_by_name)
        .where(TitleRequest.title_id.in_(wanted), TitleRequest.requested_by_name.is_not(None))
        .order_by(TitleRequest.requested_at)
    )
    found: dict[int, list[str]] = {}
    for title_id, name in rows:
        if name and name not in found.setdefault(title_id, []):
            found[title_id].append(name)
    return {title_id: tuple(names) for title_id, names in found.items()}


async def requesters(session: AsyncSession) -> list[str]:
    """Everyone who asked for something in Seerr, by name."""
    rows = await session.scalars(
        select(TitleRequest.requested_by_name)
        .where(TitleRequest.requested_by_name.is_not(None))
        .distinct()
    )
    return sorted({name for name in rows if name}, key=str.casefold)
