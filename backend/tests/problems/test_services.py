"""What the services report about themselves: health, free space, blocked indexers."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems.detect import from_services
from filmarr.core.problems.run import detect_services
from filmarr.core.problems.texts import reason
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import HEALTH_KINDS, Readings, read_services
from filmarr.db.models.connections import Connection
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.integrations.base import ConnectionConfig, IntegrationUnavailableError, ServiceKind
from filmarr.integrations.indexers.base import IndexerInfo, IndexerProtocol
from filmarr.integrations.managers.base import HealthLevel, HealthMessage, RootFolder
from filmarr.integrations.subtitles.base import HealthIssue
from tests.problems.fakes import NOW, FakeServices

GB = 1024**3


def warning(source: str, message: str, level: HealthLevel = HealthLevel.WARNING) -> HealthMessage:
    return HealthMessage(source=source, level=level, message=message)


def services_with_trouble() -> FakeServices:
    services = FakeServices()
    services.radarr_fake.health_messages = [
        warning("DownloadClientCheck", "Unable to communicate with SABnzbd"),
        warning("UpdateCheck", "New update is available", HealthLevel.NOTICE),
    ]
    services.radarr_fake.folders = [
        RootFolder(id=1, path="/srv/media/movies", accessible=True, free_bytes=12 * GB),
        RootFolder(id=2, path="/srv/media/big", accessible=True, free_bytes=900 * GB),
    ]
    services.prowlarr_fake.health_messages = [
        warning("IndexerStatusCheck", "Indexers unavailable due to failures: Usenet Indexer"),
    ]
    services.prowlarr_fake.listed = [
        IndexerInfo(
            id=3,
            name="Usenet Indexer",
            protocol=IndexerProtocol.USENET,
            enabled=True,
            disabled_till=NOW + timedelta(hours=1),
            failure_message="Unable to connect to indexer",
        ),
        IndexerInfo(
            id=4,
            name="Switched off",
            protocol=IndexerProtocol.TORRENT,
            enabled=False,
            disabled_till=NOW + timedelta(hours=1),
        ),
    ]
    services.bazarr_fake.issues = [HealthIssue(subject="/srv/media/movies", message="No access")]
    return services


async def test_health_free_space_and_blocked_indexers_are_found() -> None:
    findings = await from_services(services_with_trouble(), ProblemSettings(), now=NOW)

    keys = sorted(candidate.key for candidate in findings.candidates)
    assert keys == [
        "service:health:bazarr:1:check:/srv/media/movies",
        "service:health:prowlarr:1:indexer:3",
        "service:health:radarr:1:check:DownloadClientCheck",
        "service:health:radarr:1:disk:/srv/media/movies",
    ]
    # Prowlarr's own words about failing indexers are left to the blocked indexer itself.
    assert findings.errors == {}
    assert findings.scope == {
        "service:health:radarr:",
        "service:health:sonarr:",
        "service:health:prowlarr:",
        "service:health:bazarr:",
    }
    disk = next(c for c in findings.candidates if c.data.get("subject") == "disk")
    assert reason("de", ProblemKind.SERVICE, disk.data, name=None) == (
        "In /srv/media/movies (Radarr) sind nur noch 12 GB frei."
    )
    indexer = next(c for c in findings.candidates if c.data.get("subject") == "indexer")
    assert (
        reason("en", ProblemKind.SERVICE, indexer.data, name=None, detail=indexer.detail)
        == "Prowlarr blocked the indexer “Usenet Indexer”: Unable to connect to indexer."
    )


async def test_free_space_is_not_watched_when_the_setting_is_zero() -> None:
    findings = await from_services(
        services_with_trouble(), ProblemSettings(disk_free_min_gb=0), now=NOW
    )

    assert not [c for c in findings.candidates if c.data.get("subject") == "disk"]


class _Down(FakeServices):
    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[Any]:
        if config.kind is ServiceKind.RADARR:
            return _refusing()
        return super().build(config)


@asynccontextmanager
async def _refusing() -> AsyncIterator[Any]:
    raise IntegrationUnavailableError("Radarr: connection refused")
    yield  # pragma: no cover


async def read(services: FakeServices) -> Readings:
    return await read_services(services, now=NOW, kinds=HEALTH_KINDS)


async def stored(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices
) -> FakeServices:
    """The four services as stored connections, as the history's foreign keys want them."""
    async with session_factory() as session:
        for kind in (
            ServiceKind.RADARR,
            ServiceKind.SONARR,
            ServiceKind.PROWLARR,
            ServiceKind.BAZARR,
        ):
            row = Connection(
                kind=kind, name=kind.value.capitalize(), base_url="http://x", webhook_secret="-"
            )
            session.add(row)
            await session.flush()
            services.ids[kind] = row.id
        await session.commit()
    return services


async def test_what_a_service_reported_stays_while_it_cannot_be_asked(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    trouble = await stored(session_factory, services_with_trouble())
    await detect_services(session_factory, await read(trouble), ProblemSettings(), now=NOW)

    down = _Down(
        radarr_fake=trouble.radarr_fake,
        prowlarr_fake=trouble.prowlarr_fake,
        bazarr_fake=trouble.bazarr_fake,
        ids=trouble.ids,
    )
    down.prowlarr_fake.listed = []
    changes, errors = await detect_services(
        session_factory, await read(down), ProblemSettings(), now=NOW + timedelta(minutes=10)
    )

    assert errors == {"radarr": "Radarr: connection refused"}
    async with session_factory() as session:
        rows = (await session.scalars(select(Problem).order_by(Problem.key))).all()
    states = {row.key.split(":", 4)[2] + ":" + row.key.split(":", 4)[4]: row.state for row in rows}
    assert states == {
        "bazarr:check:/srv/media/movies": ProblemState.OPEN,
        "prowlarr:indexer:3": ProblemState.RESOLVED,
        "radarr:check:DownloadClientCheck": ProblemState.OPEN,
        "radarr:disk:/srv/media/movies": ProblemState.OPEN,
    }
    assert changes.summary() == {"opened": 0, "resolved": 1, "reopened": 0}


async def test_a_kind_without_connection_takes_its_findings_with_it(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    trouble = await stored(session_factory, services_with_trouble())
    await detect_services(session_factory, await read(trouble), ProblemSettings(), now=NOW)

    trouble.missing = {ServiceKind.RADARR}
    await detect_services(session_factory, await read(trouble), ProblemSettings(), now=NOW)

    async with session_factory() as session:
        open_keys = (
            await session.scalars(
                select(Problem.key).where(Problem.state == ProblemState.OPEN).order_by(Problem.key)
            )
        ).all()
    assert all(":radarr:" not in key for key in open_keys)
    assert len(open_keys) == 2
