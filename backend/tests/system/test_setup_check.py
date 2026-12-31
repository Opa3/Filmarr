"""The check of the whole set-up on one click (``core/system/setup_check.py``).

The services are plain objects that answer what a test gives them. What is checked is which
lines come out, with which state, and that one part failing by itself spoils nothing else.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

import httpx
from fastapi import FastAPI

from filmarr.core.connections.state import CheckOutcome
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.setup_check import (
    Area,
    CheckStatus,
    Finding,
    SetupChecker,
    SetupReport,
)
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationUnavailableError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.download_clients.base import ClientOverview, ConnectionState
from filmarr.integrations.managers.base import (
    DiskSpace,
    DownloadProtocol,
    HealthLevel,
    HealthMessage,
    ManagerDownloadClient,
    Page,
    QueueItem,
    RootFolder,
)

GB = 1024**3
NOW = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)


@dataclass
class FakeService:
    """Any of the eight services, as far as the check asks it."""

    version: str = "5.0"
    answer: ServiceStatus | Exception | None = None
    health_lines: list[HealthMessage] = field(default_factory=list)
    folders: list[RootFolder] = field(default_factory=list)
    disks: list[DiskSpace] = field(default_factory=list)
    clients: list[ManagerDownloadClient] = field(default_factory=list)
    items: list[QueueItem] = field(default_factory=list)
    clients_error: Exception | None = None
    queue_error: Exception | None = None
    overview_answer: ClientOverview = field(
        default_factory=lambda: ClientOverview(
            free_space_bytes=500 * GB, total_space_bytes=900 * GB
        )
    )
    asked: int = 0

    async def status(self) -> ServiceStatus:
        self.asked += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer or ServiceStatus(ok=True, version=self.version)

    async def health(self) -> list[HealthMessage]:
        return list(self.health_lines)

    async def root_folders(self) -> list[RootFolder]:
        return list(self.folders)

    async def disk_space(self) -> list[DiskSpace]:
        return list(self.disks)

    async def download_clients(self) -> list[ManagerDownloadClient]:
        if self.clients_error is not None:
            raise self.clients_error
        return list(self.clients)

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> Page[QueueItem]:
        if self.queue_error is not None:
            raise self.queue_error
        start = (page - 1) * page_size
        return Page(
            items=tuple(self.items[start : start + page_size]),
            page=page,
            page_size=page_size,
            total=len(self.items),
        )

    async def overview(self) -> ClientOverview:
        return self.overview_answer


def entry(
    name: str = "qBittorrent",
    category: str | None = "radarr",
    *,
    kind: ServiceKind | None = ServiceKind.QBITTORRENT,
    implementation: str = "QBittorrent",
    enabled: bool = True,
) -> ManagerDownloadClient:
    return ManagerDownloadClient(
        id=1,
        name=name,
        implementation=implementation,
        kind=kind,
        protocol=DownloadProtocol.TORRENT,
        enabled=enabled,
        category=category,
    )


def download(
    number: int, *, title: str = "", movie: int | None = 1, series: int | None = None
) -> QueueItem:
    return QueueItem(
        id=number,
        download_id=f"HASH{number}",
        title=title or f"Release {number}",
        movie_id=movie,
        series_id=series,
        download_client="qBittorrent",
        protocol=DownloadProtocol.TORRENT,
    )


@dataclass
class Source:
    """What ``Connections`` is to the check."""

    services: dict[ServiceKind, FakeService]
    options: dict[ServiceKind, dict[str, Any]] = field(default_factory=dict)
    unreadable: set[ServiceKind] = field(default_factory=set)

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        if kind in self.unreadable:
            raise ValueError("the key does not fit")
        if kind not in self.services:
            return None
        return ConnectionConfig(
            id=list(ServiceKind).index(kind) + 1,
            kind=kind,
            name=_NAMES[kind],
            base_url=f"http://{kind.value}",
            options=self.options.get(kind, {}),
        )

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[Any]:
        return _yield(self.services[config.kind])


_NAMES = {
    ServiceKind.RADARR: "Radarr",
    ServiceKind.SONARR: "Sonarr",
    ServiceKind.SEERR: "Seerr",
    ServiceKind.JELLYFIN: "Jellyfin",
    ServiceKind.BAZARR: "Bazarr",
    ServiceKind.SABNZBD: "SABnzbd",
    ServiceKind.QBITTORRENT: "qBittorrent",
    ServiceKind.PROWLARR: "Prowlarr",
}


@asynccontextmanager
async def _yield(adapter: Any) -> AsyncIterator[Any]:
    yield adapter


class FixedSettings:
    def __init__(self, free_gb: int = 50) -> None:
        self.free_gb = free_gb

    def get(self, section: type[ProblemSettings]) -> ProblemSettings:
        return section(disk_free_min_gb=self.free_gb)


def world() -> dict[ServiceKind, FakeService]:
    """Everything connected and as it should be."""
    folder = RootFolder(id=1, path="/data/movies", accessible=True, free_bytes=800 * GB)
    shows = RootFolder(id=1, path="/data/tv", accessible=True, free_bytes=700 * GB)
    return {
        ServiceKind.RADARR: FakeService(
            folders=[folder],
            clients=[entry(category="radarr")],
            items=[download(1), download(2)],
        ),
        ServiceKind.SONARR: FakeService(
            folders=[shows],
            clients=[entry(category="tv-sonarr")],
            items=[download(3, movie=None, series=7)],
        ),
        ServiceKind.SABNZBD: FakeService(),
        ServiceKind.QBITTORRENT: FakeService(),
        ServiceKind.SEERR: FakeService(),
        ServiceKind.JELLYFIN: FakeService(),
        ServiceKind.BAZARR: FakeService(),
        ServiceKind.PROWLARR: FakeService(),
    }


def checker(
    services: dict[ServiceKind, FakeService] | None = None,
    *,
    options: dict[ServiceKind, dict[str, Any]] | None = None,
    unreadable: set[ServiceKind] | None = None,
    free_gb: int = 50,
    timeout: float = 5.0,
) -> SetupChecker:
    source = Source(
        world() if services is None else services,
        options=options or {},
        unreadable=unreadable or set(),
    )
    return SetupChecker(
        source,
        cast(SettingsStore, FixedSettings(free_gb)),
        clock=lambda: NOW,
        timeout=timeout,
        reading_timeout=timeout * 4,
    )


def lines(report: SetupReport) -> dict[str, Finding]:
    found = {finding.id: finding for finding in report.findings}
    assert len(found) == len(report.findings), "an id stands twice"
    return found


def troubles(report: SetupReport) -> dict[str, CheckStatus]:
    return {
        finding.id: finding.status
        for finding in report.findings
        if finding.status in (CheckStatus.WARNING, CheckStatus.ERROR)
    }


# ------------------------------------------------------------------------- a good set-up


async def test_a_set_up_that_fits_is_all_green() -> None:
    report = await checker().run()

    assert report.checked_at == NOW
    assert report.status is CheckStatus.OK
    assert troubles(report) == {}
    found = lines(report)
    for kind in ServiceKind:
        if kind is not ServiceKind.TDARR:
            assert found[f"connection.{kind.value}"].status is CheckStatus.OK
    assert "connection.tdarr" not in found  # an add-on is not reported as missing
    assert found["connection.radarr"].message == "Erreichbar, Version 5.0."
    assert found["category.radarr.qbittorrent.category"].status is CheckStatus.OK
    assert found["category.radarr.qbittorrent.unmatched"].message == (
        "Alle 2 Downloads gehören zu Filmen von Radarr."
    )
    assert found["category.sonarr.qbittorrent.unmatched"].status is CheckStatus.OK
    assert found["path.root.radarr"].message.startswith("1 Stammordner, alle erreichbar.")
    assert found["path.space.qbittorrent"].status is CheckStatus.OK
    assert {finding.area for finding in report.findings} == set(Area)


async def test_every_service_is_asked_and_nothing_is_stored_or_changed() -> None:
    services = world()

    await checker(services).run()

    assert all(service.asked == 1 for service in services.values())


async def test_the_last_result_is_kept_for_the_page() -> None:
    check = checker()
    assert check.latest is None

    report = await check.run()

    assert check.latest is report


# ----------------------------------------------------------------------- the connections


async def test_a_refused_key_and_an_unreachable_service_are_errors_with_what_to_do() -> None:
    services = world()
    services[ServiceKind.RADARR].answer = ServiceStatus(
        ok=False, message="Radarr: the API key was refused (HTTP 401)", auth_failed=True
    )
    services[ServiceKind.SEERR].answer = ServiceStatus(
        ok=False, message="Seerr: connection refused"
    )
    services[ServiceKind.JELLYFIN].answer = RuntimeError("boom")

    found = lines(await checker(services).run())

    refused = found["connection.radarr"]
    assert refused.status is CheckStatus.ERROR
    assert "lässt Filmarr nicht herein" in refused.message
    assert refused.hint is not None and "API-Key" in refused.hint
    assert refused.link == "/settings/connections"
    down = found["connection.seerr"]
    assert down.status is CheckStatus.ERROR
    assert down.message == "Nicht erreichbar: Seerr: connection refused"
    assert down.hint is not None and "http://seerr:5055" in down.hint
    assert (
        found["connection.jellyfin"].message
        == "Nicht erreichbar: die Prüfung schlug fehl (RuntimeError)"
    )


async def test_a_service_that_does_not_answer_counts_as_not_reachable() -> None:
    services = world()

    async def forever() -> ServiceStatus:
        await asyncio.sleep(60)
        raise AssertionError("unreachable")

    services[ServiceKind.BAZARR].status = forever  # type: ignore[method-assign]

    found = lines(await checker(services, timeout=0.05).run())

    assert found["connection.bazarr"].status is CheckStatus.ERROR
    assert "keine Antwort" in found["connection.bazarr"].message
    assert found["connection.radarr"].status is CheckStatus.OK


async def test_without_radarr_and_sonarr_there_is_one_error_instead_of_two_gaps() -> None:
    services = world()
    del services[ServiceKind.RADARR], services[ServiceKind.SONARR]

    report = await checker(services).run()

    found = lines(report)
    assert found["connection.managers"].status is CheckStatus.ERROR
    assert "connection.radarr" not in found and "connection.sonarr" not in found
    assert report.status is CheckStatus.ERROR


async def test_one_of_radarr_and_sonarr_is_enough() -> None:
    services = world()
    del services[ServiceKind.SONARR]

    found = lines(await checker(services).run())

    assert "connection.managers" not in found
    assert found["connection.sonarr"].status is CheckStatus.SKIPPED
    assert "keine Serien" in found["connection.sonarr"].message


async def test_without_a_download_client_filmarr_sees_no_progress() -> None:
    services = world()
    del services[ServiceKind.SABNZBD], services[ServiceKind.QBITTORRENT]

    found = lines(await checker(services).run())

    line = found["connection.download_client"]
    assert line.status is CheckStatus.WARNING
    assert line.hint is not None and "Fortschritt" in line.hint
    assert "connection.qbittorrent" not in found


async def test_the_optional_services_are_skipped_with_what_is_missing_without_them() -> None:
    services = world()
    del services[ServiceKind.SEERR], services[ServiceKind.JELLYFIN]
    del services[ServiceKind.BAZARR], services[ServiceKind.PROWLARR]

    report = await checker(services).run()

    found = lines(report)
    for kind in ("seerr", "jellyfin", "bazarr", "prowlarr"):
        assert found[f"connection.{kind}"].status is CheckStatus.SKIPPED
        assert "Ohne" in found[f"connection.{kind}"].message
    assert report.status is CheckStatus.OK


async def test_credentials_that_do_not_belong_to_the_key_are_an_error() -> None:
    found = lines(await checker(unreadable={ServiceKind.QBITTORRENT}).run())

    line = found["connection.qbittorrent"]
    assert line.status is CheckStatus.ERROR
    assert "entschlüsseln" in line.message
    # It counts as there, so the lack of a client is not what is reported.
    assert "connection.download_client" not in found


async def test_a_download_client_without_network_is_named() -> None:
    services = world()
    services[ServiceKind.QBITTORRENT].overview_answer = ClientOverview(
        free_space_bytes=500 * GB, connection=ConnectionState.DISCONNECTED
    )

    found = lines(await checker(services).run())

    line = found["connection.network.qbittorrent"]
    assert line.status is CheckStatus.WARNING
    assert line.hint is not None and "VPN" in line.hint


# ---------------------------------------------------------- the categories of the clients


async def test_audiobooks_in_the_category_of_radarr_are_found() -> None:
    """The case that made the check: 71 downloads of AudioARR in ``radarr``."""
    services = world()
    services[ServiceKind.RADARR].items = [
        *[download(number) for number in range(1, 7)],
        *[download(100 + number, title=f"Hörbuch {number}", movie=None) for number in range(1, 72)],
        # Sonarr lists a download once per episode; here it is one download all the same.
        download(100 + 1, title="Hörbuch 1", movie=None),
    ]

    report = await checker(services).run()

    line = lines(report)["category.radarr.qbittorrent.unmatched"]
    assert line.status is CheckStatus.ERROR
    assert line.subject == "Radarr → qBittorrent: Downloads"
    assert line.message == (
        "In der Kategorie „radarr“ von qBittorrent liegen 71 von 77 Downloads, die Radarr "
        "keinem Film zuordnen kann."
    )
    assert line.hint is not None
    assert "AudioARR" in line.hint and "eigene Kategorie" in line.hint
    assert "Download entfernen" in line.hint
    assert line.examples == tuple(f"Hörbuch {number}" for number in range(1, 6))
    assert report.status is CheckStatus.ERROR
    # Sonarr and the rest are fine.
    assert troubles(report) == {"category.radarr.qbittorrent.unmatched": CheckStatus.ERROR}


async def test_for_sonarr_a_download_without_a_series_is_one_it_cannot_match() -> None:
    services = world()
    services[ServiceKind.SONARR].items = [
        download(1, movie=None, series=7),
        download(2, title="Foreign.Audiobook", movie=None, series=None),
    ]

    found = lines(await checker(services).run())

    line = found["category.sonarr.qbittorrent.unmatched"]
    assert line.status is CheckStatus.ERROR
    assert line.message == (
        "In der Kategorie „tv-sonarr“ von qBittorrent liegt 1 von 2 Downloads, den Sonarr keiner "
        "Serie zuordnen kann."
    )
    assert line.examples == ("Foreign.Audiobook",)


async def test_held_back_downloads_without_an_id_are_not_counted() -> None:
    services = world()
    services[ServiceKind.RADARR].items = [
        QueueItem(id=9, download_id=None, title="Waits for its delay", movie_id=None),
        download(1),
    ]

    found = lines(await checker(services).run())

    assert found["category.radarr.qbittorrent.unmatched"].message == (
        "Der Download gehört zu einem Film von Radarr."
    )


async def test_radarr_and_sonarr_must_not_share_a_category() -> None:
    services = world()
    services[ServiceKind.SONARR].clients = [entry(category="Radarr")]

    report = await checker(services).run()

    found = lines(report)
    for manager, other in (("radarr", "Sonarr"), ("sonarr", "Radarr")):
        line = found[f"category.{manager}.qbittorrent.shared"]
        assert line.status is CheckStatus.ERROR
        assert other in line.message and "„" in line.message
    assert "category.radarr.qbittorrent.category" not in found


async def test_a_client_without_a_category_sees_every_download() -> None:
    services = world()
    services[ServiceKind.RADARR].clients = [entry(category=None)]

    found = lines(await checker(services).run())

    line = found["category.radarr.qbittorrent.empty"]
    assert line.status is CheckStatus.WARNING
    assert "alle Downloads" in line.message
    assert line.hint is not None and "radarr" in line.hint


async def test_a_category_that_belongs_to_another_application_is_a_slip() -> None:
    services = world()
    services[ServiceKind.SONARR].clients = [entry(category="AudioARR")]

    found = lines(await checker(services).run())

    line = found["category.sonarr.qbittorrent.foreign"]
    assert line.status is CheckStatus.WARNING
    assert "AudioARR gehört" in line.message


async def test_a_client_that_filmarr_cannot_read_or_is_not_connected_to_is_named() -> None:
    services = world()
    del services[ServiceKind.SABNZBD]
    services[ServiceKind.RADARR].clients = [
        entry("SABnzbd", "movies", kind=ServiceKind.SABNZBD, implementation="Sabnzbd"),
        entry("Transmission", "radarr", kind=None, implementation="Transmission"),
        entry("Old", "x", enabled=False),
    ]

    found = lines(await checker(services).run())

    assert found["category.radarr.sabnzbd.unconnected"].status is CheckStatus.WARNING
    assert found["category.radarr.transmission.unknown"].status is CheckStatus.WARNING
    assert not [id for id in found if ".old" in id], "a switched-off entry is left alone"


async def test_radarr_without_any_download_client_is_named() -> None:
    services = world()
    services[ServiceKind.RADARR].clients = []

    found = lines(await checker(services).run())

    assert found["category.radarr.none"].status is CheckStatus.WARNING


async def test_filmarr_with_its_own_categories_must_not_reach_for_foreign_ones() -> None:
    services = world()
    options = {ServiceKind.QBITTORRENT: {"categories": ["radarr", "audioarr", "Filme"]}}

    found = lines(await checker(services, options=options).run())

    assert found["category.qbittorrent.filmarr.audioarr"].status is CheckStatus.ERROR
    assert "AudioARR gehört" in found["category.qbittorrent.filmarr.audioarr"].message
    assert found["category.qbittorrent.filmarr.filme"].status is CheckStatus.WARNING
    assert "category.qbittorrent.filmarr.radarr" not in found


async def test_filmarr_takes_the_categories_of_radarr_and_sonarr_when_it_chose_none() -> None:
    found = lines(await checker().run())

    line = found["category.qbittorrent.filmarr"]
    assert line.status is CheckStatus.OK
    assert "„radarr“" in line.message and "„tv-sonarr“" in line.message


async def test_filmarr_cannot_tell_downloads_apart_when_nobody_names_a_category() -> None:
    services = world()
    services[ServiceKind.RADARR].clients = [entry(category=None)]
    services[ServiceKind.SONARR].clients = [entry(category="")]

    found = lines(await checker(services).run())

    assert found["category.qbittorrent.filmarr"].status is CheckStatus.WARNING


async def test_what_the_services_say_about_their_clients_is_passed_on() -> None:
    services = world()
    services[ServiceKind.RADARR].health_lines = [
        HealthMessage(
            source="DownloadClientStatusCheck",
            level=HealthLevel.ERROR,
            message="All download clients are unavailable due to failures",
        ),
        HealthMessage(source="UpdateCheck", level=HealthLevel.NOTICE, message="Update available"),
    ]

    found = lines(await checker(services).run())

    line = found["category.radarr.health.downloadclientstatuscheck"]
    assert line.status is CheckStatus.ERROR
    assert line.message == "Radarr meldet: All download clients are unavailable due to failures"
    assert not [id for id in found if "updatecheck" in id]


async def test_a_queue_that_cannot_be_read_is_skipped_and_the_clients_still_checked() -> None:
    services = world()
    services[ServiceKind.RADARR].queue_error = IntegrationUnavailableError("Radarr: timeout")

    found = lines(await checker(services).run())

    assert found["category.radarr.queue"].status is CheckStatus.SKIPPED
    assert "Radarr: timeout" in found["category.radarr.queue"].message
    assert found["category.radarr.qbittorrent.category"].status is CheckStatus.OK


async def test_radarr_that_cannot_list_its_clients_is_skipped() -> None:
    services = world()
    services[ServiceKind.RADARR].clients_error = IntegrationUnavailableError("Radarr: down")

    found = lines(await checker(services).run())

    assert found["category.radarr"].status is CheckStatus.SKIPPED
    assert found["category.sonarr.qbittorrent.category"].status is CheckStatus.OK


async def test_a_long_queue_is_read_page_by_page() -> None:
    services = world()
    services[ServiceKind.RADARR].items = [
        download(number, movie=None if number > 450 else 1) for number in range(1, 501)
    ]

    found = lines(await checker(services).run())

    assert "50 von 500 Downloads" in found["category.radarr.qbittorrent.unmatched"].message


# ----------------------------------------------------------------------------- the folders


async def test_a_root_folder_that_radarr_cannot_reach_is_an_error() -> None:
    services = world()
    services[ServiceKind.RADARR].folders = [
        RootFolder(id=1, path="/data/movies", accessible=True, free_bytes=800 * GB),
        RootFolder(id=2, path="/mnt/4k", accessible=False),
    ]

    report = await checker(services).run()

    line = lines(report)["path.root.radarr"]
    assert line.status is CheckStatus.ERROR
    assert line.message == "Radarr erreicht 1 von 2 Stammordnern nicht."
    assert line.examples == ("/mnt/4k",)
    assert line.hint is not None and "PUID" in line.hint


async def test_no_root_folder_at_all_is_a_warning() -> None:
    services = world()
    services[ServiceKind.SONARR].folders = []

    found = lines(await checker(services).run())

    assert found["path.root.sonarr"].status is CheckStatus.WARNING


async def test_little_room_is_a_warning_with_the_folders_concerned() -> None:
    services = world()
    services[ServiceKind.RADARR].folders = [
        RootFolder(id=1, path="/data/movies", accessible=True, free_bytes=12 * GB),
        RootFolder(id=2, path="/data/more", accessible=True, free_bytes=900 * GB),
    ]
    services[ServiceKind.SABNZBD].overview_answer = ClientOverview(free_space_bytes=3 * GB)

    found = lines(await checker(services, free_gb=50).run())

    line = found["path.space.radarr"]
    assert line.status is CheckStatus.WARNING
    assert line.message == "Weniger als 50,0 GB frei."
    assert line.examples == ("/data/movies: 12,0 GB frei",)
    assert found["path.root.radarr"].message.endswith("Am wenigsten frei: 12,0 GB.")
    assert found["path.space.sabnzbd"].status is CheckStatus.WARNING
    assert found["path.space.sabnzbd"].message == "Nur noch 3,0 GB frei, wo der Client lädt."


async def test_a_limit_of_zero_never_warns_about_room() -> None:
    services = world()
    services[ServiceKind.RADARR].folders = [
        RootFolder(id=1, path="/data/movies", accessible=True, free_bytes=GB)
    ]

    found = lines(await checker(services, free_gb=0).run())

    assert "path.space.radarr" not in found


async def test_radarr_gets_its_room_from_the_disk_when_a_folder_names_no_size() -> None:
    services = world()
    services[ServiceKind.RADARR].folders = [RootFolder(id=1, path="/data/movies", accessible=True)]
    services[ServiceKind.RADARR].disks = [
        DiskSpace(path="/data", free_bytes=20 * GB, total_bytes=100 * GB)
    ]

    found = lines(await checker(services).run())

    assert found["path.space.radarr"].examples == ("/data/movies: 20,0 GB frei",)


async def test_the_path_checks_of_radarr_are_shown_in_its_words_and_other_lines_are_left_out() -> (
    None
):
    services = world()
    services[ServiceKind.RADARR].health_lines = [
        HealthMessage(
            source="RemotePathMappingCheck",
            level=HealthLevel.ERROR,
            message=(
                "Remote download client qBittorrent places downloads in /downloads/ but this "
                "directory does not appear to exist."
            ),
        ),
        HealthMessage(
            source="DownloadClientRootFolderCheck",
            level=HealthLevel.WARNING,
            message="Download client qBittorrent places downloads in the root folder /data/movies",
        ),
        HealthMessage(source="RootFolderCheck", level=HealthLevel.NOTICE, message="Fine"),
        HealthMessage(source="UpdateCheck", level=HealthLevel.WARNING, message="Update"),
    ]

    found = lines(await checker(services).run())

    mapping = found["path.health.radarr.remotepathmappingcheck"]
    assert mapping.status is CheckStatus.ERROR
    assert mapping.message.startswith("Radarr meldet: Remote download client qBittorrent")
    assert found["path.health.radarr.downloadclientrootfoldercheck"].status is CheckStatus.WARNING
    assert "path.health.radarr" not in found, "the ok line is only there when nothing is reported"
    assert sorted(id for id in found if id.startswith("path.health.radarr")) == [
        "path.health.radarr.downloadclientrootfoldercheck",
        "path.health.radarr.remotepathmappingcheck",
    ]
    assert found["path.health.sonarr"].status is CheckStatus.OK


async def test_folders_of_a_service_that_was_not_reached_are_skipped() -> None:
    services = world()

    async def refuse() -> list[RootFolder]:
        raise IntegrationUnavailableError("Sonarr: connection refused")

    services[ServiceKind.SONARR].root_folders = refuse  # type: ignore[method-assign]

    found = lines(await checker(services).run())

    assert found["path.sonarr"].status is CheckStatus.SKIPPED
    assert found["category.sonarr"].status is CheckStatus.SKIPPED
    assert found["path.root.radarr"].status is CheckStatus.OK


# ------------------------------------------------------------------- a part that breaks


async def test_a_part_that_fails_by_itself_spoils_nothing_else() -> None:
    services = world()

    async def broken() -> list[ManagerDownloadClient]:
        raise KeyError("downloadClients")

    services[ServiceKind.RADARR].download_clients = broken  # type: ignore[method-assign]

    report = await checker(services).run()

    found = lines(report)
    failed = found["categories.failed"]
    assert failed.status is CheckStatus.WARNING
    assert "Protokoll" in failed.message
    assert found["connection.radarr"].status is CheckStatus.OK
    assert found["path.root.radarr"].status is CheckStatus.OK


async def test_a_round_of_reading_that_fails_is_noted_and_the_connections_still_shown() -> None:
    services = world()

    async def broken() -> list[RootFolder]:
        raise KeyError("path")

    services[ServiceKind.RADARR].root_folders = broken  # type: ignore[method-assign]

    found = lines(await checker(services).run())

    assert found["connection.radarr"].status is CheckStatus.OK
    assert found["categories.skipped"].status is CheckStatus.SKIPPED
    assert found["paths.skipped"].status is CheckStatus.SKIPPED


def test_the_outcome_of_a_status_maps_to_the_lines_the_connection_page_uses() -> None:
    # The check speaks like the connection page: refused is something else than away.
    refused = CheckOutcome.of_status(ServiceStatus(ok=False, message="no", auth_failed=True))
    away = CheckOutcome.of_status(ServiceStatus(ok=False, message="no"))

    assert refused.state.value == "auth_failed" and away.state.value == "down"


# ------------------------------------------------------------------------------------ API


async def test_the_api_runs_the_check_and_keeps_the_result(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    before = await client.get("/api/v1/system/setup-check")
    assert before.status_code == 200 and before.json() is None

    ran = await client.post("/api/v1/system/setup-check")

    assert ran.status_code == 200
    body = ran.json()
    assert set(body) == {"status", "checked_at", "findings"}
    # A fresh Filmarr has no connections.
    assert body["status"] == "error"
    managers = next(line for line in body["findings"] if line["id"] == "connection.managers")
    assert managers == {
        "id": "connection.managers",
        "area": "connections",
        "subject": "Radarr oder Sonarr",
        "status": "error",
        "message": "Weder Radarr noch Sonarr ist verbunden.",
        "hint": "Ohne einen von beiden hat Filmarr nichts zu steuern. Mindestens einen eintragen.",
        "link": "/settings/connections",
        "examples": [],
    }
    after = await client.get("/api/v1/system/setup-check")
    assert after.json() == body
