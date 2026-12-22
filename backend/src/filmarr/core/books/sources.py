"""Which book a film or a series is based on, asked from the knowledge base and remembered.

Wikidata answers in a second or two and its data changes rarely, so what it said is kept in
memory: a lookup that found books for a day, one that found nothing for six hours, one that
failed for five minutes (so a page that is opened again and again does not ask over and over
while Wikidata is down). A restart forgets it all; nothing is written to the database.
"""

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic
from typing import Literal

from filmarr.integrations.base import IntegrationError
from filmarr.integrations.knowledge.base import BookKnowledge, BookSource, TitleIdentity

logger = logging.getLogger(__name__)

FOUND_FOR = timedelta(days=1)
NONE_FOR = timedelta(hours=6)
FAILED_FOR = timedelta(minutes=5)
MAX_ENTRIES = 2000

State = Literal["found", "none", "unavailable"]


@dataclass(frozen=True)
class BookLookup:
    state: State
    books: tuple[BookSource, ...] = ()


class BookSources:
    """One per application. Asks the knowledge base one question at a time."""

    def __init__(self, knowledge: BookKnowledge, *, clock: Callable[[], float] = monotonic) -> None:
        self._knowledge = knowledge
        self._clock = clock
        self._known: OrderedDict[TitleIdentity, tuple[float, BookLookup]] = OrderedDict()
        self._busy = asyncio.Lock()

    async def of(self, title: TitleIdentity) -> BookLookup:
        """The books of the title. Never raises: a knowledge base that fails is "unavailable"."""
        if title.tmdb_id is None and title.tvdb_id is None and not title.imdb_id:
            return BookLookup("none")
        cached = self._recall(title)
        if cached is not None:
            return cached
        async with self._busy:
            # Somebody may have asked the same while this one waited.
            cached = self._recall(title)
            if cached is not None:
                return cached
            try:
                books = await self._knowledge.sources_of(title)
            except IntegrationError as error:
                logger.warning("Book lookup failed: %s", error)
                found = BookLookup("unavailable")
                lasts = FAILED_FOR
            else:
                found = BookLookup("found" if books else "none", tuple(books))
                lasts = FOUND_FOR if books else NONE_FOR
        self._remember(title, found, lasts)
        return found

    def _recall(self, title: TitleIdentity) -> BookLookup | None:
        entry = self._known.get(title)
        if entry is None:
            return None
        until, found = entry
        if self._clock() >= until:
            del self._known[title]
            return None
        return found

    def _remember(self, title: TitleIdentity, found: BookLookup, lasts: timedelta) -> None:
        self._known[title] = (self._clock() + lasts.total_seconds(), found)
        self._known.move_to_end(title)
        while len(self._known) > MAX_ENTRIES:
            self._known.popitem(last=False)

    def forget(self) -> None:
        """Ask again next time (a switch was turned on, for a test)."""
        self._known.clear()
