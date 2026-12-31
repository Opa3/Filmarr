"""What the converting does, one step at a time (job ``transcoding.run``).

One file is converted at a time. A step looks at it, or starts the next one; the files Tdarr has
replaced are taken in by Radarr or Sonarr alongside. See ``docs/verkleinern.md``.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from pathlib import PurePosixPath
from typing import Any, Protocol

from sqlalchemy import ColumnElement, and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.events import record
from filmarr.core.notifications.summary import local_zone
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.transcoding import TranscodingSettings, path_pairs
from filmarr.core.transcoding.discovery import (
    Found,
    find_episodes,
    find_movie,
    find_movies,
    find_series,
    store,
)
from filmarr.core.transcoding.rules import (
    check_result,
    in_window,
    is_torrent,
    map_path,
    options,
    with_container,
    within,
)
from filmarr.core.transcoding.torrents import (
    Downloads,
    lookup_downloads,
    queued_hashes,
    seed_wait,
    seeded_enough,
    why_keep,
)
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import LibraryItem, Title, TitleInstance, TitleKind
from filmarr.db.models.transcoding import (
    TranscodeExclusion,
    TranscodeItem,
    TranscodeState,
    TranscodeStatus,
)
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from filmarr.integrations.download_clients.base import download_key
from filmarr.integrations.managers.base import (
    MediaFile,
    MediaManager,
    Quality,
)
from filmarr.integrations.mediaserver.base import MediaServer
from filmarr.integrations.transcoder.base import FileProgress, FileState, Transcoder

logger = logging.getLogger(__name__)

DISCOVER_EVERY = timedelta(minutes=60)
DISCOVER_NEW_EVERY = timedelta(minutes=15)
"""While new downloads are converted, look for them this often."""
DISCOVER_NUDGED = timedelta(minutes=2)
"""Radarr or Sonarr reported something: look again, but not more often than this."""
RELEASE_EVERY = timedelta(minutes=5)
NOT_FOUND_AFTER = timedelta(minutes=3)
"""Tdarr still does not know a queued file: it cannot see it under that path."""
REPLACE_TIMEOUT = timedelta(minutes=30)
REFRESH_WAIT = timedelta(minutes=2)
REFRESH_TIMEOUT = timedelta(minutes=10)
MANAGER_TIMEOUT = timedelta(hours=1)

_UNFINISHED = (FileState.UNKNOWN, FileState.QUEUED, FileState.RUNNING)
"""A conversion in one of these states is given up when someone starts watching."""

OPEN_STATES = (
    TranscodeState.WAITING,
    TranscodeState.SEEDING,
    TranscodeState.RUNNING,
    TranscodeState.REPLACING,
)

REASONS = {
    "not_found": "Tdarr findet die Datei nicht (stimmen die Pfade?)",
    "outside_root": "die Datei liegt in keinem Medienordner",
    "tdarr_error": "Tdarr meldet einen Fehler",
    "cancelled": "in Tdarr abgebrochen",
    "no_encoder": "kein Encoder hat funktioniert",
    "no_result": "Tdarr hat kein Ergebnis geliefert",
    "duration": "die neue Datei ist anders lang als das Original",
    "too_large": "die neue Datei ist noch zu groß",
    "too_small": "die neue Datei ist zu klein geraten",
    "codec": "die neue Datei hat nicht das gewählte Videoformat",
    "audio_lost": "Tonspuren fehlen in der neuen Datei",
    "hdr": "HDR wurde nicht umgerechnet",
    "replace": "das Original konnte nicht ersetzt werden",
    "manager": "Radarr oder Sonarr haben nicht geantwortet",
}


class Services(Downloads, Protocol):
    """What the converting needs of ``filmarr.connections.Connections``."""

    def tdarr(self) -> AbstractAsyncContextManager[Transcoder]: ...

    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]: ...


@dataclass(frozen=True)
class Tick:
    busy: bool
    """Something is being converted or taken in: look again soon."""
    waiting: str | None = None
    """Why nothing is converted."""

    def summary(self) -> dict[str, object]:
        return {"busy": self.busy, "waiting": self.waiting}


Categories = Callable[[ConnectionConfig], Awaitable[list[str] | None]]


def _excluded() -> ColumnElement[bool]:
    return exists(
        select(TitleInstance.id)
        .join(TranscodeExclusion, TranscodeExclusion.title_id == TitleInstance.title_id)
        .where(
            TitleInstance.connection_id == TranscodeItem.connection_id,
            TitleInstance.service_id == TranscodeItem.service_id,
        )
    )


def _known() -> ColumnElement[bool]:
    """The title is in Filmarr's library, so a person could have excluded it."""
    return exists(
        select(TitleInstance.id).where(
            TitleInstance.connection_id == TranscodeItem.connection_id,
            TitleInstance.service_id == TranscodeItem.service_id,
        )
    )


def _same_size(a: int, b: int | None) -> bool:
    return b is not None and abs(a - b) <= max(1024 * 1024, b // 100)


def _unchanged(item: TranscodeItem, file: MediaFile) -> bool:
    """Whether ``file`` is still the one that was converted: not upgraded, not renamed."""
    return file.id == item.file_id and file.path == item.path


def named(item: TranscodeItem) -> str:
    return f"„{item.name}“ {item.label}".strip()


class Converter:
    """One per application (``jobs.handlers.transcoding.get_converter``)."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        services: Services,
        settings_store: SettingsStore,
        *,
        categories: Categories,
        clock: Callable[[], datetime] = utcnow,
        zone: Callable[[], tzinfo] = local_zone,
    ) -> None:
        self._session_factory = session_factory
        self._services = services
        self._settings_store = settings_store
        self._categories = categories
        self._clock = clock
        self._zone = zone
        self._lock = asyncio.Lock()
        self._nudged = False
        self._target: int | None = None
        self._released_at: datetime | None = None

    def nudge(self) -> None:
        """Radarr or Sonarr reported a change."""
        self._nudged = True

    @property
    def settings(self) -> TranscodingSettings:
        return self._settings_store.get(TranscodingSettings)

    # ---------------------------------------------------------------------------- the step

    async def tick(self) -> Tick:
        async with self._lock:
            return await self._tick()

    async def _tick(self) -> Tick:
        settings = self.settings
        if not settings.enabled:
            return await self._switched_off()
        now = self._clock()
        async with self._session_factory() as session:
            status = await session.get(TranscodeStatus, 1)
            if status is None:
                status = TranscodeStatus(id=1)
                session.add(status)
            if not settings.automatic_new:
                status.new_since = None
            elif status.new_since is None:
                status.new_since = now
            new_since, discovered_at = status.new_since, status.discovered_at
            await session.commit()

        waiting: str | None = None
        detail: str | None = None
        try:
            if await self._services.config(ServiceKind.TDARR) is None:
                waiting = "no_tdarr"
            else:
                if self._discovery_due(settings, discovered_at, now):
                    await self._discover(settings)
                    discovered_at = now
                    async with self._session_factory() as session:
                        row = await session.get(TranscodeStatus, 1)
                        if row is not None:
                            row.discovered_at = now
                        await session.commit()
                await self._finish_all()
                running = await self._items(TranscodeItem.state == TranscodeState.RUNNING)
                if running:
                    await self._watch(running[0], settings)
                if not await self._items(TranscodeItem.state == TranscodeState.RUNNING):
                    waiting = await self._start(settings, new_since)
                await self._release(settings, now)
        except UnreadableCredentialsError as error:
            waiting, detail = "credentials", str(error)
        except (IntegrationError, LookupError) as error:
            waiting, detail = "unreachable", str(error)
            logger.warning("Converting: %s", error)

        async with self._session_factory() as session:
            row = await session.get(TranscodeStatus, 1)
            if row is not None:
                row.waiting, row.detail, row.checked_at = waiting, detail, now
            await session.commit()
        return Tick(busy=await self._busy(), waiting=waiting)

    async def _switched_off(self) -> Tick:
        """Stop what runs and finish what was replaced. Writes nothing when there is nothing
        to do, as the job looks here every two minutes."""
        self._target = None  # switched on again, the files are read at once
        async with self._session_factory() as session:
            status = await session.get(TranscodeStatus, 1)
            if status is not None and (status.new_since or status.waiting or status.detail):
                status.new_since = None
                status.waiting = status.detail = None
                await session.commit()
        try:
            await self._stop_running("switched_off")
        except (IntegrationError, LookupError, UnreadableCredentialsError) as error:
            logger.warning("Converting: cannot stop the running file: %s", error)
        await self._finish_all()
        return Tick(busy=await self._busy())

    async def _busy(self) -> bool:
        return bool(
            await self._items(
                TranscodeItem.state.in_((TranscodeState.RUNNING, TranscodeState.REPLACING))
            )
        )

    async def _items(self, *where: ColumnElement[bool]) -> list[TranscodeItem]:
        async with self._session_factory() as session:
            query = select(TranscodeItem).where(*where).order_by(TranscodeItem.id)
            return list(await session.scalars(query))

    async def _update(self, item_id: int, **changes: object) -> None:
        async with self._session_factory() as session:
            row = await session.get(TranscodeItem, item_id)
            if row is None:
                return
            for name, value in changes.items():
                setattr(row, name, value)
            await session.commit()

    async def _fail(
        self,
        item: TranscodeItem,
        reason: str,
        *,
        detail: str | None = None,
        state: TranscodeState = TranscodeState.FAILED,
        size_after: int | None = None,
    ) -> None:
        now = self._clock()
        async with self._session_factory() as session:
            row = await session.get(TranscodeItem, item.id)
            if row is None:
                return
            row.state, row.reason, row.detail = state, reason, detail
            row.progress = row.eta = None
            row.requested_at = None
            row.finished_at = now
            row.size_after = size_after
            if state is TranscodeState.FAILED:
                record(
                    session,
                    "transcoding.failed",
                    f"{named(row)} wurde nicht verkleinert: {REASONS.get(reason, reason)}",
                    title_id=row.title_id,
                    connection_id=row.connection_id,
                    data={"item": row.id, "reason": reason},
                )
            await session.commit()

    async def _wait_again(self, item: TranscodeItem, reason: str | None) -> None:
        await self._update(
            item.id,
            state=TranscodeState.WAITING,
            reason=reason,
            progress=None,
            eta=None,
            queued_at=None,
            converted_at=None,
        )

    # --------------------------------------------------------------------------- discovery

    def _discovery_due(
        self, settings: TranscodingSettings, discovered_at: datetime | None, now: datetime
    ) -> bool:
        if discovered_at is None or self._target != settings.target_resolution:
            return True
        if self._nudged:
            every = DISCOVER_NUDGED
        elif settings.automatic_new:
            every = DISCOVER_NEW_EVERY
        else:
            every = DISCOVER_EVERY
        return now - discovered_at >= every

    async def _discover(self, settings: TranscodingSettings) -> None:
        self._nudged = False
        self._target = settings.target_resolution
        target = settings.target_resolution
        for kind, service in (
            (TitleKind.MOVIE, ServiceKind.RADARR),
            (TitleKind.SERIES, ServiceKind.SONARR),
        ):
            config = await self._services.config(service)
            if config is None:
                continue
            found: list[Found]
            try:
                if kind is TitleKind.MOVIE:
                    async with self._services.radarr() as radarr:
                        found = await find_movies(radarr, target)
                else:
                    async with self._services.sonarr() as sonarr:
                        found = await find_episodes(sonarr, target)
            except (IntegrationError, LookupError) as error:
                logger.warning("Converting: cannot read the files of %s: %s", config.name, error)
                continue
            async with self._session_factory() as session:
                await store(session, config.id, kind, found)
                await session.commit()

    async def discover_now(self) -> None:
        """Read all files again (the button on the page)."""
        async with self._lock:
            await self._discover(self.settings)
            async with self._session_factory() as session:
                row = await session.get(TranscodeStatus, 1)
                if row is not None:
                    row.discovered_at = self._clock()
                await session.commit()

    async def discover_title(self, title_id: int) -> None:
        """Read the files of one title again (the button on its page)."""
        async with self._lock:
            await self._discover_title(title_id)

    async def _discover_title(self, title_id: int) -> None:
        target = self.settings.target_resolution
        async with self._session_factory() as session:
            title = await session.get(Title, title_id)
            if title is None:
                return
            kind, name = title.kind, title.name
            instances = list(
                await session.execute(
                    select(TitleInstance.connection_id, TitleInstance.service_id).where(
                        TitleInstance.title_id == title_id
                    )
                )
            )
        service = ServiceKind.RADARR if kind is TitleKind.MOVIE else ServiceKind.SONARR
        config = await self._services.config(service)
        if config is None:
            return
        for connection_id, service_id in instances:
            if connection_id != config.id:
                continue
            if kind is TitleKind.MOVIE:
                async with self._services.radarr() as radarr:
                    found = await find_movie(radarr, service_id, target)
            else:
                async with self._services.sonarr() as sonarr:
                    found = await find_series(sonarr, service_id, name, target)
            async with self._session_factory() as session:
                await store(session, config.id, kind, found, service_id=service_id)
                await session.commit()

    # ------------------------------------------------------------------------- the running

    async def _watching(self) -> bool | None:
        """Whether someone watches something in Jellyfin. ``None``: nobody can say."""
        try:
            if await self._services.config(ServiceKind.JELLYFIN) is None:
                return None
            async with self._services.jellyfin() as jellyfin:
                return bool(await jellyfin.list_sessions())
        except (IntegrationError, LookupError) as error:
            logger.warning("Converting: cannot ask Jellyfin who watches: %s", error)
            return None

    async def _stop_running(self, reason: str) -> None:
        for item in await self._items(TranscodeItem.state == TranscodeState.RUNNING):
            if await self._services.config(ServiceKind.TDARR) is not None and item.tdarr_path:
                async with self._services.tdarr() as tdarr:
                    await tdarr.discard(item.tdarr_path)
            await self._wait_again(item, reason)

    async def _no_longer_wanted(self, item: TranscodeItem) -> str | None:
        """Why the running file must not be converted any more, if so."""
        async with self._session_factory() as session:
            connection = await session.get(Connection, item.connection_id)
            if connection is None or not connection.enabled:
                return "connection_off"
            excluded = await session.scalar(
                select(TranscodeItem.id).where(TranscodeItem.id == item.id, _excluded())
            )
            return "excluded" if excluded is not None else None

    async def _watch(self, item: TranscodeItem, settings: TranscodingSettings) -> None:
        now = self._clock()
        path = item.tdarr_path or ""
        stop = await self._no_longer_wanted(item)
        watching = stop is None and settings.pause_while_watching and await self._watching() is True
        async with self._services.tdarr() as tdarr:
            if stop is not None:
                await tdarr.discard(path)
                await self._wait_again(item, stop)
                return
            progress = await tdarr.progress(path)
            if watching and settings.stop_while_watching and progress.state in _UNFINISHED:
                await tdarr.discard(path)
                await self._wait_again(item, "streaming")
                return
            match progress.state:
                case FileState.UNKNOWN:
                    if now - (item.queued_at or now) > NOT_FOUND_AFTER:
                        await self._fail(item, "not_found", detail=path)
                case FileState.QUEUED:
                    await self._update(item.id, reason="queued", progress=None, eta=None)
                case FileState.RUNNING:
                    await self._update(
                        item.id,
                        reason=None,
                        progress=progress.percent,
                        eta=progress.eta,
                        encoder=progress.encoder or item.encoder,
                    )
                case FileState.NOT_REQUIRED:
                    reason = progress.reason or "small_enough"
                    if reason == "no_encoder":
                        await self._fail(item, reason)
                    else:
                        await self._fail(item, reason, state=TranscodeState.SKIPPED)
                case FileState.FAILED:
                    await self._fail(item, "tdarr_error", detail=progress.detail)
                case FileState.CANCELLED:
                    await self._fail(item, "cancelled")
                case FileState.DONE:
                    # Accepted by hand in Tdarr, or Filmarr stopped right after accepting.
                    size = progress.output.size_bytes if progress.output else None
                    await self._update(
                        item.id,
                        state=TranscodeState.REPLACING,
                        new_path=item.path,
                        size_after=size,
                        replaced_at=now,
                        progress=None,
                        eta=None,
                    )
                case FileState.READY:
                    if item.converted_at is None:
                        await self._converted(item, progress, now)
                    if watching:
                        # Finished: keep the copy, replace the original once nobody watches.
                        await self._update(item.id, reason="held", progress=None, eta=None)
                    else:
                        await self._replace(tdarr, item, progress, settings)

    async def _converted(self, item: TranscodeItem, progress: FileProgress, now: datetime) -> None:
        """Keep how long it took and how long the file plays, for the statistics."""
        original = progress.original
        await self._update(
            item.id,
            converted_at=now,
            duration_seconds=original.duration if original and original.duration > 0 else None,
        )

    async def _replace(
        self,
        tdarr: Transcoder,
        item: TranscodeItem,
        progress: FileProgress,
        settings: TranscodingSettings,
    ) -> None:
        """Let the converted copy replace the original, once it passed the check."""
        now = self._clock()
        path = item.tdarr_path or ""
        output = progress.output
        problem = check_result(progress.original, output, settings)
        if problem is not None or output is None:
            await tdarr.discard(path)
            await self._fail(
                item,
                problem or "no_result",
                state=TranscodeState.SKIPPED if problem == "bigger" else TranscodeState.FAILED,
                size_after=output.size_bytes if output else None,
            )
            return
        try:
            before = await self._protect(item, settings)
        except (IntegrationError, LookupError) as error:
            since = item.before.get("ready_since")
            if since and now - datetime.fromisoformat(since) > MANAGER_TIMEOUT:
                await tdarr.discard(path)
                await self._fail(item, "manager", detail=str(error))
            else:
                await self._update(
                    item.id,
                    reason="manager",
                    detail=str(error),
                    before={**item.before, "ready_since": since or now.isoformat()},
                )
            return
        if before is None:
            # Radarr or Sonarr have another file by now: keep theirs, throw the copy away.
            await tdarr.discard(path)
            await self._forget(item)
            return
        await self._update(
            item.id,
            state=TranscodeState.REPLACING,
            reason=None,
            detail=None,
            progress=None,
            eta=None,
            before=before,
            encoder=progress.encoder or item.encoder,
            new_path=with_container(item.path, output.container),
            size_after=output.size_bytes,
            replaced_at=now,
        )
        if not await tdarr.accept(path):
            await self._fail(item, "replace")

    async def _forget(self, item: TranscodeItem) -> None:
        """Drop the row of a file that was replaced or renamed and read the files again."""
        logger.info("Converting: %s has another file by now, it is read again", item.name)
        async with self._session_factory() as session:
            row = await session.get(TranscodeItem, item.id)
            if row is not None:
                await session.delete(row)
                await session.commit()
        self._target = None

    async def _protect(
        self, item: TranscodeItem, settings: TranscodingSettings
    ) -> dict[str, object] | None:
        """Keep Radarr or Sonarr from fetching the big version again: the title gets a profile
        that allows nothing above the target. Returns what to put back afterwards, or ``None``
        (and changes nothing) when the file that was converted is not theirs any more."""
        target = settings.target_resolution
        before: dict[str, object] = {
            key: value for key, value in item.before.items() if key != "ready_since"
        }
        quality: Quality | None = None
        if item.kind is TitleKind.MOVIE:
            async with self._services.radarr() as radarr:
                movie = await radarr.movie(item.service_id)
                if movie.file is None or not _unchanged(item, movie.file):
                    return None
                quality = movie.file.quality
                before["monitored"] = movie.monitored
                profile = movie.quality_profile_id
                if profile is not None:
                    capped = await radarr.cap_quality_profile(profile, target)
                    if capped != profile:
                        await radarr.set_quality_profile([item.service_id], capped)
        else:
            async with self._services.sonarr() as sonarr:
                series = await sonarr.series(item.service_id)
                held = [
                    episode
                    for episode in await sonarr.episodes(item.service_id, include_files=True)
                    if episode.file is not None and episode.file.id == item.file_id
                ]
                if not held or held[0].file is None or not _unchanged(item, held[0].file):
                    return None
                quality = held[0].file.quality
                before["episodes"] = [episode.id for episode in held if episode.monitored]
                profile = series.quality_profile_id
                if profile is not None:
                    capped = await sonarr.cap_quality_profile(profile, target)
                    if capped != profile:
                        await sonarr.set_quality_profile([item.service_id], capped)
        if quality is not None:
            before["quality"] = quality.model_dump(mode="json")
        return before

    # ----------------------------------------------------------------------- the replaced

    async def _finish_all(self) -> None:
        for item in await self._items(TranscodeItem.state == TranscodeState.REPLACING):
            try:
                await self._finish(item)
            except (IntegrationError, LookupError) as error:
                logger.warning("Converting: %s is not taken in yet: %s", item.name, error)
                if item.replaced_at and self._clock() - item.replaced_at > MANAGER_TIMEOUT:
                    await self._done(item, detail=str(error))

    async def _finish(self, item: TranscodeItem) -> None:
        """A step of taking a replaced file in: wait for Tdarr, let Radarr or Sonarr read it,
        put back what they knew, tell Jellyfin."""
        now = self._clock()
        replaced_at = item.replaced_at or now
        rescanned = item.before.get("rescanned")
        if rescanned is None:
            placed = await self._replaced(item)
            if placed is None:
                await self._fail(item, "replace")
            if not placed:
                if placed is False and now - replaced_at > REPLACE_TIMEOUT:
                    await self._fail(item, "replace")
                return
            async with self._manager(item.kind) as manager:
                await manager.rescan(item.service_id)
            await self._update(item.id, before={**item.before, "rescanned": now.isoformat()})
            return
        file = await self._manager_file(item)
        waited = now - datetime.fromisoformat(rescanned)
        if file is None and waited < REFRESH_TIMEOUT:
            return
        stale = (
            file is not None
            and file.id == item.file_id
            and not _same_size(file.size_bytes, item.size_after)
        )
        if stale and waited < REFRESH_WAIT:
            return
        await self._restore(item, file)
        await self._refresh_jellyfin(item)
        await self._done(item)

    async def _replaced(self, item: TranscodeItem) -> bool | None:
        """Whether Tdarr has put the converted file in place. ``None``: it could not."""
        if await self._services.config(ServiceKind.TDARR) is None:
            return False
        old = item.tdarr_path or ""
        new = with_container(old, PurePosixPath(item.new_path or "").suffix.lstrip("."))
        async with self._services.tdarr() as tdarr:
            progress = await tdarr.progress(old)
            if progress.state is FileState.READY:
                # Filmarr stopped between the decision and the call.
                await tdarr.accept(old)
                return False
            if new != old:
                progress = await tdarr.progress(new)
        if progress.state is FileState.FAILED:
            return None
        return progress.state in (FileState.DONE, FileState.NOT_REQUIRED)

    def _manager(self, kind: TitleKind) -> AbstractAsyncContextManager[MediaManager]:
        return self._services.radarr() if kind is TitleKind.MOVIE else self._services.sonarr()

    async def _manager_file(self, item: TranscodeItem) -> MediaFile | None:
        """The new file as Radarr or Sonarr know it, if they do."""
        if item.kind is TitleKind.MOVIE:
            async with self._services.radarr() as radarr:
                file = (await radarr.movie(item.service_id)).file
                return file if file is not None and file.path == item.new_path else None
        async with self._services.sonarr() as sonarr:
            return next(
                (
                    file
                    for file in await sonarr.episode_files(item.service_id)
                    if file.path == item.new_path
                ),
                None,
            )

    async def _restore(self, item: TranscodeItem, file: MediaFile | None) -> None:
        stored = item.before.get("quality")
        quality = Quality.model_validate(stored) if stored else None
        if item.kind is TitleKind.MOVIE:
            async with self._services.radarr() as radarr:
                if file is not None and quality is not None and file.quality != quality:
                    await radarr.set_file_quality(file.id, quality)
                movie = await radarr.movie(item.service_id)
                monitored = item.before.get("monitored")
                if monitored is not None and movie.monitored != monitored:
                    await radarr.set_monitored([item.service_id], monitored=bool(monitored))
            return
        async with self._services.sonarr() as sonarr:
            if file is not None and quality is not None and file.quality != quality:
                await sonarr.set_file_quality(file.id, quality)
            episodes = item.before.get("episodes")
            if episodes and item.new_path != item.path:
                await sonarr.set_episodes_monitored(episodes, monitored=True)

    async def _refresh_jellyfin(self, item: TranscodeItem) -> None:
        try:
            config = await self._services.config(ServiceKind.JELLYFIN)
            if config is None:
                return
            async with self._session_factory() as session:
                entries = list(
                    await session.scalars(
                        select(LibraryItem.item_id).where(
                            LibraryItem.connection_id == config.id,
                            LibraryItem.title_id == item.title_id,
                            LibraryItem.title_id.is_not(None),
                        )
                    )
                )
            async with self._services.jellyfin() as jellyfin:
                if entries and item.new_path == item.path:
                    for entry in entries:
                        await jellyfin.refresh_item(entry)
                elif not (await jellyfin.scan_state()).running:
                    await jellyfin.scan()
        except (IntegrationError, LookupError) as error:
            # Jellyfin looks at its folders by itself as well.
            logger.warning("Converting: cannot tell Jellyfin about %s: %s", item.name, error)

    async def _done(self, item: TranscodeItem, *, detail: str | None = None) -> None:
        saved = max(item.size_bytes - (item.size_after or item.size_bytes), 0)
        async with self._session_factory() as session:
            row = await session.get(TranscodeItem, item.id)
            if row is None:
                return
            row.state, row.reason, row.detail = TranscodeState.DONE, None, detail
            row.requested_at = None
            row.finished_at = self._clock()
            record(
                session,
                "transcoding.done",
                f"{named(row)} wurde verkleinert ({_amount(saved)} gespart)",
                title_id=row.title_id,
                connection_id=row.connection_id,
                data={"item": row.id, "saved_bytes": saved},
            )
            await session.commit()

    # -------------------------------------------------------------------------- the next

    async def _start(self, settings: TranscodingSettings, new_since: datetime | None) -> str | None:
        """Queue the next file. Returns why none was (``None``: one was)."""
        candidates, blocked = await self._candidates(settings, new_since)
        if not candidates:
            return blocked
        if settings.pause_while_watching:
            watching = await self._watching()
            if watching is None:
                return "jellyfin"
            if watching:
                return "streaming"
        async with self._services.tdarr() as tdarr:
            setup = await tdarr.setup()
            if setup.auto_accept:
                return "auto_accept"
            if setup.paused:
                return "tdarr_paused"
            now = self._clock()
            held: str | None = None
            for item in candidates:
                await self._lookup(item)
                if item.requested_at is None:
                    reason, until = await seed_wait(
                        self._services, item, settings.torrent_seed_hours, now
                    )
                    if reason is not None:
                        await self._update(
                            item.id,
                            state=TranscodeState.SEEDING,
                            reason=reason,
                            seed_until=until,
                        )
                        held = held or reason
                        continue
                if await self._queue(tdarr, item, settings):
                    return None
        return held or blocked

    async def _candidates(
        self, settings: TranscodingSettings, new_since: datetime | None
    ) -> tuple[list[TranscodeItem], str]:
        """The files that could be converted now, first the first, and else why there are
        none."""
        now = self._clock()
        ready = or_(
            TranscodeItem.state == TranscodeState.WAITING,
            and_(
                TranscodeItem.state == TranscodeState.SEEDING,
                or_(TranscodeItem.seed_until.is_(None), TranscodeItem.seed_until <= now),
            ),
        )
        kinds = []
        if settings.movies:
            kinds.append(TitleKind.MOVIE)
        if settings.series:
            kinds.append(TitleKind.SERIES)
        async with self._session_factory() as session:

            async def pick(*where: ColumnElement[bool], order: Any) -> list[TranscodeItem]:
                query = (
                    select(TranscodeItem)
                    .join(Connection, Connection.id == TranscodeItem.connection_id)
                    .where(Connection.enabled, ready, ~_excluded(), *where)
                    .order_by(order, TranscodeItem.id)
                    .limit(20)
                )
                return list(await session.scalars(query))

            automatic = and_(
                TranscodeItem.requested_at.is_(None),
                TranscodeItem.kind.in_(kinds),
                _known(),
            )
            found = await pick(
                TranscodeItem.requested_at.is_not(None), order=TranscodeItem.requested_at
            )
            is_new = TranscodeItem.added_at >= new_since if new_since else None
            if is_new is not None:
                found += await pick(automatic, is_new, order=TranscodeItem.added_at)
            blocked = "nothing"
            if settings.automatic_existing:
                existing = [automatic]
                if is_new is not None:
                    existing.append(or_(TranscodeItem.added_at.is_(None), ~is_new))
                if settings.window and not in_window(
                    now.astimezone(self._zone()).time(),
                    settings.window_start,
                    settings.window_end,
                ):
                    if await pick(*existing, order=TranscodeItem.id):
                        blocked = "window"
                else:
                    found += await pick(*existing, order=TranscodeItem.size_bytes.desc())
            elif new_since is None and not found:
                blocked = "manual"
            if not found and blocked == "nothing":
                waits = await session.scalar(
                    select(TranscodeItem.id)
                    .where(TranscodeItem.state == TranscodeState.SEEDING)
                    .limit(1)
                )
                if waits is not None:
                    blocked = "seeding"
        return found, blocked

    async def _lookup(self, item: TranscodeItem) -> None:
        if item.download_id is not None:
            return
        await lookup_downloads(self._services, item.kind, item.service_id, [item])
        await self._update(item.id, download_id=item.download_id, before=item.before)

    async def _roots(self, pairs: Sequence[tuple[str, str]]) -> list[str]:
        """The media folders of Radarr and Sonarr, as Tdarr sees them."""
        roots: list[str] = []
        for kind, service in (
            (TitleKind.MOVIE, ServiceKind.RADARR),
            (TitleKind.SERIES, ServiceKind.SONARR),
        ):
            if await self._services.config(service) is None:
                continue
            async with self._manager(kind) as manager:
                for folder in await manager.root_folders():
                    path = map_path(folder.path.rstrip("/") or "/", pairs)
                    if path not in roots:
                        roots.append(path)
        return roots

    async def _queue(
        self, tdarr: Transcoder, item: TranscodeItem, settings: TranscodingSettings
    ) -> bool:
        pairs = path_pairs(settings.path_map)
        roots = await self._roots(pairs)
        path = map_path(item.path, pairs)
        folder = max((root for root in roots if within(path, root)), key=len, default=None)
        if folder is None:
            await self._fail(item, "outside_root", detail=path)
            return False
        libraries = await tdarr.prepare(roots, options(settings), cache_path=settings.tdarr_cache)
        await tdarr.ensure_workers()
        await tdarr.queue(libraries[folder], path)
        await self._update(
            item.id,
            state=TranscodeState.RUNNING,
            reason="queued",
            detail=None,
            seed_until=None,
            progress=None,
            eta=None,
            encoder=None,
            tdarr_path=path,
            queued_at=self._clock(),
            converted_at=None,
            duration_seconds=None,
        )
        return True

    # ------------------------------------------------------------------------- torrents

    async def _release(self, settings: TranscodingSettings, now: datetime) -> None:
        """Take out the torrents whose files are all converted, and delete their files."""
        if not settings.delete_torrent:
            return
        if self._released_at and now - self._released_at < RELEASE_EVERY:
            return
        self._released_at = now
        config = await self._services.config(ServiceKind.QBITTORRENT)
        if config is None:
            return
        done = [
            item
            for item in await self._items(TranscodeItem.state == TranscodeState.DONE)
            if is_torrent(item.download_id)
            and item.before.get("torrent") not in ("removed", "gone")
        ]
        if not done:
            return
        # A season pack: know the downloads of the other episodes before judging it.
        titles = {(item.connection_id, item.service_id, item.kind) for item in done}
        for connection_id, service_id, kind in titles:
            unknown = await self._items(
                TranscodeItem.connection_id == connection_id,
                TranscodeItem.service_id == service_id,
                TranscodeItem.state.in_(OPEN_STATES),
                TranscodeItem.download_id.is_(None),
            )
            await lookup_downloads(self._services, kind, service_id, unknown)
            for item in unknown:
                await self._update(item.id, download_id=item.download_id, before=item.before)
        open_items = await self._items(
            TranscodeItem.state.in_(OPEN_STATES),
            TranscodeItem.download_id.is_not(None),
            ~_excluded(),
        )
        busy = {download_key(item.download_id or "") for item in open_items}
        for kind in {item.kind for item in done}:
            busy |= await queued_hashes(self._services, kind)
        groups: dict[str, list[TranscodeItem]] = {}
        for item in done:
            groups.setdefault(download_key(item.download_id or ""), []).append(item)
        categories = await self._categories(config)
        async with self._services.qbittorrent() as qbittorrent:
            torrents = await qbittorrent.downloads()
            by_hash = {download_key(torrent.download_id): torrent for torrent in torrents}
            for key, items in groups.items():
                if key in busy:
                    continue
                torrent = by_hash.get(key)
                if torrent is None:
                    await self._mark_torrent(items, "gone")
                    continue
                if not seeded_enough(torrent, settings.torrent_seed_hours)[0]:
                    continue
                paths = [path for item in items for path in (item.path, item.new_path) if path]
                keep = why_keep(torrent, torrents, paths, items, categories)
                if keep is not None:
                    await self._mark_torrent(items, keep, torrent.name)
                    continue
                if await qbittorrent.remove(
                    torrent.download_id, categories=[torrent.category], delete_files=True
                ):
                    await self._mark_torrent(items, "removed", torrent.name)

    async def _mark_torrent(
        self, items: Sequence[TranscodeItem], outcome: str, name: str | None = None
    ) -> None:
        """Note what became of the torrent; write it into the history once."""
        sentences = {
            "removed": "Der Torrent „{}“ wurde nach dem Verkleinern gelöscht",
            "shared": "Der Torrent „{}“ bleibt: ein anderer Torrent nutzt dieselben Dateien",
            "in_library": "Der Torrent „{}“ bleibt: seine Dateien sind die der Bibliothek",
            "category": "Der Torrent „{}“ bleibt: er gehört nicht zu Filmen oder Serien",
        }
        async with self._session_factory() as session:
            known = True
            for item in items:
                row = await session.get(TranscodeItem, item.id)
                if row is None:
                    continue
                known = known and row.before.get("torrent") == outcome
                row.before = {**row.before, "torrent": outcome}
            if not known and name is not None and outcome in sentences:
                record(
                    session,
                    "transcoding.torrent_removed"
                    if outcome == "removed"
                    else "transcoding.torrent_kept",
                    sentences[outcome].format(name),
                    title_id=items[0].title_id,
                    data={"reason": outcome},
                )
            await session.commit()


def _amount(size: int) -> str:
    if size >= 100_000_000:
        return f"{size / 1000**3:.1f} GB".replace(".", ",")
    return f"{round(size / 1000**2)} MB"
