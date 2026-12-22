"""Sync with Bazarr: which subtitles are still missing, per film and per series.

Bazarr hands out no TMDB ID. It knows titles by their IDs in Radarr and Sonarr, so the way to
the title leads through ``title_instances``.
"""

from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.titles import events
from filmarr.db.models.titles import SubtitleState, Title, TitleInstance, TitleKind
from filmarr.integrations.subtitles.base import Page, SubtitleLanguage

from .run import Run
from .sources import SubtitleSource

PAGE_SIZE = 200
MAX_PAGES = 100


async def _all[T](fetch: Callable[[int], Awaitable[Page[T]]]) -> list[T]:
    items: list[T] = []
    for number in range(1, MAX_PAGES + 1):
        page = await fetch(number)
        items.extend(page.items)
        if not page.items or not page.has_more:
            break
    return items


def language_label(language: SubtitleLanguage) -> str:
    """``de``, ``en:forced``, ``en:hi``."""
    if language.forced:
        return f"{language.code}:forced"
    if language.hearing_impaired:
        return f"{language.code}:hi"
    return language.code


@dataclass
class _Gap:
    name: str
    missing: list[str] = field(default_factory=list)
    episodes: int = 0
    seasons: dict[str, int] = field(default_factory=dict)

    def add(self, languages: tuple[SubtitleLanguage, ...]) -> None:
        for language in languages:
            label = language_label(language)
            if label not in self.missing:
                self.missing.append(label)


async def _instances(session: AsyncSession, connection_id: int | None) -> dict[int, int]:
    if connection_id is None:
        return {}
    rows = await session.execute(
        select(TitleInstance.service_id, TitleInstance.title_id).where(
            TitleInstance.connection_id == connection_id
        )
    )
    return dict(rows.all())


async def sync_subtitles(
    bazarr: SubtitleSource,
    run: Run,
    *,
    radarr_connection_id: int | None,
    sonarr_connection_id: int | None,
) -> dict[str, int]:
    """The films and series Bazarr misses subtitles for. A title that leaves the list has all
    its subtitles (``subtitles.complete``)."""
    movies = await _all(lambda number: bazarr.wanted_movies(page=number, page_size=PAGE_SIZE))
    episodes = await _all(lambda number: bazarr.wanted_episodes(page=number, page_size=PAGE_SIZE))
    gaps: dict[tuple[TitleKind, int], _Gap] = {}
    for movie in movies:
        gap = gaps.setdefault((TitleKind.MOVIE, movie.radarr_id), _Gap(movie.title))
        gap.add(movie.missing)
    per_series: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for episode in episodes:
        gap = gaps.setdefault(
            (TitleKind.SERIES, episode.sonarr_series_id), _Gap(episode.series_title)
        )
        gap.add(episode.missing)
        gap.episodes += 1
        per_series[episode.sonarr_series_id][str(episode.season or 0)] += 1
    for (kind, service_id), gap in gaps.items():
        if kind is TitleKind.SERIES:
            gap.seasons = dict(per_series[service_id])

    written = 0
    async with run.session() as session:
        titles = {
            TitleKind.MOVIE: await _instances(session, radarr_connection_id),
            TitleKind.SERIES: await _instances(session, sonarr_connection_id),
        }
        rows = {
            (row.kind, row.service_id): row
            for row in (
                await session.scalars(
                    select(SubtitleState).where(SubtitleState.connection_id == run.connection_id)
                )
            ).all()
        }
        for key, gap in gaps.items():
            kind, service_id = key
            title_id = titles[kind].get(service_id)
            row = rows.get(key)
            if row is None:
                row = SubtitleState(
                    connection_id=run.connection_id,
                    kind=kind,
                    service_id=service_id,
                    first_seen_at=run.now,
                )
                session.add(row)
                rows[key] = row
            changed = (
                row.missing != gap.missing
                or row.episodes_missing != gap.episodes
                or row.seasons != gap.seasons
                or row.title_id != title_id
            )
            row.name = gap.name
            row.missing = gap.missing
            row.episodes_missing = gap.episodes
            row.seasons = gap.seasons
            if row.title_id != title_id and row.title_id is not None:
                run.touched.add(row.title_id)
            row.title_id = title_id
            row.synced_at = run.now
            if changed and title_id is not None:
                run.touched.add(title_id)
        for key, row in list(rows.items()):
            if key in gaps:
                continue
            await session.delete(row)
            if row.title_id is None:
                continue
            run.touched.add(row.title_id)
            title = await session.get(Title, row.title_id)
            if title is None or run.baseline:
                continue
            events.write(
                session,
                title,
                events.SUBTITLES_COMPLETE,
                f"Untertitel für „{events.display_name(title)}“ vollständig",
                data={"languages": row.missing},
                connection_id=run.connection_id,
                occurred_at=run.now,
            )
            written += 1
        await session.commit()
    return {"movies": len(movies), "episodes": len(episodes), "events": written}
