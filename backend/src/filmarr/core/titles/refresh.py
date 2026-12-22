"""Keep the stored status of titles in step with their rows.

``titles.status``, ``stage``, ``progress`` and ``problem`` are what lists filter and sort by.
They are worked out by ``compute_track`` after every sync run for the titles it touched, and for
all titles after the slow run (which also catches rows that went away with a deleted
connection).
"""

from collections import defaultdict
from collections.abc import Collection, Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.titles import (
    DownloadItem,
    LibraryItem,
    QueueItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleRequest,
)

from .track import TitleRows, Track, compute_track

_CHUNK = 500


async def _collect[M: (TitleInstance, TitleRequest, QueueItem, LibraryItem, SubtitleState)](
    session: AsyncSession,
    collected: dict[int, dict[str, list[object]]],
    name: str,
    model: type[M],
    title_ids: list[int],
) -> None:
    rows = await session.scalars(select(model).where(model.title_id.in_(title_ids)))
    for row in rows.all():
        if row.title_id is not None:
            collected[row.title_id][name].append(row)


async def load_rows(session: AsyncSession, title_ids: Collection[int]) -> dict[int, TitleRows]:
    """The rows of these titles, by title."""
    collected: dict[int, dict[str, list[object]]] = defaultdict(lambda: defaultdict(list))
    ids = list(title_ids)
    for start in range(0, len(ids), _CHUNK):
        chunk = ids[start : start + _CHUNK]
        await _collect(session, collected, "instances", TitleInstance, chunk)
        await _collect(session, collected, "requests", TitleRequest, chunk)
        await _collect(session, collected, "queue", QueueItem, chunk)
        await _collect(session, collected, "library", LibraryItem, chunk)
        await _collect(session, collected, "subtitles", SubtitleState, chunk)
        download_ids = {
            item.download_id
            for title in chunk
            for item in collected[title]["queue"]
            if isinstance(item, QueueItem) and item.download_id
        }
        downloads = (
            await session.scalars(
                select(DownloadItem).where(
                    (DownloadItem.title_id.in_(chunk))
                    | (DownloadItem.download_id.in_(download_ids))
                )
            )
        ).all()
        for download in downloads:
            owners = {download.title_id} if download.title_id in chunk else set()
            owners |= {
                title
                for title in chunk
                for item in collected[title]["queue"]
                if isinstance(item, QueueItem) and item.download_id == download.download_id
            }
            for owner in owners:
                if owner is not None:
                    collected[owner]["downloads"].append(download)
    return {
        title_id: TitleRows(**{name: tuple(rows) for name, rows in parts.items()})  # type: ignore[arg-type]
        for title_id, parts in collected.items()
    }


def apply_track(title: Title, track: Track, now: datetime) -> bool:
    """Store the result on the title. Returns whether the status changed."""
    changed = title.status is not track.status
    if changed:
        title.status = track.status
        title.status_changed_at = now
    title.stage = track.stage
    title.progress = track.progress
    title.problem = track.problem.value if track.problem else None
    title.problem_detail = track.problem_detail if track.problem else None
    return changed


async def refresh_titles(
    session: AsyncSession,
    title_ids: Iterable[int] | None,
    *,
    now: datetime,
    subtitles_known: bool,
) -> int:
    """Work out the status of these titles again (all for ``None``). Returns how many changed."""
    query = select(Title)
    if title_ids is not None:
        ids = set(title_ids)
        if not ids:
            return 0
        query = query.where(Title.id.in_(ids))
    titles = list((await session.scalars(query)).all())
    rows = await load_rows(session, [title.id for title in titles])
    changed = 0
    for title in titles:
        track = compute_track(
            title, rows.get(title.id, TitleRows()), now=now, subtitles_known=subtitles_known
        )
        changed += apply_track(title, track, now)
    return changed
