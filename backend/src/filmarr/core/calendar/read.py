"""Asking Radarr and Sonarr for their calendars, with a short cache.

Filmarr does not mirror the calendar. It would be the episodes of every series, rows that change
rarely and are only looked at on one page, while the sync keeps per season only the counts. So
the page asks Radarr and Sonarr for the days it shows, and the answer is kept for a while:

- for ``KEEP`` (15 minutes), so the live updates of the page and going back and forth between
  months do not ask again each time;
- not longer than until the sync notices a change that the calendar shows (a film or a series
  added or removed, a file imported). The caller hands in a ``stamp`` that grows with such
  changes (``entries.change_stamp``); a newer stamp asks again;
- a failure for ``KEEP_FAILURE`` (one minute), so a service that is down is not asked on every
  reload.

Where an entry stands (loading, there) is not part of the cache: it comes fresh from Filmarr's
own rows each time (``entries.py``).
"""

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol, cast

from filmarr.context import AppContext
from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.integrations.base import IntegrationError, ServiceKind
from filmarr.integrations.managers.base import Episode, Movie, MovieManager, SeriesManager

logger = logging.getLogger(__name__)

KEEP = timedelta(minutes=15)
"""How long an answer of Radarr or Sonarr is used again."""
KEEP_FAILURE = timedelta(minutes=1)
"""How long a failure is reported before the service is asked again."""
KEPT_RANGES = 24
"""Answers kept at most (a month and the ones next to it, for both services)."""


class Managers(Protocol):
    """Radarr and Sonarr, opened for one call and closed again.

    ``filmarr.connections.Connections`` is one. Opening raises ``LookupError`` (there:
    ``NoConnectionError``) when Filmarr has no active connection of that kind.
    """

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...


@dataclass(frozen=True)
class Answer[T: (Movie, Episode)]:
    """What one service said about one period."""

    kind: ServiceKind
    connected: bool
    """``False``: Filmarr has no active connection of this kind."""
    items: Sequence[T] = ()
    error: str | None = None
    """Why the service could not be asked, without credentials."""
    asked_at: datetime | None = None


@dataclass
class _Kept:
    answer: Answer[Movie] | Answer[Episode]
    until: datetime
    stamp: int


class CalendarReader:
    """The calendars of Radarr and Sonarr with a short memory (one per application)."""

    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._kept: OrderedDict[tuple[ServiceKind, datetime, datetime], _Kept] = OrderedDict()
        self._lock = asyncio.Lock()

    def clear(self) -> None:
        self._kept.clear()

    async def movies(
        self, managers: Managers, start: datetime, end: datetime, *, stamp: int = 0
    ) -> Answer[Movie]:
        """Monitored films with a release (cinema, digital, physical) in the period."""

        async def ask() -> Sequence[Movie]:
            async with managers.radarr() as radarr:
                return await radarr.calendar(start, end)

        return await self._answer(ServiceKind.RADARR, start, end, stamp, ask)

    async def episodes(
        self, managers: Managers, start: datetime, end: datetime, *, stamp: int = 0
    ) -> Answer[Episode]:
        """Monitored episodes airing in the period, each with its series."""

        async def ask() -> Sequence[Episode]:
            async with managers.sonarr() as sonarr:
                return await sonarr.calendar(start, end)

        return await self._answer(ServiceKind.SONARR, start, end, stamp, ask)

    async def _answer[T: (Movie, Episode)](
        self,
        kind: ServiceKind,
        start: datetime,
        end: datetime,
        stamp: int,
        ask: Callable[[], Awaitable[Sequence[T]]],
    ) -> Answer[T]:
        key = (kind, start, end)
        async with self._lock:
            now = self._clock()
            kept = self._kept.get(key)
            if kept is not None and kept.until > now and kept.stamp >= stamp:
                self._kept.move_to_end(key)
                return cast(Answer[T], kept.answer)
            answer: Answer[T]
            try:
                items = await ask()
            except LookupError:
                answer = Answer(kind, connected=False, asked_at=now)
            except (IntegrationError, UnreadableCredentialsError) as error:
                logger.info("Calendar of %s not read: %s", kind.value, error)
                answer = Answer(kind, connected=True, error=str(error), asked_at=now)
            else:
                answer = Answer(kind, connected=True, items=tuple(items), asked_at=now)
            keep = KEEP if answer.error is None else KEEP_FAILURE
            self._kept[key] = _Kept(answer, now + keep, stamp)
            self._kept.move_to_end(key)
            while len(self._kept) > KEPT_RANGES:
                self._kept.popitem(last=False)
            return answer


def build_calendar_reader(context: AppContext) -> CalendarReader:
    return CalendarReader()


def get_calendar_reader(context: AppContext) -> CalendarReader:
    """The reader of this application (one instance)."""
    return context.service(build_calendar_reader)
