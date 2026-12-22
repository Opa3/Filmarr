"""Webhooks only nudge the sync: what they make it look at, and that the sync still writes
every event once."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.connections import get_connections
from filmarr.core.connections.hooks import IncomingWebhook, WebhookPayload
from filmarr.core.sync.webhooks import Nudge, nudge_for
from filmarr.core.titles import events
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import TitleInstance, TitleStatus
from filmarr.demo.world import DemoMovie
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import WebhookEvent as ManagerEvent
from filmarr.integrations.managers.base import WebhookEventKind
from filmarr.integrations.mediaserver.base import (
    MediaEventKind,
    MediaItem,
    MediaKind,
    MediaServerEvent,
)
from filmarr.integrations.portal.base import WebhookEvent as PortalEvent
from filmarr.integrations.portal.base import WebhookEventType
from filmarr.jobs.handlers.sync import NOW, get_syncer
from tests.sync.support import SyncWorld, sync_world

RADARR_LOADING = frozenset(
    {"radarr.queue", "radarr.history", "sabnzbd.downloads", "qbittorrent.downloads"}
)
SONARR_LOADING = frozenset(
    {"sonarr.queue", "sonarr.history", "sabnzbd.downloads", "qbittorrent.downloads"}
)


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    return await sync_world(session_factory, tmp_path)


def _message(kind: ServiceKind, event: WebhookPayload) -> IncomingWebhook:
    return IncomingWebhook(
        connection_id=1, kind=kind, event=event, received_at=datetime(2026, 12, 10, tzinfo=UTC)
    )


def _manager(kind: WebhookEventKind, **fields: int) -> ManagerEvent:
    return ManagerEvent(kind=kind, event_type=kind.value, **fields)


# ------------------------------------------------------------------------- the mapping


@pytest.mark.parametrize(
    ("service", "event", "expected"),
    [
        (
            ServiceKind.RADARR,
            _manager(WebhookEventKind.GRAB, movie_id=7),
            Nudge(RADARR_LOADING),
        ),
        (
            ServiceKind.RADARR,
            _manager(WebhookEventKind.IMPORT, movie_id=4),
            Nudge(RADARR_LOADING, {ServiceKind.RADARR: frozenset({4})}),
        ),
        (
            ServiceKind.SONARR,
            _manager(WebhookEventKind.IMPORT_COMPLETE, series_id=1),
            Nudge(SONARR_LOADING, {ServiceKind.SONARR: frozenset({1})}),
        ),
        (
            ServiceKind.SONARR,
            _manager(WebhookEventKind.MANUAL_INTERACTION, series_id=1),
            Nudge(SONARR_LOADING),
        ),
        (
            ServiceKind.SONARR,
            _manager(WebhookEventKind.TITLE_DELETED, series_id=2),
            Nudge(frozenset(), {ServiceKind.SONARR: frozenset({2})}),
        ),
        (
            ServiceKind.RADARR,
            _manager(WebhookEventKind.TITLE_ADDED, movie_id=13),
            Nudge(frozenset(), {ServiceKind.RADARR: frozenset({13})}),
        ),
        (ServiceKind.RADARR, _manager(WebhookEventKind.TEST), Nudge()),
        (ServiceKind.SONARR, _manager(WebhookEventKind.HEALTH), Nudge()),
        (
            ServiceKind.SEERR,
            PortalEvent(type=WebhookEventType.MEDIA_APPROVED),
            Nudge(frozenset({"seerr.requests"})),
        ),
        (
            ServiceKind.SEERR,
            PortalEvent(type=WebhookEventType.MEDIA_AVAILABLE),
            Nudge(frozenset({"seerr.requests", "jellyfin.recent"})),
        ),
        (ServiceKind.SEERR, PortalEvent(type=WebhookEventType.ISSUE_CREATED), Nudge(reports=True)),
        (ServiceKind.SEERR, PortalEvent(type=WebhookEventType.ISSUE_RESOLVED), Nudge(reports=True)),
        (
            ServiceKind.JELLYFIN,
            MediaServerEvent(
                kind=MediaEventKind.ITEM_ADDED,
                item=MediaItem(id="a1", kind=MediaKind.MOVIE, name="Oppenheimer"),
            ),
            Nudge(frozenset({"jellyfin.recent"})),
        ),
        (
            ServiceKind.JELLYFIN,
            MediaServerEvent(
                kind=MediaEventKind.PLAYBACK_START,
                item=MediaItem(id="a1", kind=MediaKind.MOVIE, name="Oppenheimer"),
            ),
            Nudge(),
        ),
    ],
)
def test_a_webhook_names_what_to_look_at(
    service: ServiceKind, event: WebhookPayload, expected: Nudge
) -> None:
    assert nudge_for(_message(service, event)) == expected


def test_an_empty_nudge_is_false() -> None:
    assert not Nudge()
    assert Nudge(frozenset({"seerr.requests"}))
    assert Nudge(reports=True)


# ------------------------------------------------------------------------ the syncer


async def test_nudge_refuses_what_it_cannot_look_at(demo: SyncWorld) -> None:
    with pytest.raises(ValueError, match="unknown sources"):
        demo.syncer.nudge({"radarr.everything"})
    with pytest.raises(ValueError, match="one by one"):
        demo.syncer.nudge(items={ServiceKind.JELLYFIN: {1}})
    assert not demo.syncer.nudged


async def test_now_looks_at_a_title_before_its_turn(demo: SyncWorld) -> None:
    await demo.all_beats()
    titles_state = await demo.state("radarr.titles")
    assert titles_state is not None
    next_run = titles_state.next_run_at

    demo.clock.advance(minutes=8)  # Radarr imported Oppenheimer at minute 7
    nudge = nudge_for(_message(ServiceKind.RADARR, _manager(WebhookEventKind.IMPORT, movie_id=4)))
    demo.syncer.nudge(nudge.sources, nudge.items)
    assert demo.syncer.nudged
    result = await demo.syncer.now()

    assert result.sources["radarr.items"] == {"titles": 1, "removed": 0}
    assert set(result.sources) == {"radarr.items", *RADARR_LOADING}
    assert not demo.syncer.nudged
    oppenheimer = await demo.title("Oppenheimer")
    assert oppenheimer.status is TitleStatus.IMPORTED
    async with demo.session_factory() as session:
        instance = await session.scalar(
            select(TitleInstance).where(TitleInstance.title_id == oppenheimer.id)
        )
        state = await session.get(SyncState, "radarr.titles")
    assert instance is not None and instance.has_file
    # Looking at one title is not the full run: its turn stays where it was.
    assert state is not None and state.next_run_at == next_run


async def test_a_nudged_source_runs_although_it_is_not_due(demo: SyncWorld) -> None:
    await demo.all_beats()
    demo.clock.advance(minutes=8)
    demo.syncer.nudge({"radarr.history"})
    result = await demo.syncer.now()

    assert set(result.sources) == {"radarr.history"}
    imported = [event for event in await demo.events() if event.event_type == events.TITLE_IMPORTED]
    assert [event.data["name"] for event in imported] == ["Oppenheimer"]

    # The regular beat later finds the same import and writes nothing again.
    await demo.make_all_due()
    await demo.all_beats()
    again = [event for event in await demo.events() if event.event_type == events.TITLE_IMPORTED]
    assert len(again) == 1


async def test_a_title_radarr_no_longer_has_is_removed(
    demo: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    await demo.all_beats()
    specs = demo.world.movie_specs

    def without_inception() -> list[DemoMovie]:
        return [movie for movie in specs() if movie.title != "Inception"]

    monkeypatch.setattr(demo.world, "movie_specs", without_inception)
    demo.syncer.nudge(items={ServiceKind.RADARR: {8}})
    result = await demo.syncer.now()

    assert result.sources["radarr.items"] == {"titles": 0, "removed": 1}
    inception = await demo.title("Inception")
    async with demo.session_factory() as session:
        instance = await session.scalar(
            select(TitleInstance).where(TitleInstance.title_id == inception.id)
        )
    assert instance is None
    # Jellyfin still has it: the title stays, only Radarr forgot it.
    assert inception.status is TitleStatus.COMPLETE
    removed = [event for event in await demo.events() if event.event_type == events.TITLE_REMOVED]
    assert [(event.title_id, event.message) for event in removed] == [
        (inception.id, "„Inception“ aus Radarr entfernt")
    ]


async def test_a_service_that_is_down_does_not_stop_the_others(demo: SyncWorld) -> None:
    await demo.all_beats()
    demo.services.down.add(ServiceKind.RADARR)
    demo.syncer.nudge({"seerr.requests"}, {ServiceKind.RADARR: {4}})
    result = await demo.syncer.now()

    assert "connection refused" in result.sources["radarr.items"]["error"]
    assert "error" not in result.sources["seerr.requests"]
    # What was asked for is used up; the regular beats look at it anyway.
    assert not demo.syncer.nudged


async def test_titles_named_during_a_run_are_looked_at_by_the_next_medium_beat(
    demo: SyncWorld,
) -> None:
    await demo.all_beats()
    demo.clock.advance(minutes=8)
    demo.syncer.nudge(items={ServiceKind.RADARR: {4}})
    result = await demo.syncer.medium()

    assert result.sources["radarr.items"] == {"titles": 1, "removed": 0}
    assert not demo.syncer.nudged
    oppenheimer = await demo.title("Oppenheimer")
    async with demo.session_factory() as session:
        instance = await session.scalar(
            select(TitleInstance).where(TitleInstance.title_id == oppenheimer.id)
        )
    assert instance is not None and instance.has_file


# -------------------------------------------------------------------- the application


async def test_a_webhook_queues_one_run_of_sync_now(app: FastAPI) -> None:
    context = app.state.context
    await app.state.job_worker.stop()  # the job is to stay in the queue
    hub = get_connections(context).webhooks
    message = _message(ServiceKind.RADARR, _manager(WebhookEventKind.IMPORT, movie_id=4))

    assert await hub.dispatch(message) >= 1
    assert await hub.dispatch(message) >= 1

    assert get_syncer(context).nudged
    queued = await app.state.jobs.list(kind=NOW)
    assert len(queued) == 1


async def test_a_webhook_of_no_interest_queues_nothing(app: FastAPI) -> None:
    context = app.state.context
    await app.state.job_worker.stop()
    await get_connections(context).webhooks.dispatch(
        _message(ServiceKind.SEERR, PortalEvent(type=WebhookEventType.TEST_NOTIFICATION))
    )
    assert not get_syncer(context).nudged
    assert await app.state.jobs.list(kind=NOW) == []
