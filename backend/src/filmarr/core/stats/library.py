"""What Radarr and Sonarr hold: films and series, their files and sizes, by quality.

Everything comes from Filmarr's copy of Radarr and Sonarr (``title_instances``), as the sync saw
it last. Radarr names the quality of each film's file. Sonarr has no quality for a whole series
(each episode file has its own), so series are grouped by their quality profile instead.
"""

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.titles import Title, TitleInstance, TitleKind, TitleStatus


@dataclass(frozen=True)
class Group:
    """Files of one quality (films) or series of one quality profile."""

    name: str | None
    """``None``: Radarr or Sonarr named none."""
    titles: int
    size_bytes: int


@dataclass(frozen=True)
class KindStock:
    kind: TitleKind
    titles: int
    """Films in Radarr or series in Sonarr."""
    with_files: int
    """Films whose file is there, series with at least one episode file."""
    episode_files: int
    """Series: episode files. Films: 0."""
    size_bytes: int
    groups: list[Group]
    """Only titles with files, the largest share first: films by the quality of their file,
    series by their quality profile."""


@dataclass
class _Tally:
    titles: int = 0
    size_bytes: int = 0


async def library_stock(session: AsyncSession) -> list[KindStock]:
    """Films and series as Radarr and Sonarr hold them, without removed titles."""
    rows = await session.execute(
        select(
            Title.id,
            Title.kind,
            TitleInstance.has_file,
            TitleInstance.quality,
            TitleInstance.quality_profile,
            TitleInstance.size_bytes,
            TitleInstance.episode_file_count,
        )
        .join(TitleInstance, TitleInstance.title_id == Title.id)
        .where(Title.status != TitleStatus.REMOVED)
    )
    titles: dict[TitleKind, set[int]] = defaultdict(set)
    with_files: dict[TitleKind, set[int]] = defaultdict(set)
    episode_files: dict[TitleKind, int] = defaultdict(int)
    size: dict[TitleKind, int] = defaultdict(int)
    groups: dict[TitleKind, dict[str | None, _Tally]] = defaultdict(lambda: defaultdict(_Tally))
    for title_id, kind, has_file, quality, profile, size_bytes, files in rows:
        titles[kind].add(title_id)
        size[kind] += size_bytes or 0
        if kind is TitleKind.SERIES:
            episode_files[kind] += files or 0
        if not has_file:
            continue
        with_files[kind].add(title_id)
        tally = groups[kind][quality if kind is TitleKind.MOVIE else profile]
        tally.titles += 1
        tally.size_bytes += size_bytes or 0
    return [
        KindStock(
            kind=kind,
            titles=len(titles[kind]),
            with_files=len(with_files[kind]),
            episode_files=episode_files[kind],
            size_bytes=size[kind],
            groups=sorted(
                (
                    Group(name=name, titles=tally.titles, size_bytes=tally.size_bytes)
                    for name, tally in groups[kind].items()
                ),
                key=lambda group: (-group.titles, -group.size_bytes, group.name or "~"),
            ),
        )
        for kind in (TitleKind.MOVIE, TitleKind.SERIES)
    ]
