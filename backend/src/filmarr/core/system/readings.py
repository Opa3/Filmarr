"""What the services report about themselves, read once for everybody (FP-18.1).

Radarr, Sonarr, Prowlarr and Bazarr have health checks of their own; Radarr and Sonarr know
the free space of their root folders, Prowlarr which indexers it blocks, SABnzbd and
qBittorrent the free space where they write. The job ``problems.services`` reads all of it every
ten minutes with ``read_services``. The interventions (``core/problems/detect.py``) look for
causes in it, the page "System" shows it as it is (``get_readings``). So nobody asks a service
twice for the same thing.

A reading of one service is whole or failed: if one question fails, the service counts as not
asked and what it reported before stays where it is kept.
"""

import logging
from collections.abc import Collection, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from filmarr.context import AppContext
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from filmarr.integrations.download_clients.base import (
    ClientOverview,
    ConnectionState,
    DownloadClient,
)
from filmarr.integrations.indexers.base import HealthMessage as IndexerHealthMessage
from filmarr.integrations.indexers.base import IndexerInfo, IndexerManager
from filmarr.integrations.managers.base import DiskSpace, HealthMessage, MediaManager, RootFolder
from filmarr.integrations.subtitles.base import HealthIssue, SubtitleManager

logger = logging.getLogger(__name__)

HEALTH_KINDS = (ServiceKind.RADARR, ServiceKind.SONARR, ServiceKind.PROWLARR, ServiceKind.BAZARR)
"""The services with health checks of their own."""
CLIENT_KINDS = (ServiceKind.SABNZBD, ServiceKind.QBITTORRENT)
ALL_KINDS = (*HEALTH_KINDS, *CLIENT_KINDS)


class ServiceSource(Protocol):
    """Where the readings come from: the connections and adapters (``Connections`` is one)."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[Any]: ...


@dataclass(frozen=True)
class ServiceReading:
    """What one service said, or why it could not be asked."""

    kind: ServiceKind
    config: ConnectionConfig | None
    """``None`` only when the stored credentials could not be read."""
    error: str | None = None
    """Why the service could not be asked. Then everything else is empty."""
    health: tuple[HealthMessage | IndexerHealthMessage, ...] = ()
    """Radarr, Sonarr, Prowlarr: the lines of the health check, all levels."""
    issues: tuple[HealthIssue, ...] = ()
    """Bazarr: what it reports as wrong. Bazarr gives no level."""
    root_folders: tuple[RootFolder, ...] = ()
    disks: tuple[DiskSpace, ...] = ()
    """Radarr, Sonarr: every disk the service sees, for the size of a root folder."""
    indexers: tuple[IndexerInfo, ...] = ()
    """Prowlarr."""
    client: ClientOverview | None = None
    """SABnzbd, qBittorrent."""

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass(frozen=True)
class Readings:
    """One round of reading."""

    at: datetime
    services: tuple[ServiceReading, ...] = ()
    """In the order of the kinds that were read; only kinds with a connection."""
    absent: frozenset[ServiceKind] = field(default_factory=frozenset)
    """Kinds that were to be read but have no active connection."""

    def of(self, kind: ServiceKind) -> ServiceReading | None:
        return next((reading for reading in self.services if reading.kind is kind), None)


async def read_services(
    source: ServiceSource, *, now: datetime, kinds: Sequence[ServiceKind] = ALL_KINDS
) -> Readings:
    """Ask each of ``kinds`` once, one after the other."""
    readings: list[ServiceReading] = []
    absent: set[ServiceKind] = set()
    for kind in kinds:
        try:
            config = await source.config(kind)
        except Exception as error:  # unreadable credentials: the connection page says so
            readings.append(ServiceReading(kind, None, error=type(error).__name__))
            continue
        if config is None:
            absent.add(kind)
            continue
        readings.append(await _read(source, kind, config))
    return Readings(at=now, services=tuple(readings), absent=frozenset(absent))


async def _read(
    source: ServiceSource, kind: ServiceKind, config: ConnectionConfig
) -> ServiceReading:
    try:
        async with source.build(config) as adapter:
            return await _ask(kind, config, adapter)
    except (IntegrationError, TimeoutError) as error:
        return ServiceReading(kind, config, error=str(error))
    except Exception as error:
        if kind in HEALTH_KINDS:
            raise  # as before the readings were shared: a fault in Filmarr shows as a failed job
        # The free space of a download client must not keep the interventions from their work.
        logger.exception("Could not read %s", config.name)
        return ServiceReading(kind, config, error=type(error).__name__)


async def _ask(kind: ServiceKind, config: ConnectionConfig, adapter: Any) -> ServiceReading:
    if kind in (ServiceKind.RADARR, ServiceKind.SONARR):
        manager: MediaManager = adapter
        health = tuple(await manager.health())
        folders = tuple(await manager.root_folders())
        disks: tuple[DiskSpace, ...] = ()
        if any(folder.total_bytes is None for folder in folders):
            # Radarr names no size for a root folder; the disk it lies on has one. Only for
            # the bars on the page "System", so a failure here spoils nothing else.
            try:
                disks = tuple(await manager.disk_space())
            except IntegrationError as error:
                logger.info("%s names no disk sizes: %s", config.name, error)
        return ServiceReading(kind, config, health=health, root_folders=folders, disks=disks)
    if kind is ServiceKind.PROWLARR:
        prowlarr: IndexerManager = adapter
        return ServiceReading(
            kind,
            config,
            health=tuple(await prowlarr.health()),
            indexers=tuple(await prowlarr.indexers()),
        )
    if kind is ServiceKind.BAZARR:
        bazarr: SubtitleManager = adapter
        return ServiceReading(kind, config, issues=tuple(await bazarr.health()))
    client: DownloadClient = adapter
    return ServiceReading(kind, config, client=await client.overview())


def disk_of(path: str, disks: Collection[DiskSpace]) -> DiskSpace | None:
    """The disk a folder lies on: the one with the longest path that contains it."""
    best: DiskSpace | None = None
    for disk in disks:
        mount = disk.path.rstrip("/\\")
        inside = not mount or path == mount or path.startswith((f"{mount}/", f"{mount}\\"))
        if inside and (best is None or len(mount) > len(best.path.rstrip("/\\"))):
            best = disk
    return best


@dataclass(frozen=True, slots=True)
class Space:
    """Room left in a root folder of Radarr or Sonarr, or in a download client's folder."""

    path: str | None
    """The root folder; ``None`` for a download client, which names no folder."""
    free_bytes: int | None
    total_bytes: int | None
    """Size of the disk. ``None`` for qBittorrent and when the service does not say."""
    accessible: bool = True
    """The service can reach the root folder."""


def spaces(reading: ServiceReading) -> list[Space]:
    """Where the service keeps films and series, or its downloads, and how much room is left.

    Radarr names no size for a root folder: it gets the one of the disk it lies on.
    """
    found: list[Space] = []
    for folder in reading.root_folders:
        total, free = folder.total_bytes, folder.free_bytes
        if total is None and (disk := disk_of(folder.path, reading.disks)) is not None:
            total = disk.total_bytes
            free = free if free is not None else disk.free_bytes
        found.append(Space(folder.path, free, total or None, folder.accessible))
    client = reading.client
    if client is not None and client.free_space_bytes is not None:
        found.append(Space(None, client.free_space_bytes, client.total_space_bytes))
    return found


def _same_disk(one: Space, other: Space) -> bool:
    """Radarr and Sonarr name the same disk by different paths, so its size and the room left on
    it tell. The room may differ a little: the services were asked one after the other."""
    if one.total_bytes is None or one.total_bytes != other.total_bytes:
        return False
    if one.free_bytes is None or other.free_bytes is None:
        return one.free_bytes == other.free_bytes
    return abs(one.free_bytes - other.free_bytes) * 100 <= one.total_bytes


def _library_disks(readings: Readings | None, kinds: Collection[ServiceKind]) -> list[Space] | None:
    """The disks the root folders of ``kinds`` (Radarr, Sonarr) lie on, each once; ``None`` when
    a service was not read, could not be asked or names no size."""
    disks: list[Space] = []
    for kind in kinds:
        if readings is None:
            return None
        if kind in readings.absent:
            continue
        reading = readings.of(kind)
        if reading is None or not reading.ok:
            return None
        for space in spaces(reading):
            if not space.accessible:
                continue
            if space.total_bytes is None:
                return None
            if not any(_same_disk(space, disk) for disk in disks):
                disks.append(space)
    return disks


def library_capacity(readings: Readings | None, kinds: Collection[ServiceKind]) -> int | None:
    """Size of the disks the root folders of ``kinds`` (Radarr, Sonarr) lie on, each disk once.

    ``None`` when it is not known: nothing read yet, a service could not be asked or names no
    size. A share of too small a capacity would be wrong. A service without a connection and a
    root folder it cannot reach do not count.
    """
    disks = _library_disks(readings, kinds)
    return sum(disk.total_bytes or 0 for disk in disks or ()) or None


def library_space(
    readings: Readings | None, kinds: Collection[ServiceKind]
) -> tuple[int, int] | None:
    """Size of those disks and the room left on them; ``None`` also when one names no free
    room."""
    disks = _library_disks(readings, kinds)
    if not disks or any(disk.free_bytes is None for disk in disks):
        return None
    return (
        sum(disk.total_bytes or 0 for disk in disks),
        sum(disk.free_bytes or 0 for disk in disks),
    )


def clients_in_trouble(readings: Readings) -> bool:
    """A download client could not be asked, or has no network (VPN down, no news server).

    What Filmarr knows of its downloads is not worth much then: they stand still because of
    the client, not because of the release.
    """
    for reading in readings.services:
        if reading.kind not in CLIENT_KINDS:
            continue
        if not reading.ok:
            return True
        if reading.client is not None and reading.client.connection is ConnectionState.DISCONNECTED:
            return True
    return False


class LatestReadings:
    """The last round of reading, for the page "System" and ``/metrics``. Kept in memory: after a
    start the job reads again within seconds."""

    def __init__(self) -> None:
        self.latest: Readings | None = None
        self.clients_at_fault_at: datetime | None = None
        """When a round last found a download client out of reach or without network
        (``clients_in_trouble``). The healing of stuck downloads waits for it
        (``core/problems/heal.py``)."""

    def keep(self, readings: Readings) -> None:
        self.latest = readings
        if clients_in_trouble(readings):
            self.clients_at_fault_at = readings.at


def build_latest_readings(context: AppContext) -> LatestReadings:
    del context
    return LatestReadings()


def get_readings(context: AppContext) -> LatestReadings:
    """The readings of this application (one instance)."""
    return context.service(build_latest_readings)
