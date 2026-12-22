"""Sync with Jellyfin: which films and series are really there, and how many episodes.

The full run reads the whole library (films, series and all episodes, page by page). The
frequent run reads only what Jellyfin added most recently, so a fresh import shows up within
a minute or two. Jellyfin's IDs belong to each entry: a series is matched by its own TMDB, TVDB
or IMDb ID (TVDB needs a plugin in Jellyfin, so all three are tried).

The full run also notes how much room things take: every film, and the series Sonarr has no
files of. Radarr and Sonarr know the size of their own titles; what lies only in Jellyfin has
no other source ("Aufräumen", ``docs/aufraeumen.md``).
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.titles import events
from filmarr.core.titles.index import TitleFacts, TitleIndex
from filmarr.db.models.titles import LibraryItem, Title, TitleInstance, TitleKind
from filmarr.integrations.mediaserver.base import (
    MediaItem,
    MediaKind,
    MediaNotFoundError,
    collect_pages,
)

from .run import Run
from .sources import LibrarySource

RECENT_LIMIT = 30


@dataclass
class _Series:
    """A series as Jellyfin has it: the entry and the episodes counted per season."""

    item: MediaItem
    seasons: dict[int, int] = field(default_factory=dict)
    newest: datetime | None = None
    size: int | None = None
    """What the episodes take, ``None`` if they were read without their sizes."""
    season_sizes: dict[int, int] = field(default_factory=dict)

    def count(self, episodes: list[MediaItem]) -> None:
        seen: set[tuple[int, int, int | None]] = set()
        counts: dict[int, int] = defaultdict(int)
        sizes: dict[int, int] = defaultdict(int)
        for episode in episodes:
            if episode.size_bytes is not None:
                self.size = (self.size or 0) + episode.size_bytes
                if episode.season_number is not None:
                    sizes[episode.season_number] += episode.size_bytes
            if episode.season_number is None or episode.episode_number is None:
                continue
            key = (episode.season_number, episode.episode_number, episode.episode_number_end)
            if key in seen:
                continue
            seen.add(key)
            last = episode.episode_number_end or episode.episode_number
            counts[episode.season_number] += max(last - episode.episode_number + 1, 1)
            if episode.added_at and (self.newest is None or episode.added_at > self.newest):
                self.newest = episode.added_at
        self.seasons = dict(counts)
        self.season_sizes = dict(sizes)


def _facts(item: MediaItem, kind: TitleKind) -> TitleFacts:
    return TitleFacts(
        kind=kind,
        tmdb_id=item.tmdb_id,
        tvdb_id=item.tvdb_id,
        imdb_id=item.imdb_id,
        name=item.name,
        year=item.year,
    )


class _Library:
    """The library rows of one connection while a run works on them."""

    def __init__(
        self, session: AsyncSession, run: Run, index: TitleIndex, rows: list[LibraryItem]
    ) -> None:
        self.session = session
        self.run = run
        self.index = index
        self.rows = {row.item_id: row for row in rows}
        self.written = 0

    @classmethod
    async def load(cls, session: AsyncSession, run: Run) -> "_Library":
        rows = (
            await session.scalars(
                select(LibraryItem).where(LibraryItem.connection_id == run.connection_id)
            )
        ).all()
        return cls(session, run, await TitleIndex.load(session), list(rows))

    def _title_had_library(self, title_id: int, row: LibraryItem) -> bool:
        return any(other.title_id == title_id and other is not row for other in self.rows.values())

    async def apply(self, item: MediaItem, kind: TitleKind, series: _Series | None = None) -> None:
        title = await self.index.resolve(_facts(item, kind))
        values: dict[str, Any] = {
            "kind": kind,
            "name": item.name,
            "year": item.year,
            "tmdb_id": item.tmdb_id,
            "tvdb_id": item.tvdb_id,
            "imdb_id": item.imdb_id,
            "url": item.url,
            "added_at": item.added_at,
        }
        if series is not None:
            values["seasons"] = {
                str(season): count for season, count in sorted(series.seasons.items())
            }
            values["episode_count"] = sum(series.seasons.values())
            values["added_at"] = series.newest or item.added_at
        row = self.rows.get(item.id)
        before = row.episode_count if row is not None else None
        before_seasons = dict(row.seasons) if row is not None else {}
        before_title = row.title_id if row is not None else None
        if row is None:
            row = LibraryItem(
                connection_id=self.run.connection_id,
                item_id=item.id,
                first_seen_at=self.run.now,
                episode_count=0,
                seasons={},
            )
            self.session.add(row)
            self.rows[item.id] = row
            changed = True
        else:
            changed = any(getattr(row, name) != value for name, value in values.items())
        for name, value in values.items():
            setattr(row, name, value)
        title_id = title.id if title is not None else None
        if row.title_id != title_id:
            if row.title_id is not None:
                self.run.touched.add(row.title_id)
            row.title_id = title_id
            changed = True
        row.synced_at = self.run.now
        size = item.size_bytes if series is None else series.size
        if size is not None:  # the frequent run reads no sizes: what is known stays
            row.size_bytes = size
            row.season_sizes = (
                {str(season): room for season, room in sorted(series.season_sizes.items())}
                if series is not None
                else {}
            )
        if title is None:
            return
        if changed:
            self.run.touched.add(title.id)
        if self.run.baseline:
            return
        name = events.display_name(title)
        newly_linked = before_title != title.id
        if newly_linked and not self._title_had_library(title.id, row):
            if kind is TitleKind.SERIES:
                episodes = row.episode_count
                text = f"„{name}“ ist in Jellyfin" + (
                    f": {events.episodes_text([int(s) for s in row.seasons], episodes)}"
                    if episodes
                    else ""
                )
            else:
                text = f"„{name}“ ist in Jellyfin"
            self._write(
                title,
                row,
                text,
                new_episodes=row.episode_count if kind is TitleKind.SERIES else None,
                new_seasons=sorted(int(season) for season, count in row.seasons.items() if count)
                if kind is TitleKind.SERIES
                else None,
            )
        elif kind is TitleKind.SERIES and before is not None and row.episode_count > before:
            added = row.episode_count - before
            grown = [
                int(season)
                for season, count in row.seasons.items()
                if count > before_seasons.get(season, 0)
            ]
            text = f"„{name}“: {events.episodes_text(grown, added)} neu in Jellyfin"
            self._write(title, row, text, new_episodes=added, new_seasons=sorted(grown))

    def _write(
        self,
        title: Title,
        row: LibraryItem,
        text: str,
        *,
        new_episodes: int | None,
        new_seasons: list[int] | None,
    ) -> None:
        events.write(
            self.session,
            title,
            events.TITLE_AVAILABLE,
            text,
            data={
                "item_id": row.item_id,
                "url": row.url,
                "episodes": row.episode_count if row.kind is TitleKind.SERIES else None,
                "new_episodes": new_episodes,
                "new_seasons": new_seasons,
                "seasons": dict(row.seasons),
            },
            connection_id=self.run.connection_id,
            occurred_at=events.happened_at(row.added_at, self.run.now),
        )
        self.written += 1

    async def remove_missing(self, seen: set[str]) -> int:
        removed = 0
        for item_id, row in list(self.rows.items()):
            if item_id in seen:
                continue
            if row.title_id is not None:
                self.run.touched.add(row.title_id)
            await self.session.delete(row)
            del self.rows[item_id]
            removed += 1
        return removed


async def _only_in_jellyfin(run: Run, series: list[MediaItem]) -> list[MediaItem]:
    """The series of Jellyfin that Sonarr has no files of."""
    async with run.session() as session:
        index = await TitleIndex.load(session)
        managed = set(
            await session.scalars(
                select(TitleInstance.title_id).where(TitleInstance.has_file.is_(True))
            )
        )
    return [
        item
        for item in series
        if all(title.id not in managed for title in index.find(_facts(item, TitleKind.SERIES)))
    ]


async def sync_library(server: LibrarySource, run: Run) -> dict[str, int]:
    """The whole library of Jellyfin. Entries gone from it are removed."""
    movies = await collect_pages(
        lambda start: server.list_items(MediaKind.MOVIE, start=start, sizes=True)
    )
    series_items = await collect_pages(
        lambda start: server.list_items(MediaKind.SERIES, start=start)
    )
    episodes = await collect_pages(lambda start: server.list_items(MediaKind.EPISODE, start=start))
    by_series: dict[str, list[MediaItem]] = defaultdict(list)
    for episode in episodes:
        if episode.series_id:
            by_series[episode.series_id].append(episode)
    # The sizes of episodes cost Jellyfin a look per file: only where Sonarr cannot tell.
    for item in await _only_in_jellyfin(run, series_items):
        try:
            by_series[item.id] = await server.list_episodes(item.id, sizes=True)
        except MediaNotFoundError:
            continue  # deleted while the library was read
    async with run.session() as session:
        library = await _Library.load(session, run)
        seen: set[str] = set()
        for movie in {item.id: item for item in movies}.values():
            seen.add(movie.id)
            await library.apply(movie, TitleKind.MOVIE)
        for item in {item.id: item for item in series_items}.values():
            seen.add(item.id)
            series = _Series(item)
            series.count(by_series.get(item.id, []))
            await library.apply(item, TitleKind.SERIES, series)
        removed = await library.remove_missing(seen)
        await session.commit()
    return {
        "movies": len(movies),
        "series": len(series_items),
        "episodes": len(episodes),
        "removed": removed,
        "events": library.written,
    }


async def sync_recent(server: LibrarySource, run: Run) -> dict[str, int]:
    """What Jellyfin added most recently: new films, and the episodes of series counted anew."""
    recent = await server.recently_added(limit=RECENT_LIMIT)
    async with run.session() as session:
        rows = {
            row.item_id: row
            for row in (
                await session.scalars(
                    select(LibraryItem).where(LibraryItem.connection_id == run.connection_id)
                )
            ).all()
        }
    movies = [item for item in recent if item.kind is MediaKind.MOVIE and item.id not in rows]
    stale: dict[str, datetime | None] = {}
    for item in recent:
        if item.kind is not MediaKind.EPISODE or not item.series_id:
            continue
        row = rows.get(item.series_id)
        if row is None or (item.added_at is not None and row.synced_at < item.added_at):
            stale[item.series_id] = item.added_at
    series: list[_Series] = []
    for series_id in stale:
        entry = await server.get_item(series_id)
        if entry is None:
            continue
        found = _Series(entry)
        found.count(await server.list_episodes(series_id))
        series.append(found)
    if not movies and not series:
        return {"items": 0}
    async with run.session() as session:
        library = await _Library.load(session, run)
        for movie in movies:
            await library.apply(movie, TitleKind.MOVIE)
        for found in series:
            await library.apply(found.item, TitleKind.SERIES, found)
        await session.commit()
    return {"items": len(movies) + len(series), "events": library.written}
