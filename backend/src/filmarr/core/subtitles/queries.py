"""What is missing, read from Filmarr's copy (``subtitle_states``, written by the sync). Asks
no service: the page and Hermes build on these functions, not on the table.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.titles import SubtitleState, Title, TitleKind

type GapSort = Literal["since", "name"]


@dataclass(frozen=True)
class Gap:
    """A film or a series that misses subtitles."""

    id: int
    connection_id: int
    """The Bazarr connection that reported it."""
    kind: TitleKind
    service_id: int
    """``radarr_id`` or ``sonarr_series_id``: what Bazarr and the orders go by."""
    name: str
    """The title's name, or Bazarr's where Filmarr has no title for it."""
    title: Title | None
    missing: tuple[str, ...]
    """``de``, ``en:forced``, ``en:hi``."""
    episodes_missing: int
    seasons: dict[int, int]
    """Series: episodes with a gap, per season."""
    since: datetime
    """When the sync first saw something missing."""


@dataclass(frozen=True)
class Gaps:
    items: list[Gap]
    total: int
    """Gaps that match, on all pages."""
    movies: int
    series: int
    episodes: int
    """Episodes with a gap, all series together."""
    languages: dict[str, int]
    """Films and series missing each language, all of them (no filter), most first."""


def _gap(row: SubtitleState, title: Title | None) -> Gap:
    return Gap(
        id=row.id,
        connection_id=row.connection_id,
        kind=row.kind,
        service_id=row.service_id,
        name=title.name if title is not None and title.name else row.name,
        title=title,
        missing=tuple(row.missing or ()),
        episodes_missing=row.episodes_missing or 0,
        seasons=dict(sorted((int(season), count) for season, count in (row.seasons or {}).items())),
        since=row.first_seen_at,
    )


async def _all(session: AsyncSession, where: Sequence[ColumnElement[bool]] = ()) -> list[Gap]:
    rows = (
        await session.execute(
            select(SubtitleState, Title)
            .outerjoin(Title, Title.id == SubtitleState.title_id)
            .where(*where)
        )
    ).all()
    return [_gap(row, title) for row, title in rows if row.missing]


async def find_gaps(
    session: AsyncSession,
    *,
    kind: TitleKind | None = None,
    language: str | None = None,
    q: str | None = None,
    sort: GapSort = "since",
    limit: int = 100,
    offset: int = 0,
) -> Gaps:
    """Films and series that miss subtitles. ``since``: the longest missing first."""
    every = await _all(session)
    languages = Counter(code for gap in every for code in gap.missing)
    needle = (q or "").strip().casefold()
    found = [
        gap
        for gap in every
        if (kind is None or gap.kind is kind)
        and (language is None or language in gap.missing)
        and (not needle or needle in gap.name.casefold())
    ]
    if sort == "name":
        found.sort(key=lambda gap: (gap.name.casefold(), gap.id))
    else:
        found.sort(key=lambda gap: (gap.since, gap.name.casefold(), gap.id))
    return Gaps(
        items=found[offset : offset + limit],
        total=len(found),
        movies=sum(1 for gap in every if gap.kind is TitleKind.MOVIE),
        series=sum(1 for gap in every if gap.kind is TitleKind.SERIES),
        episodes=sum(gap.episodes_missing for gap in every),
        languages=dict(languages.most_common()),
    )


async def gap_of_title(session: AsyncSession, title_id: int) -> Gap | None:
    """What one title misses. ``None``: nothing, or Bazarr does not look after it."""
    found = await _all(session, (SubtitleState.title_id == title_id,))
    return found[0] if found else None
