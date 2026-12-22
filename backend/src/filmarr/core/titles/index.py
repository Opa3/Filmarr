"""Matching: the same film is one title, whichever service reports it (FP-11.6).

A title is found by its TMDB ID first, then by the TVDB ID (Sonarr knows series by it), then
by the IMDb ID. Whoever names an ID the title lacks fills it in, so Sonarr's TVDB ID and
Seerr's TMDB ID of the same series end on the same row. If two titles turn out to be the same
(one came from Sonarr with only a TVDB ID, the other from Seerr with only a TMDB ID, and now a
service names both), they are merged into one; their rows and their history move along.
"""

import logging
import re
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.base import utcnow
from filmarr.db.models.events import Event
from filmarr.db.models.titles import (
    DownloadItem,
    LibraryItem,
    QueueItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
)

logger = logging.getLogger(__name__)

_CHILDREN = (TitleInstance, TitleRequest, QueueItem, DownloadItem, LibraryItem, SubtitleState)
_ARTICLES = re.compile(r"^(the|a|an|der|die|das|ein|eine)\s+", re.IGNORECASE)


def sort_name(name: str) -> str:
    """The name lists sort by: without a leading article, case folded."""
    return _ARTICLES.sub("", name.strip()).casefold()


@dataclass(frozen=True)
class TitleFacts:
    """What a service says about a title. Empty fields say nothing."""

    kind: TitleKind
    tmdb_id: int | None = None
    tvdb_id: int | None = None
    imdb_id: str | None = None
    name: str | None = None
    original_name: str | None = None
    year: int | None = None
    poster_url: str | None = None

    @property
    def has_id(self) -> bool:
        return bool(self.tmdb_id or self.tvdb_id or self.imdb_id)


class TitleIndex:
    """All titles by their IDs, loaded once for a sync run and kept up to date while it runs.

    ``resolve`` finds or creates the title of what a service reports.
    """

    def __init__(self, session: AsyncSession, titles: list[Title]) -> None:
        self._session = session
        self._by_tmdb: dict[tuple[TitleKind, int], Title] = {}
        self._by_tvdb: dict[tuple[TitleKind, int], Title] = {}
        self._by_imdb: dict[tuple[TitleKind, str], Title] = {}
        self.created: list[Title] = []
        for title in titles:
            self._add(title)

    @classmethod
    async def load(cls, session: AsyncSession) -> "TitleIndex":
        return cls(session, list((await session.scalars(select(Title))).all()))

    def _add(self, title: Title) -> None:
        if title.tmdb_id:
            self._by_tmdb[(title.kind, title.tmdb_id)] = title
        if title.tvdb_id:
            self._by_tvdb[(title.kind, title.tvdb_id)] = title
        if title.imdb_id:
            self._by_imdb.setdefault((title.kind, title.imdb_id), title)

    def _forget(self, title: Title) -> None:
        _drop(self._by_tmdb, title)
        _drop(self._by_tvdb, title)
        _drop(self._by_imdb, title)

    def find(self, facts: TitleFacts) -> list[Title]:
        """The titles the IDs point to, the one found by TMDB first. Usually one or none."""
        found: list[Title] = []
        candidates = (
            self._by_tmdb.get((facts.kind, facts.tmdb_id)) if facts.tmdb_id else None,
            self._by_tvdb.get((facts.kind, facts.tvdb_id)) if facts.tvdb_id else None,
            self._by_imdb.get((facts.kind, facts.imdb_id)) if facts.imdb_id else None,
        )
        for title in candidates:
            if title is not None and title not in found:
                found.append(title)
        return found

    async def resolve(
        self, facts: TitleFacts, *, create: bool = True, authoritative: bool = False
    ) -> Title | None:
        """The title of ``facts``, created if there is none and ``create`` is set.

        ``authoritative``: the service's name, year and poster replace the stored ones (Radarr
        and Sonarr). Otherwise they only fill what is empty (Seerr, Jellyfin). ``None`` if the
        facts name no ID or there is no title and ``create`` is off.
        """
        if not facts.has_id:
            return None
        found = self.find(facts)
        if not found:
            if not create:
                return None
            title = Title(
                kind=facts.kind,
                tmdb_id=facts.tmdb_id,
                tvdb_id=facts.tvdb_id,
                imdb_id=facts.imdb_id,
                name=facts.name or "",
                sort_name=sort_name(facts.name or ""),
                original_name=facts.original_name,
                year=facts.year,
                poster_url=facts.poster_url,
            )
            self._session.add(title)
            await self._session.flush()
            self._add(title)
            self.created.append(title)
            return title
        title, *others = found
        for other in others:
            await self.merge(other, into=title)
        self._fill_ids(title, facts)
        self._take_names(title, facts, authoritative=authoritative)
        return title

    def _fill_ids(self, title: Title, facts: TitleFacts) -> None:
        changed = False
        if facts.tmdb_id and not title.tmdb_id:
            title.tmdb_id = facts.tmdb_id
            changed = True
        if facts.tvdb_id and not title.tvdb_id:
            title.tvdb_id = facts.tvdb_id
            changed = True
        if facts.imdb_id and not title.imdb_id:
            title.imdb_id = facts.imdb_id
            changed = True
        if changed:
            title.updated_at = utcnow()
            self._add(title)

    def _take_names(self, title: Title, facts: TitleFacts, *, authoritative: bool) -> None:
        values = {
            "name": facts.name,
            "original_name": facts.original_name,
            "year": facts.year,
            "poster_url": facts.poster_url,
        }
        changed = False
        for field, value in values.items():
            if value in (None, ""):
                continue
            current = getattr(title, field)
            if current == value or (current not in (None, "") and not authoritative):
                continue
            setattr(title, field, value)
            changed = True
        if changed:
            title.sort_name = sort_name(title.name)
            title.updated_at = utcnow()

    async def merge(self, duplicate: Title, *, into: Title) -> None:
        """Move everything of ``duplicate`` to ``into`` and delete it. Its history moves too."""
        logger.info("Merging title %d into title %d", duplicate.id, into.id)
        self._forget(duplicate)
        for model in _CHILDREN:
            await self._session.execute(
                update(model).where(model.title_id == duplicate.id).values(title_id=into.id)
            )
        await self._session.execute(
            update(Event).where(Event.title_id == duplicate.id).values(title_id=into.id)
        )
        ids = (duplicate.tmdb_id, duplicate.tvdb_id, duplicate.imdb_id)
        await self._session.delete(duplicate)
        await self._session.flush()
        self._fill_ids(
            into,
            TitleFacts(kind=into.kind, tmdb_id=ids[0], tvdb_id=ids[1], imdb_id=ids[2]),
        )
        if not into.name and duplicate.name:
            into.name = duplicate.name
            into.sort_name = duplicate.sort_name
        if into.poster_url is None:
            into.poster_url = duplicate.poster_url
        if into.year is None:
            into.year = duplicate.year


def _drop[K](index: dict[K, Title], title: Title) -> None:
    for key in [key for key, value in index.items() if value is title]:
        del index[key]
