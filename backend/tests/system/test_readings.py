"""Reading what the services report about themselves, once for the interventions and the page
"System" (``core/system/readings.py``)."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import pytest

from filmarr.core.system.readings import (
    ALL_KINDS,
    HEALTH_KINDS,
    LatestReadings,
    Readings,
    ServiceReading,
    clients_in_trouble,
    disk_of,
    library_capacity,
    read_services,
)
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
)
from filmarr.integrations.download_clients.base import ClientOverview, ConnectionState
from filmarr.integrations.managers.base import DiskSpace, RootFolder
from tests.problems.fakes import NOW, FakeServices, config

GB = 1024**3


@dataclass
class FakeClient:
    answer: ClientOverview | Exception = field(
        default_factory=lambda: ClientOverview(
            free_space_bytes=200 * GB, total_space_bytes=400 * GB
        )
    )

    async def overview(self) -> ClientOverview:
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@dataclass
class Source(FakeServices):
    """The four services of the interventions and the two download clients."""

    sabnzbd_fake: FakeClient = field(default_factory=FakeClient)
    qbittorrent_fake: FakeClient = field(default_factory=FakeClient)
    unreadable: set[ServiceKind] = field(default_factory=set)
    asked: list[ServiceKind] = field(default_factory=list)

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        if kind in self.unreadable:
            raise ValueError("the key does not fit")
        return None if kind in self.missing else config(kind, list(ServiceKind).index(kind) + 1)

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[Any]:
        self.asked.append(config.kind)
        clients = {
            ServiceKind.SABNZBD: self.sabnzbd_fake,
            ServiceKind.QBITTORRENT: self.qbittorrent_fake,
        }
        if config.kind in clients:
            return _yield(clients[config.kind])
        return super().build(config)


@asynccontextmanager
async def _yield(adapter: Any) -> AsyncIterator[Any]:
    yield adapter


async def test_every_service_is_asked_once_and_absent_kinds_are_named() -> None:
    source = Source(missing={ServiceKind.QBITTORRENT})

    readings = await read_services(source, now=NOW)

    assert source.asked == [kind for kind in ALL_KINDS if kind is not ServiceKind.QBITTORRENT]
    assert readings.at == NOW
    assert readings.absent == {ServiceKind.QBITTORRENT}
    assert [reading.kind for reading in readings.services] == source.asked
    assert all(reading.ok for reading in readings.services)
    sabnzbd = readings.of(ServiceKind.SABNZBD)
    assert sabnzbd is not None and sabnzbd.client is not None
    assert sabnzbd.client.free_space_bytes == 200 * GB


async def test_the_disk_of_a_root_folder_is_asked_only_when_the_folder_has_no_size() -> None:
    source = Source()
    source.radarr_fake.folders = [RootFolder(id=1, path="/movies", accessible=True, free_bytes=GB)]
    source.radarr_fake.disks = [DiskSpace(path="/movies", free_bytes=GB, total_bytes=10 * GB)]
    source.sonarr_fake.folders = [
        RootFolder(id=1, path="/tv", accessible=True, free_bytes=GB, total_bytes=4 * GB)
    ]
    source.sonarr_fake.disks = [DiskSpace(path="/tv", free_bytes=GB, total_bytes=99 * GB)]

    readings = await read_services(source, now=NOW, kinds=HEALTH_KINDS)

    radarr, sonarr = readings.of(ServiceKind.RADARR), readings.of(ServiceKind.SONARR)
    assert radarr is not None and [disk.path for disk in radarr.disks] == ["/movies"]
    assert sonarr is not None and sonarr.disks == ()


async def test_a_download_client_that_fails_spoils_nothing_else() -> None:
    source = Source()
    source.sabnzbd_fake.answer = IntegrationUnavailableError("SABnzbd: connection refused")
    source.qbittorrent_fake.answer = KeyError("free_space_on_disk")

    readings = await read_services(source, now=NOW)

    sabnzbd, qbittorrent = readings.of(ServiceKind.SABNZBD), readings.of(ServiceKind.QBITTORRENT)
    assert sabnzbd is not None and sabnzbd.error == "SABnzbd: connection refused"
    assert qbittorrent is not None and qbittorrent.error == "KeyError"
    for kind in HEALTH_KINDS:
        reading = readings.of(kind)
        assert reading is not None and reading.ok


async def test_a_fault_in_a_health_reading_still_fails_the_job() -> None:
    """As before the readings were shared: a bug shows as a failed job, not as "not asked"."""
    source = Source()

    async def broken() -> list[RootFolder]:
        raise KeyError("path")

    source.radarr_fake.root_folders = broken  # type: ignore[method-assign]

    with pytest.raises(KeyError):
        await read_services(source, now=NOW)


async def test_unreadable_credentials_count_as_not_asked() -> None:
    readings = await read_services(Source(unreadable={ServiceKind.BAZARR}), now=NOW)

    bazarr = readings.of(ServiceKind.BAZARR)
    assert bazarr is not None
    assert (bazarr.config, bazarr.error) == (None, "ValueError")


async def test_failing_disk_sizes_leave_the_rest_of_the_reading() -> None:
    source = Source()
    source.radarr_fake.folders = [RootFolder(id=1, path="/movies", accessible=True, free_bytes=GB)]

    async def refused() -> list[DiskSpace]:
        raise IntegrationResponseError("Radarr: 500")

    source.radarr_fake.disk_space = refused  # type: ignore[method-assign]

    readings = await read_services(source, now=NOW, kinds=(ServiceKind.RADARR,))

    radarr = readings.of(ServiceKind.RADARR)
    assert radarr is not None and radarr.ok
    assert (len(radarr.root_folders), radarr.disks) == (1, ())


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/srv/media/movies", "/srv/media"),
        ("/srv/media", "/srv/media"),
        ("/srv/mediathek", "/"),
        ("/data", "/"),
        ("D:\\Filme", "D:\\"),
    ],
)
def test_a_folder_lies_on_the_disk_with_the_longest_path(path: str, expected: str) -> None:
    disks = [
        DiskSpace(path=disk, free_bytes=1, total_bytes=2)
        for disk in ("/", "/srv/media", "/srv/media/other", "D:\\")
    ]

    found = disk_of(path, disks)

    assert found is not None and found.path == expected


def test_no_disk_when_none_contains_the_folder() -> None:
    assert disk_of("/movies", [DiskSpace(path="/tv", free_bytes=1, total_bytes=2)]) is None


def test_the_latest_round_is_kept() -> None:
    kept = LatestReadings()
    assert kept.latest is None

    kept.keep(Readings(at=NOW))

    assert kept.latest == Readings(at=NOW)


def reading(kind: ServiceKind, **fields: Any) -> ServiceReading:
    return ServiceReading(kind, None, **fields)


@pytest.mark.parametrize(
    ("services", "trouble"),
    [
        ((), False),
        ((reading(ServiceKind.SABNZBD, client=ClientOverview()),), False),
        (
            (
                reading(
                    ServiceKind.QBITTORRENT,
                    client=ClientOverview(connection=ConnectionState.CONNECTED),
                ),
                reading(
                    ServiceKind.SABNZBD,
                    client=ClientOverview(connection=ConnectionState.FIREWALLED),
                ),
            ),
            False,
        ),
        ((reading(ServiceKind.SABNZBD, error="timed out"),), True),
        (
            (
                reading(
                    ServiceKind.QBITTORRENT,
                    client=ClientOverview(connection=ConnectionState.DISCONNECTED),
                ),
            ),
            True,
        ),
        # Radarr and the others are not download clients: their trouble is another story.
        ((reading(ServiceKind.RADARR, error="refused"),), False),
    ],
    ids=["none", "unknown", "connected or firewalled", "unreachable", "no network", "radarr"],
)
def test_a_download_client_in_trouble_is_one_that_is_away_or_without_network(
    services: tuple[ServiceReading, ...], trouble: bool
) -> None:
    assert clients_in_trouble(Readings(at=NOW, services=services)) is trouble


def test_no_client_has_been_in_trouble_at_first() -> None:
    kept = LatestReadings()
    kept.keep(Readings(at=NOW))

    assert kept.clients_at_fault_at is None


def test_the_last_time_a_client_was_in_trouble_is_kept_after_it_is_well_again() -> None:
    kept = LatestReadings()
    kept.keep(Readings(at=NOW - timedelta(hours=3)))
    kept.keep(
        Readings(
            at=NOW - timedelta(hours=2),
            services=(reading(ServiceKind.SABNZBD, error="timed out"),),
        )
    )
    kept.keep(Readings(at=NOW - timedelta(hours=1)))
    assert (kept.latest, kept.clients_at_fault_at) == (
        Readings(at=NOW - timedelta(hours=1)),
        NOW - timedelta(hours=2),
    )

    kept.keep(
        Readings(
            at=NOW,
            services=(
                reading(
                    ServiceKind.QBITTORRENT,
                    client=ClientOverview(connection=ConnectionState.DISCONNECTED),
                ),
            ),
        )
    )
    assert kept.clients_at_fault_at == NOW


TB = 1024 * GB
MANAGERS = (ServiceKind.RADARR, ServiceKind.SONARR)


def _manager(kind: ServiceKind, *folders: RootFolder, error: str | None = None) -> ServiceReading:
    return ServiceReading(kind, config(kind), error=error, root_folders=folders)


def _root(path: str, free: int | None, total: int | None, accessible: bool = True) -> RootFolder:
    return RootFolder(id=1, path=path, accessible=accessible, free_bytes=free, total_bytes=total)


def _round(*services: ServiceReading) -> Readings:
    absent = frozenset(MANAGERS) - {reading.kind for reading in services}
    return Readings(at=NOW, services=services, absent=absent)


def test_a_disk_films_and_series_share_counts_once() -> None:
    readings = _round(
        _manager(
            ServiceKind.RADARR,
            _root("/data/movies", 900 * GB, 4 * TB),
            _root("/data/movies-4k", 900 * GB, 4 * TB),
        ),
        # A download went on between the two questions.
        _manager(ServiceKind.SONARR, _root("/tv", 899 * GB, 4 * TB)),
    )

    assert library_capacity(readings, MANAGERS) == 4 * TB


def test_disks_of_the_same_size_but_not_as_full_are_two() -> None:
    readings = _round(
        _manager(ServiceKind.RADARR, _root("/movies", 900 * GB, 4 * TB)),
        _manager(ServiceKind.SONARR, _root("/tv", 2 * TB, 4 * TB)),
    )

    assert library_capacity(readings, MANAGERS) == 8 * TB
    assert library_capacity(readings, [ServiceKind.SONARR]) == 4 * TB


def test_the_capacity_is_unknown_unless_every_service_named_it() -> None:
    radarr = _manager(ServiceKind.RADARR, _root("/movies", 900 * GB, 4 * TB))
    silent = _manager(ServiceKind.SONARR, error="timeout")
    nameless = _manager(ServiceKind.SONARR, _root("/tv", 38 * GB, None))

    assert library_capacity(None, MANAGERS) is None
    assert library_capacity(_round(radarr, silent), MANAGERS) is None
    assert library_capacity(_round(radarr, nameless), MANAGERS) is None
    assert library_capacity(_round(), MANAGERS) is None


def test_absent_services_and_unreachable_folders_do_not_count() -> None:
    radarr = _manager(
        ServiceKind.RADARR,
        _root("/movies", 900 * GB, 4 * TB),
        _root("/old", None, None, accessible=False),
    )

    assert library_capacity(_round(radarr), MANAGERS) == 4 * TB
