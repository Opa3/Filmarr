"""Which files to convert, above the target or large at it: read from Radarr and Sonarr, kept in
``transcode_items``."""

import logging
from collections.abc import Iterable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.transcoding.rules import Limits, above, dimensions, wanted
from filmarr.db.models.titles import Title, TitleInstance, TitleKind
from filmarr.db.models.transcoding import TranscodeItem, TranscodeState
from filmarr.integrations.managers.base import MediaFile, Movie, MovieManager, SeriesManager

logger = logging.getLogger(__name__)

_OPEN = (TranscodeState.WAITING, TranscodeState.SEEDING)
_REMOVABLE = (*_OPEN, TranscodeState.SKIPPED, TranscodeState.FAILED)


class Libraries(Protocol):
    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...


@dataclass(frozen=True)
class Found:
    """A file to convert."""

    kind: TitleKind
    service_id: int
    file_id: int
    name: str
    label: str
    path: str
    size_bytes: int
    width: int
    height: int
    added_at: datetime | None
    above: bool
    """Above the target resolution; else it is only here for its size."""


def _found(
    kind: TitleKind, service_id: int, name: str, label: str, file: MediaFile, limits: Limits
) -> Found | None:
    if not file.path or not wanted(file, limits):
        return None
    width, height = dimensions(file)
    return Found(
        kind=kind,
        service_id=service_id,
        file_id=file.id,
        name=name,
        label=label,
        path=file.path,
        size_bytes=file.size_bytes,
        width=width,
        height=height,
        added_at=file.added_at,
        above=above(width, height, limits.target),
    )


def episode_label(numbers: Sequence[tuple[int, int]]) -> str:
    """``S01E02`` or ``S01E02-E03`` for the episodes one file holds."""
    ordered = sorted(numbers)
    season, first = ordered[0]
    label = f"S{season:02}E{first:02}"
    if len(ordered) > 1:
        label += f"-E{ordered[-1][1]:02}"
    return label


def _movie(movie: Movie, limits: Limits) -> list[Found]:
    if movie.id is None or movie.file is None:
        return []
    entry = _found(TitleKind.MOVIE, movie.id, movie.title, "", movie.file, limits)
    return [] if entry is None else [entry]


async def find_movies(radarr: MovieManager, limits: Limits) -> list[Found]:
    return [found for movie in await radarr.movies() for found in _movie(movie, limits)]


async def find_movie(radarr: MovieManager, movie_id: int, limits: Limits) -> list[Found]:
    return _movie(await radarr.movie(movie_id), limits)


async def find_episodes(sonarr: SeriesManager, limits: Limits) -> list[Found]:
    found = []
    for series in await sonarr.all_series():
        if series.id is None or series.episode_file_count == 0:
            continue
        found += await find_series(sonarr, series.id, series.title, limits)
    return found


async def find_series(
    sonarr: SeriesManager, series_id: int, name: str, limits: Limits
) -> list[Found]:
    """The files of one series to convert. The episodes are only asked for when there are such
    files (they name what is in a file)."""
    big = {
        file.id: file
        for file in await sonarr.episode_files(series_id)
        if file.path and wanted(file, limits)
    }
    if not big:
        return []
    numbers: dict[int, list[tuple[int, int]]] = {}
    for episode in await sonarr.episodes(series_id, include_files=True):
        if episode.file is not None and episode.file.id in big:
            numbers.setdefault(episode.file.id, []).append(
                (episode.season_number, episode.episode_number)
            )
    found = []
    for file_id, file in big.items():
        held = numbers.get(file_id)
        label = episode_label(held) if held else f"S{file.season_number:02}"
        entry = _found(TitleKind.SERIES, series_id, name, label, file, limits)
        if entry is not None:
            found.append(entry)
    return found


def _same_size(a: int, b: int | None) -> bool:
    return b is not None and abs(a - b) <= max(1024 * 1024, b // 100)


def _own_output(entry: Found, rows: Iterable[TranscodeItem]) -> bool:
    """Whether Filmarr wrote this file. Radarr and Sonarr often give it a new number, and it
    must not come up again for its size."""
    return any(
        row.service_id == entry.service_id
        and entry.path == (row.new_path or row.path)
        and _same_size(entry.size_bytes, row.size_after)
        for row in rows
    )


async def store(
    session: AsyncSession,
    connection_id: int,
    kind: TitleKind,
    found: Sequence[Found],
    *,
    service_id: int | None = None,
) -> None:
    """Bring the rows of one connection in line with what was found (``service_id``: only
    those of one film or series). A file that is being converted keeps its row; a finished
    one stays for the record."""
    query = select(TranscodeItem).where(TranscodeItem.connection_id == connection_id)
    if service_id is not None:
        query = query.where(TranscodeItem.service_id == service_id)
    rows = {row.file_id: row for row in await session.scalars(query)}
    titles = dict(
        (
            await session.execute(
                select(TitleInstance.service_id, Title.id)
                .join(Title, Title.id == TitleInstance.title_id)
                .where(TitleInstance.connection_id == connection_id, Title.kind == kind)
            )
        ).all()
    )
    seen = set()
    for entry in found:
        row = rows.get(entry.file_id)
        if row is None and not entry.above and _own_output(entry, rows.values()):
            continue
        seen.add(entry.file_id)
        if row is None:
            row = TranscodeItem(
                connection_id=connection_id,
                kind=kind,
                service_id=entry.service_id,
                file_id=entry.file_id,
                state=TranscodeState.WAITING,
                before={},
            )
            session.add(row)
        elif row.state is TranscodeState.DONE:
            # Radarr may not have read the new file yet; anything else is a new file.
            if _same_size(entry.size_bytes, row.size_after) or _same_size(
                entry.size_bytes, row.size_bytes
            ):
                continue
            _reset(row)
        elif row.state in (TranscodeState.RUNNING, TranscodeState.REPLACING):
            continue
        elif row.state in (TranscodeState.SKIPPED, TranscodeState.FAILED):
            if _same_size(entry.size_bytes, row.size_bytes):
                row.title_id = titles.get(entry.service_id)
                continue
            _reset(row)
        row.title_id = titles.get(entry.service_id)
        row.service_id = entry.service_id
        row.name = entry.name
        row.label = entry.label
        row.path = entry.path
        row.size_bytes = entry.size_bytes
        row.width = entry.width
        row.height = entry.height
        row.added_at = entry.added_at
    for file_id, row in rows.items():
        if file_id not in seen and row.state in _REMOVABLE:
            await session.delete(row)


def _reset(row: TranscodeItem) -> None:
    row.state = TranscodeState.WAITING
    row.reason = row.detail = None
    row.requested_at = None
    row.download_id = None
    row.seed_until = None
    row.progress = row.eta = row.encoder = None
    row.queued_at = row.converted_at = row.replaced_at = row.finished_at = None
    row.duration_seconds = None
    row.new_path = row.tdarr_path = None
    row.size_after = None
    row.before = {}
