"""Reading the history and sending over the channels (``core/notifications/dispatch.py``)."""

from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import ClassVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.crypto import SecretCipher
from filmarr.core.events import record
from filmarr.core.notifications.channel import (
    ADMINS,
    Delivery,
    Look,
    RecipientGoneError,
)
from filmarr.core.notifications.dispatch import (
    SEND_KIND,
    Dispatcher,
    NotificationFailedError,
)
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.general import GeneralSettings
from filmarr.core.settings.sections.notifications import NotificationSettings
from filmarr.db.models.events import Event
from filmarr.db.models.jobs import Job, JobStatus
from filmarr.db.models.notifications import NotificationDelivery
from filmarr.integrations.base import IntegrationUnavailableError
from filmarr.integrations.notify.base import Group, Notification
from filmarr.jobs import JobQueue, JobRegistry
from filmarr.jobs.registry import JobContext, JobResult

START = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


class FakeChannel:
    """Wants what is in ``groups``; each delivery fails while ``failing`` says so."""

    name: ClassVar[str] = "fake"

    def __init__(self, groups: set[Group] | None = None) -> None:
        self.groups = groups if groups is not None else {Group.ERROR, Group.SERVICE}
        self.sent: list[tuple[str, Notification]] = []
        self.failing: set[str] = set()
        self.gone: set[str] = set()
        self.recipients = [ADMINS]
        self.looks: list[Look] = []

    async def wants(self, event: Event, look: Look) -> bool:
        return look.message is not None and look.message.group in self.groups

    async def deliveries(self, event: Event, look: Look) -> Sequence[Delivery]:
        self.looks.append(look)
        if look.message is None or not await self.wants(event, look):
            return []
        message = look.message

        def sender(recipient: str) -> Callable[[], Awaitable[None]]:
            async def send() -> None:
                if recipient in self.gone:
                    raise RecipientGoneError("device left")
                if recipient in self.failing:
                    raise IntegrationUnavailableError("fake: not reachable")
                self.sent.append((recipient, message))

            return send

        return [
            Delivery(recipient, message.title, sender(recipient)) for recipient in self.recipients
        ]


class Exploding:
    name: ClassVar[str] = "exploding"

    async def wants(self, event: Event, look: Look) -> bool:
        raise RuntimeError("bug")

    async def deliveries(self, event: Event, look: Look) -> Sequence[Delivery]:
        raise RuntimeError("bug")


async def _nothing(_job: JobContext) -> JobResult:
    return None


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def store(tmp_path: Path, session_factory: async_sessionmaker[AsyncSession]) -> SettingsStore:
    store = SettingsStore(session_factory, SecretCipher.load_or_create(tmp_path / "secret.key"))
    await store.load()
    return store


@pytest.fixture
def queue(session_factory: async_sessionmaker[AsyncSession], clock: Clock) -> JobQueue:
    registry = JobRegistry()
    registry.register(SEND_KIND, _nothing)
    return JobQueue(session_factory, registry, clock=clock)


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel()


@pytest.fixture
def dispatcher(
    session_factory: async_sessionmaker[AsyncSession],
    store: SettingsStore,
    queue: JobQueue,
    channel: FakeChannel,
    clock: Clock,
) -> Dispatcher:
    return Dispatcher(
        session_factory=session_factory,
        settings=store,
        queue=queue,
        channels=lambda: [channel],
        clock=clock,
    )


async def _record(
    session_factory: async_sessionmaker[AsyncSession], event_type: str, message: str = "…"
) -> int:
    async with session_factory() as session:
        event = record(session, event_type, message)
        await session.commit()
        return event.id


async def _send_jobs(session_factory: async_sessionmaker[AsyncSession]) -> list[Job]:
    async with session_factory() as session:
        return list(
            (await session.scalars(select(Job).where(Job.kind == SEND_KIND).order_by(Job.id))).all()
        )


async def _log(session_factory: async_sessionmaker[AsyncSession]) -> list[NotificationDelivery]:
    async with session_factory() as session:
        return list(
            (
                await session.scalars(
                    select(NotificationDelivery).order_by(NotificationDelivery.id)
                )
            ).all()
        )


# --- Reading -------------------------------------------------------------------------------


async def test_the_first_look_only_remembers_where_the_history_ends(
    dispatcher: Dispatcher, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _record(session_factory, "connection.down", "Radarr antwortet nicht")

    assert await dispatcher.collect() == 0
    assert await _send_jobs(session_factory) == []

    new = await _record(session_factory, "connection.up", "Radarr ist zurück")
    assert await dispatcher.collect() == 1
    [job] = await _send_jobs(session_factory)
    assert job.payload == {"event_id": new}
    assert job.dedupe_key == f"{SEND_KIND}:{new}"

    assert await dispatcher.collect() == 0, "each event is read once"


async def test_events_no_channel_wants_queue_nothing(
    dispatcher: Dispatcher,
    channel: FakeChannel,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await dispatcher.collect()
    channel.groups = {Group.AVAILABLE}
    await _record(session_factory, "connection.down")
    await _record(session_factory, "nobody.declares")

    assert await dispatcher.collect() == 0
    assert await _send_jobs(session_factory) == []


async def test_a_channel_that_breaks_while_deciding_does_not_stop_the_others(
    session_factory: async_sessionmaker[AsyncSession],
    store: SettingsStore,
    queue: JobQueue,
    channel: FakeChannel,
) -> None:
    dispatcher = Dispatcher(
        session_factory=session_factory,
        settings=store,
        queue=queue,
        channels=lambda: [Exploding(), channel],
    )
    await dispatcher.collect()
    event_id = await _record(session_factory, "connection.down")

    assert await dispatcher.collect() == 1
    with pytest.raises(NotificationFailedError, match="1 of 2"):
        await dispatcher.send(event_id)
    assert [recipient for recipient, _ in channel.sent] == [ADMINS]

    # The retry leaves alone what already arrived.
    with pytest.raises(NotificationFailedError):
        await dispatcher.send(event_id)
    assert len(channel.sent) == 1


async def test_failed_jobs_become_events_once_they_are_old_enough(
    dispatcher: Dispatcher, session_factory: async_sessionmaker[AsyncSession], clock: Clock
) -> None:
    await dispatcher.collect()
    async with session_factory() as session:
        for kind in ("system.backup", "notify.send"):
            session.add(
                Job(
                    kind=kind,
                    status=JobStatus.FAILED,
                    attempts=2,
                    max_attempts=2,
                    finished_at=clock.now,
                    last_error="OSError: disk full",
                )
            )
        await session.commit()

    await dispatcher.collect()
    async with session_factory() as session:
        assert (
            await session.scalars(select(Event).where(Event.event_type == "job.failed"))
        ).all() == []

    clock.now += timedelta(seconds=31)
    queued = await dispatcher.collect()
    clock.now += timedelta(seconds=31)
    again = await dispatcher.collect()

    async with session_factory() as session:
        events = (
            await session.scalars(select(Event).where(Event.event_type == "job.failed"))
        ).all()
    [event] = events
    assert event.message == (
        "Aufgabe system.backup ist nach 2 Versuchen fehlgeschlagen: OSError: disk full"
    )
    assert event.data["kind"] == "system.backup"
    assert event.data["error"] == "OSError: disk full"
    # The failure of a notify.* job is not reported: a broken channel would report itself.
    assert queued == 1, "the new event is read in the same look"
    assert again == 0, "each failed job is reported once"
    queued_jobs = [
        job for job in await _send_jobs(session_factory) if job.status == JobStatus.QUEUED
    ]
    assert [job.payload for job in queued_jobs] == [{"event_id": event.id}]


# --- Sending -------------------------------------------------------------------------------


async def test_sending_logs_every_delivery(
    dispatcher: Dispatcher,
    channel: FakeChannel,
    store: SettingsStore,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await store.update(GeneralSettings, {"public_url": "https://filmarr.example.org/"})
    await store.update(NotificationSettings, {"language": "en"})
    event_id = await _record(session_factory, "connection.down", "Radarr antwortet nicht")

    assert await dispatcher.send(event_id) == {"sent": 1}

    [(recipient, message)] = channel.sent
    assert recipient == ADMINS
    assert message.title == "Service down"
    assert message.link == "https://filmarr.example.org/settings/connections"
    [row] = await _log(session_factory)
    assert (row.event_id, row.channel, row.recipient, row.status) == (
        event_id,
        "fake",
        ADMINS,
        "sent",
    )
    assert row.title == "Service down"
    assert row.attempts == 1
    assert row.error is None


async def test_a_retry_only_sends_what_did_not_arrive(
    dispatcher: Dispatcher,
    channel: FakeChannel,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    channel.recipients = ["device:1", "device:2", "device:3"]
    channel.failing = {"device:2"}
    channel.gone = {"device:3"}
    event_id = await _record(session_factory, "connection.down")

    with pytest.raises(NotificationFailedError, match="1 of 2 messages"):
        await dispatcher.send(event_id)
    channel.failing = set()
    assert await dispatcher.send(event_id) == {"sent": 1}

    assert [recipient for recipient, _ in channel.sent] == ["device:1", "device:2"]
    rows = {row.recipient: row for row in await _log(session_factory)}
    assert (rows["device:1"].status, rows["device:1"].attempts) == ("sent", 1)
    assert (rows["device:2"].status, rows["device:2"].attempts) == ("sent", 2)
    assert rows["device:2"].error is None
    assert (rows["device:3"].status, rows["device:3"].attempts) == ("gone", 1)
    assert rows["device:3"].error == "device left"


async def test_a_failure_is_logged_with_its_reason(
    dispatcher: Dispatcher,
    channel: FakeChannel,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    channel.failing = {ADMINS}
    event_id = await _record(session_factory, "connection.down")

    with pytest.raises(NotificationFailedError):
        await dispatcher.send(event_id)

    [row] = await _log(session_factory)
    assert row.status == "failed"
    assert row.error == "fake: not reachable"


async def test_settings_count_as_they_are_when_sending(
    dispatcher: Dispatcher,
    channel: FakeChannel,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    event_id = await _record(session_factory, "connection.down")
    channel.groups = set()

    assert await dispatcher.send(event_id) == {"sent": 0}
    assert await _log(session_factory) == []


async def test_an_event_that_is_gone_sends_nothing(dispatcher: Dispatcher) -> None:
    assert await dispatcher.send(999) == {"skipped": "event gone"}


async def test_a_channel_that_breaks_while_preparing_is_tried_again(
    session_factory: async_sessionmaker[AsyncSession],
    store: SettingsStore,
    queue: JobQueue,
    channel: FakeChannel,
) -> None:
    dispatcher = Dispatcher(
        session_factory=session_factory,
        settings=store,
        queue=queue,
        channels=lambda: [Exploding(), channel],
    )
    event_id = await _record(session_factory, "connection.down")

    with pytest.raises(NotificationFailedError, match="1 of 2"):
        await dispatcher.send(event_id)
    assert len(channel.sent) == 1, "the healthy channel delivered"
