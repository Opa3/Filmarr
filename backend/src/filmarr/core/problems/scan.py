"""How far the scan of Jellyfin is that somebody asked for ("Jellyfin scannen lassen").

Jellyfin has one scan of all its libraries and says for it: does it run, how far is it, when and
how did the last one end (``MediaServer.scan_state``). ``ScanWatch`` keeps what it said last, so
thirty interventions and three open browsers are one question every few seconds. ``progress_of``
reads from it where one intervention stands: the scan begins, runs, is over and Filmarr reads
what it brought, or everything is over and the title is still missing.

A scan that already runs is joined, not started again: Jellyfin would stop it and begin from the
start, so a second click (or the next of thirty interventions) would throw its progress away.

The job ``problems.scan`` (``jobs/handlers/problems.py``) looks while a scan runs, also when no
page is open, and reads Jellyfin's library as soon as it is over. What the watch remembers is
gone after a restart of Filmarr; the job is not, and the first look brings it back.
"""

import asyncio
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.db.base import utcnow
from filmarr.db.models.problems import Problem
from filmarr.integrations.base import IntegrationError
from filmarr.integrations.mediaserver.base import LibraryScan, MediaServer, ScanResult

from .options import Option

logger = logging.getLogger(__name__)

FRESH = timedelta(seconds=2)
"""Within this time what Jellyfin said last is the answer."""
STALE = timedelta(minutes=1)
"""A running scan nobody looked at for this long is not known to run any more."""
BEGINS_WITHIN = timedelta(minutes=1)
"""Jellyfin puts a scan into its queue; it shows as running a moment later."""
READING_TAKES = timedelta(minutes=5)
"""The longest an intervention waits for Filmarr to read the library after a scan."""
DETECTING_TAKES = timedelta(seconds=5)
"""After the library was read, ``problems.detect`` closes what the scan solved."""


class Phase(StrEnum):
    STARTING = "starting"
    """Asked for, Jellyfin has not begun yet."""
    RUNNING = "running"
    READING = "reading"
    """The scan is over, Filmarr reads what is there now."""
    OVER = "over"
    """Everything is over, and the intervention is still there."""


@dataclass(frozen=True)
class Progress:
    """Where the option of an intervention stands."""

    phase: Phase
    share: float | None = None
    """0.0 to 1.0 while it runs, if the service says so."""
    finished_at: datetime | None = None
    ok: bool | None = None
    """Once it is finished: it went through to the end."""


class Services(Protocol):
    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]: ...


class ScanWatch:
    """What Jellyfin said last about its scan. One per application (``Actions.scans``)."""

    def __init__(self, services: Services, *, clock: Callable[[], datetime] = utcnow) -> None:
        self._services = services
        self._clock = clock
        self._lock = asyncio.Lock()
        self._scan: LibraryScan | None = None
        self._asked_at: datetime | None = None
        self._started_at: datetime | None = None
        self._read_at: datetime | None = None
        self.wanted_since: datetime | None = None
        """Somebody asked for a scan and its end was not seen yet: the job has to look."""

    @property
    def started_at(self) -> datetime | None:
        """When this watch last had Jellyfin start a scan."""
        return self._started_at

    @staticmethod
    def asks(row: Problem) -> bool:
        """Whether a scan was asked for in ``row`` and the row still stands."""
        return row.action == Option.SCAN_LIBRARY and not row.action_error and row.closed_at is None

    def known(self) -> LibraryScan | None:
        """What Jellyfin said last, without asking. ``None``: nothing, or too long ago."""
        if self._scan is None or self._asked_at is None:
            return None
        if self._scan.running and self._clock() - self._asked_at > STALE:
            return None
        return self._scan

    async def look(self, *, fresh: timedelta = FRESH) -> LibraryScan | None:
        """Ask Jellyfin, unless it was asked within ``fresh``. ``None``: it does not say."""
        async with self._lock:
            if self._asked_at is not None and self._clock() - self._asked_at < fresh:
                return self._scan
            try:
                async with self._services.jellyfin() as jellyfin:
                    return await self._ask(jellyfin)
            except (IntegrationError, LookupError, TimeoutError, UnreadableCredentialsError) as exc:
                logger.info("The scan of Jellyfin cannot be read: %s", exc)
                self._keep(None)
                return None

    async def start(self, jellyfin: MediaServer) -> bool:
        """Have Jellyfin scan its libraries. ``True``: a scan was already on its way and goes
        on instead. Raises the errors of the adapter if the scan cannot be started."""
        async with self._lock:
            try:
                scan = await self._ask(jellyfin)
            except (IntegrationError, TimeoutError) as exc:
                # The scan itself matters more than its progress.
                logger.info("The scan of Jellyfin cannot be read: %s", exc)
                self._keep(None)
                scan = None
            now = self._clock()
            joined = (scan is not None and scan.running) or self._begins(scan, now)
            if not joined:
                await jellyfin.scan()
                self._started_at = now
                # What Jellyfin said before this no longer holds: the next look asks again.
                self._asked_at = now - FRESH
            self.wanted_since = self.wanted_since or now
            return joined

    def seen_to_the_end(self) -> None:
        """Filmarr has read the library after the scan (or gave up waiting for its end)."""
        self._read_at = self._clock()
        self.wanted_since = None

    def progress_of(self, row: Problem, now: datetime) -> Progress | None:
        """Where the scan stands that was asked for in ``row``. ``None``: no scan was, or
        Jellyfin does not say."""
        if not self.asks(row):
            return None
        scan = self.known()
        if scan is None or row.action_at is None:
            return None
        if scan.finished_at is None or scan.finished_at < row.action_at:
            if scan.running:
                return Progress(Phase.RUNNING, share=scan.progress)
            if self._read_at is not None and self._read_at >= row.action_at:
                # The clock of the server is behind, or it forgot the scan in a restart.
                over = now - self._read_at >= DETECTING_TAKES
                return Progress(Phase.OVER if over else Phase.READING, finished_at=self._read_at)
            return Progress(Phase.STARTING) if now - row.action_at < BEGINS_WITHIN else None
        ok = scan.result in (ScanResult.COMPLETED, None)
        if scan.running and not ok:
            # Stopped by somebody who had it begin again.
            return Progress(Phase.RUNNING, share=scan.progress)
        reading = ok and self._reads(scan.finished_at, now)
        return Progress(
            Phase.READING if reading else Phase.OVER, finished_at=scan.finished_at, ok=ok
        )

    def _reads(self, finished_at: datetime, now: datetime) -> bool:
        if self._read_at is not None and self._read_at >= finished_at:
            return now - self._read_at < DETECTING_TAKES
        return now - finished_at < READING_TAKES

    def _begins(self, scan: LibraryScan | None, now: datetime) -> bool:
        """Asked for a moment ago, and Jellyfin does not show it as running yet."""
        if self._started_at is None or now - self._started_at >= BEGINS_WITHIN:
            return False
        return scan is None or scan.finished_at is None or scan.finished_at < self._started_at

    async def _ask(self, jellyfin: MediaServer) -> LibraryScan:
        scan = await jellyfin.scan_state()
        self._keep(scan)
        return scan

    def _keep(self, scan: LibraryScan | None) -> None:
        self._scan = scan
        self._asked_at = self._clock()
