"""Stopping and starting every download of films and series: only in their categories."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems.downloads import DOWNLOADS_PAUSED, DOWNLOADS_RESUMED, DownloadSwitch
from filmarr.db.models.events import Event
from filmarr.integrations.base import ConnectionConfig, IntegrationError, ServiceKind
from tests.problems.fakes import FakeServices

CATEGORIES = {ServiceKind.SABNZBD: ["movies", "tv"], ServiceKind.QBITTORRENT: ["radarr"]}


async def categories(config: ConnectionConfig) -> list[str] | None:
    return CATEGORIES.get(config.kind)


async def events(session_factory: async_sessionmaker[AsyncSession]) -> list[Event]:
    async with session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type.like("action.downloads_%")).order_by(Event.id)
        )
        return list(found.all())


async def test_both_clients_stop_and_start_only_the_categories_of_radarr_and_sonarr(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services = FakeServices()
    switch = DownloadSwitch(session_factory, services, categories)

    paused = await switch.pause(actor="hermes", who="Hermes")
    resumed = await switch.resume(actor="hermes", who="Hermes")

    assert [(r.client, r.count, r.problem) for r in paused.clients] == [
        (ServiceKind.SABNZBD, 2, None),
        (ServiceKind.QBITTORRENT, 2, None),
    ]
    assert paused.count == resumed.count == 4
    assert paused.sources == ("sabnzbd.downloads", "qbittorrent.downloads")
    assert services.sabnzbd_switch.calls == [
        ("pause_all", ("movies", "tv")),
        ("resume_all", ("movies", "tv")),
    ]
    assert services.qbittorrent_switch.calls == [
        ("pause_all", ("radarr",)),
        ("resume_all", ("radarr",)),
    ]
    first, second = await events(session_factory)
    assert (first.event_type, first.actor) == (DOWNLOADS_PAUSED, "hermes")
    assert first.message == (
        "Hermes hat die Downloads der Filme und Serien angehalten (SABnzbd: 2, qBittorrent: 2)"
    )
    assert first.data == {"clients": {"sabnzbd": 2, "qbittorrent": 2}, "count": 4}
    assert second.event_type == DOWNLOADS_RESUMED


async def test_a_client_without_known_categories_or_connection_is_left_alone(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services = FakeServices(missing={ServiceKind.QBITTORRENT})

    async def none(config: ConnectionConfig) -> list[str] | None:
        return None

    switched = await DownloadSwitch(session_factory, services, none).pause(
        actor="hermes", who="Hermes"
    )

    assert [(r.client, r.count, r.problem) for r in switched.clients] == [
        (ServiceKind.SABNZBD, None, "no_categories"),
        (ServiceKind.QBITTORRENT, None, "no_connection"),
    ]
    assert services.sabnzbd_switch.calls == []
    assert await events(session_factory) == []  # nothing was changed


async def test_a_client_that_fails_does_not_stop_the_other(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services = FakeServices()
    services.sabnzbd_switch.error = IntegrationError("SABnzbd: not reachable")

    switched = await DownloadSwitch(session_factory, services, categories).pause(
        actor="hermes", who="Hermes"
    )

    sabnzbd, qbittorrent = switched.clients
    assert (sabnzbd.problem, sabnzbd.error) == ("failed", "SABnzbd: not reachable")
    assert qbittorrent.count == 2
    [event] = await events(session_factory)
    assert event.data["clients"] == {"qbittorrent": 2}
