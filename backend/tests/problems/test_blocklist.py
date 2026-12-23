"""The blocklists of Radarr and Sonarr (``core/problems/blocklist.py``)."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems.blocklist import RELEASE_UNBLOCKED, BlockedReleases, BlocklistError
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.titles import Title, TitleInstance, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import BlocklistEntry, DownloadProtocol, Quality
from tests.problems.fakes import NOW, FakeServices
from tests.problems.test_actions import action_events

BAD = "Arrival.2016.1080p.BluRay.x264-BAD"


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def blocked(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices
) -> BlockedReleases:
    return BlockedReleases(session_factory, services)


def entry(number: int, hours: int, **fields: Any) -> BlocklistEntry:
    return BlocklistEntry(
        id=number,
        date=NOW - timedelta(hours=hours),
        protocol=DownloadProtocol.USENET,
        **({"source_title": BAD, "movie_id": 21, "indexer": "Indexer"} | fields),
    )


async def add_film(session_factory: async_sessionmaker[AsyncSession]) -> int:
    """ "Arrival" is film 21 in Radarr. Series 21 in Sonarr is something else."""
    async with session_factory() as session:
        for kind, name, manager in (
            (TitleKind.MOVIE, "Arrival", ServiceKind.RADARR),
            (TitleKind.SERIES, "Dark", ServiceKind.SONARR),
        ):
            connection = Connection(
                kind=manager,
                name=manager.value,
                base_url=f"http://{manager.value}",
                webhook_secret="not-a-real-secret",
                state=ConnectionState.OK,
            )
            title = Title(
                kind=kind,
                name=name,
                sort_name=name.lower(),
                year=2016,
                status=TitleStatus.AVAILABLE,
            )
            session.add_all([connection, title])
            await session.flush()
            session.add(
                TitleInstance(title_id=title.id, connection_id=connection.id, service_id=21)
            )
            if kind is TitleKind.MOVIE:
                film_id = title.id
        await session.commit()
        return film_id


async def test_both_lists_in_one_newest_first(
    session_factory: async_sessionmaker[AsyncSession],
    services: FakeServices,
    blocked: BlockedReleases,
) -> None:
    film_id = await add_film(session_factory)
    services.radarr_fake.blocked = [
        entry(4, 1, message="Manually marked as failed", quality=Quality(id=7, name="WEB")),
        entry(2, 9, source_title="Gone.Film.2020-X", movie_id=99),
    ]
    services.sonarr_fake.blocked = [
        entry(
            4,
            5,
            source_title="Dark.S01E02-BAD",
            movie_id=None,
            series_id=21,
            message="Fetching failed: https://indexer.example/get/1?apikey=SECRET",
        )
    ]

    found = await blocked.read()

    assert [(r.service.value, r.id, r.release) for r in found.releases] == [
        ("radarr", 4, BAD),
        ("sonarr", 4, "Dark.S01E02-BAD"),
        ("radarr", 2, "Gone.Film.2020-X"),
    ]
    first, second, third = found.releases
    assert (first.title_id, first.message, first.quality) == (
        film_id,
        "Manually marked as failed",
        "WEB",
    )
    assert second.title_id not in (None, film_id)
    assert "SECRET" not in (second.message or "")
    assert third.title_id is None
    assert (found.failed, found.more) == ({}, ())


async def test_a_release_that_failed_twice_is_one_row(
    session_factory: async_sessionmaker[AsyncSession],
    services: FakeServices,
    blocked: BlockedReleases,
) -> None:
    await add_film(session_factory)
    services.radarr_fake.blocked = [
        entry(9, 1),
        entry(8, 2, movie_id=22),  # the same name, but another film
        entry(7, 3, source_title=BAD.lower()),
    ]

    found = await blocked.read()
    assert [release.ids for release in found.releases] == [(9, 7), (8,)]

    # Any of its entries names it, and all of them go: one alone keeps the release blocked.
    await blocked.lift(ServiceKind.RADARR, 7, actor="user:alex", who="Alex")

    assert services.radarr_fake.made("remove_from_blocklist") == [[9, 7]]
    (event,) = await action_events(session_factory)
    assert (event.event_type, event.actor) == (RELEASE_UNBLOCKED, "user:alex")
    assert (
        event.message == f"Alex hat das Release „{BAD}“ für „Arrival“ in Radarr wieder freigegeben"
    )
    assert (event.data["service"], event.data["release"]) == ("radarr", BAD)
    assert event.title_id is not None


async def test_an_entry_that_is_gone(
    session_factory: async_sessionmaker[AsyncSession],
    services: FakeServices,
    blocked: BlockedReleases,
) -> None:
    services.radarr_fake.blocked = [entry(9, 1)]

    with pytest.raises(BlocklistError) as error:
        await blocked.lift(ServiceKind.RADARR, 5, actor="user:alex", who="Alex")

    assert error.value.code == "unknown_entry"
    assert services.radarr_fake.made("remove_from_blocklist") == []
    assert await action_events(session_factory) == []


async def test_one_service_away_leaves_the_other(
    services: FakeServices, blocked: BlockedReleases
) -> None:
    services.radarr_fake.blocked = [entry(9, 1)]
    services.radarr_fake.refuse = {"blocklist"}
    services.sonarr_fake.blocked = [entry(3, 1, movie_id=None, series_id=21)]

    found = await blocked.read()

    assert [release.service for release in found.releases] == [ServiceKind.SONARR]
    assert found.failed == {ServiceKind.RADARR: "unreachable"}

    # A service nobody connected is no failure.
    services.missing = {ServiceKind.RADARR}
    assert (await blocked.read()).failed == {}
    with pytest.raises(BlocklistError) as error:
        await blocked.lift(ServiceKind.RADARR, 9, actor="user:alex", who="Alex")
    assert error.value.code == "no_connection"


async def test_a_very_long_list_is_cut(services: FakeServices, blocked: BlockedReleases) -> None:
    services.radarr_fake.blocked = [
        entry(number, number, source_title=f"Release-{number}") for number in range(1, 1002)
    ]
    services.sonarr_fake.blocked = [
        entry(number, number, source_title=f"Release-{number}") for number in range(1, 1001)
    ]

    found = await blocked.read()

    assert len(found.releases) == 2000
    assert found.more == (ServiceKind.RADARR,)
