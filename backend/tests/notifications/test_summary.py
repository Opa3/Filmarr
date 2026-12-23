"""The weekly summary (``core/notifications/summary.py``, FP-15.4)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.channels import ChannelSet, channel_set
from filmarr.core.crypto import SecretCipher
from filmarr.core.events import record
from filmarr.core.hermes.reports import reported
from filmarr.core.notifications.catalog import Language
from filmarr.core.notifications.messages import render as render_event
from filmarr.core.notifications.summary import (
    EVENT_TYPE,
    Summary,
    WeeklySummary,
    build_summary,
    next_slot,
    render,
)
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.summary import SummarySettings, Weekday
from filmarr.core.settings.store import InvalidSettingError
from filmarr.core.titles.events import TITLE_AVAILABLE
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.people import AccountKind, Person, PersonAccount
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title, TitleKind, TitleRequest, TitleStatus
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.notify.base import Group
from filmarr.jobs.handlers.summary import weekly_summary
from tests.notifications.test_api import Network, _send

BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 14, 7, 30, tzinfo=UTC)
"""A Monday, 8:30 in Berlin."""
DAY = timedelta(days=1)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class World:
    """Titles, requests, arrivals and interventions as the sync and FP-14 write them."""

    def __init__(self, session: AsyncSession, seerr: Connection) -> None:
        self.session = session
        self.seerr = seerr
        self.number = 0

    @classmethod
    async def make(cls, session: AsyncSession) -> "World":
        seerr = Connection(
            kind=ServiceKind.SEERR, name="Seerr", base_url="http://seerr", webhook_secret="x"
        )
        session.add(seerr)
        await session.flush()
        return cls(session, seerr)

    async def title(
        self,
        name: str,
        *,
        kind: TitleKind = TitleKind.MOVIE,
        year: int | None = 2024,
        status: TitleStatus = TitleStatus.APPROVED,
    ) -> Title:
        title = Title(kind=kind, name=name, sort_name=name.lower(), year=year, status=status)
        self.session.add(title)
        await self.session.flush()
        return title

    def request(
        self,
        title: Title,
        *,
        at: datetime,
        by: str | None = None,
        by_id: int | None = None,
        status: str = "approved",
    ) -> None:
        self.number += 1
        self.session.add(
            TitleRequest(
                title_id=title.id,
                connection_id=self.seerr.id,
                service_id=self.number,
                status=status,
                requested_by_id=by_id,
                requested_by_name=by,
                requested_at=at,
                changed_at=at,
            )
        )

    def arrived(self, title: Title, at: datetime, **data: Any) -> None:
        record(
            self.session,
            TITLE_AVAILABLE,
            "in Jellyfin",
            title_id=title.id,
            data={"name": title.name, "kind": title.kind.value, "year": title.year, **data},
            occurred_at=at,
        )

    def problem(
        self,
        kind: ProblemKind,
        title: Title | None,
        *,
        opened: datetime,
        in_state: ProblemState = ProblemState.OPEN,
        **data: Any,
    ) -> None:
        self.number += 1
        self.session.add(
            Problem(
                key=f"{kind}:{self.number}",
                kind=kind,
                state=in_state,
                title_id=title.id if title is not None else None,
                data=data,
                since=opened,
                opened_at=opened,
                seen_at=opened,
            )
        )


async def _world(session: AsyncSession) -> World:
    """A week with something in every list."""
    world = await World.make(session)
    anna = Person(name="Anna")
    session.add(anna)
    await session.flush()
    session.add(PersonAccount(person_id=anna.id, kind=AccountKind.SEERR, key="7"))

    dune = await world.title("Dune: Part Two", status=TitleStatus.AVAILABLE)
    world.request(dune, at=NOW - 10 * DAY, by="anna.k", by_id=7)
    world.arrived(dune, NOW - 2 * DAY)
    severance = await world.title(
        "Severance", kind=TitleKind.SERIES, year=2022, status=TitleStatus.PARTIAL
    )
    world.request(severance, at=NOW - 20 * DAY, by="ben")
    world.arrived(severance, NOW - 3 * DAY, new_seasons=[2])
    world.arrived(severance, NOW - DAY, new_seasons=[3])
    old = await world.title("Heat", year=1995, status=TitleStatus.AVAILABLE)
    world.arrived(old, NOW - 9 * DAY)  # before the week

    # Stuck: approved more than a week ago and not in Jellyfin.
    alien = await world.title("Alien: Romulus", status=TitleStatus.DOWNLOADING)
    world.request(alien, at=NOW - 12 * DAY, by="anna.k", by_id=7)
    wanted = await world.title("Nosferatu", status=TitleStatus.WANTED)
    world.request(wanted, at=NOW - 8 * DAY)
    # Not stuck: too young, not released yet, or waiting for a decision instead.
    young = await world.title("Wicked", status=TitleStatus.DOWNLOADING)
    world.request(young, at=NOW - 3 * DAY, by="ben")
    upcoming = await world.title("Avatar 3", status=TitleStatus.UPCOMING)
    world.request(upcoming, at=NOW - 30 * DAY, by="ben")
    blocked = await world.title("Conclave", status=TitleStatus.IMPORTING)
    world.request(blocked, at=NOW - 15 * DAY, by="ben")
    world.problem(ProblemKind.IMPORT_BLOCKED, blocked, opened=NOW - 2 * DAY, service="radarr")

    # Waiting: approvals and interventions.
    gladiator = await world.title("Gladiator II", status=TitleStatus.REQUESTED)
    world.request(gladiator, at=NOW - 3 * DAY, by="ben", status="pending")
    world.problem(
        ProblemKind.APPROVAL, gladiator, opened=NOW - DAY, requested_by="ben"
    )  # the request itself, not listed twice
    world.problem(
        ProblemKind.SERVICE,
        None,
        opened=NOW - 4 * DAY,
        service="radarr",
        subject="connection",
        state="down",
    )
    world.problem(
        ProblemKind.DOWNLOAD_FAILED, alien, opened=NOW - DAY, in_state=ProblemState.SNOOZED
    )
    await session.commit()
    return world


GERMAN = """\
Neu in Jellyfin (2):
- „Severance“ (Serie, 2022): Staffeln 2 und 3, angefragt von ben
- „Dune: Part Two“ (Film, 2024), angefragt von Anna

Hängt seit mehr als einer Woche (2):
- „Alien: Romulus“ (Film, 2024), angefragt von Anna vor 12 Tagen: wird geladen
- „Nosferatu“ (Film, 2024), angefragt vor 8 Tagen: gesucht, noch nichts gefunden

Wartet auf eine Entscheidung (3):
- „Gladiator II“ (Film, 2024) wartet seit 3 Tagen auf Freigabe, angefragt von ben
- Radarr ist nicht erreichbar.
- Radarr importiert „Conclave“ (Film, 2024) nicht von selbst. Angefragt von ben."""


async def test_a_week_in_three_lists(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await _world(session)
        summary = await build_summary(session, now=NOW)

    assert render(summary, language=Language.DE) == GERMAN
    assert not summary.empty


async def test_the_summary_in_english(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await _world(session)
        summary = await build_summary(session, now=NOW)

    text = render(summary, language=Language.EN)

    assert text.startswith("New in Jellyfin (2):\n- “Severance” (series, 2022): seasons 2 and 3")
    assert "- “Alien: Romulus” (film, 2024), requested by Anna 12 days ago: downloading" in text
    assert "Waiting for a decision (3):" in text
    assert "has been waiting for approval for 3 days, requested by ben" in text
    assert "Radarr is not reachable." in text


async def test_a_waiting_intervention_is_as_old_as_its_cause(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        world = await World.make(session)
        dune = await world.title("Dune")
        session.add(
            Problem(
                key="not_found:1",
                kind=ProblemKind.NOT_FOUND,
                state=ProblemState.OPEN,
                title_id=dune.id,
                data={"service": "radarr"},
                since=NOW - timedelta(days=10),
                opened_at=NOW - timedelta(days=3),  # shown only after a week of searching
                seen_at=NOW,
            )
        )
        await session.commit()
        summary = await build_summary(session, now=NOW)

    assert "seit 10 Tagen" in render(summary, language=Language.DE)


async def test_long_lists_show_eight_and_count_the_rest(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        world = await World.make(session)
        for number in range(11):
            title = await world.title(f"Film {number}", year=None, status=TitleStatus.AVAILABLE)
            world.arrived(title, NOW - timedelta(hours=number + 1))
        await session.commit()
        summary = await build_summary(session, now=NOW)

    lines = render(summary, language=Language.DE).splitlines()

    assert lines[0] == "Neu in Jellyfin (11):"
    assert lines[1] == "- „Film 0“ (Film)"
    assert len(lines) == 1 + 8 + 1
    assert lines[-1] == "- und 3 weitere"
    # Stored with the event: only what is shown, and the number.
    again = Summary.of(summary.data())
    assert again == summary
    assert len(summary.data()["arrived"]["items"]) == 8


async def test_nothing_to_say(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        summary = await build_summary(session, now=NOW)

    assert summary.empty
    assert render(summary, language=Language.DE) == (
        "In den letzten sieben Tagen kam nichts Neues, nichts hängt, nichts wartet."
    )


# --- When ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("after", "day", "at", "expected"),
    [
        # Monday 8:30 in Berlin: Monday 8:00 is next week, Monday 9:00 still today.
        (NOW, Weekday.MONDAY, "08:00", datetime(2026, 12, 21, 7, 0, tzinfo=UTC)),
        (NOW, Weekday.MONDAY, "09:00", datetime(2026, 12, 14, 8, 0, tzinfo=UTC)),
        (NOW, Weekday.SUNDAY, "18:30", datetime(2026, 12, 20, 17, 30, tzinfo=UTC)),
        # Summer time: 8:00 in Berlin is 6:00 UTC.
        (
            datetime(2027, 6, 1, 12, 0, tzinfo=UTC),
            Weekday.FRIDAY,
            "08:00",
            datetime(2027, 6, 4, 6, 0, tzinfo=UTC),
        ),
    ],
)
def test_the_next_slot(after: datetime, day: Weekday, at: str, expected: datetime) -> None:
    assert next_slot(after, day, at, BERLIN) == expected


@pytest.fixture
async def store(tmp_path: Path, session_factory: async_sessionmaker[AsyncSession]) -> SettingsStore:
    store = SettingsStore(session_factory, SecretCipher.load_or_create(tmp_path / "secret.key"))
    await store.load()
    return store


def _weekly(
    session_factory: async_sessionmaker[AsyncSession],
    store: SettingsStore,
    clock: Clock,
    *,
    demo: bool = False,
) -> WeeklySummary:
    return WeeklySummary(
        session_factory=session_factory,
        settings=store,
        demo=demo,
        clock=clock,
        zone=lambda: BERLIN,
    )


async def _written(session_factory: async_sessionmaker[AsyncSession]) -> list[Event]:
    async with session_factory() as session:
        return list(
            (await session.scalars(select(Event).where(Event.event_type == EVENT_TYPE))).all()
        )


async def test_it_goes_out_once_when_its_time_has_come(
    session_factory: async_sessionmaker[AsyncSession], store: SettingsStore
) -> None:
    async with session_factory() as session:
        await _world(session)
    clock = Clock()
    weekly = _weekly(session_factory, store, clock)

    assert await weekly.check() == {"skipped": "off"}
    await store.update("summary", {"enabled": True, "day": "monday", "time": "09:00"})
    # Switching it on only notes the next time.
    assert await weekly.check() == {"next_at": "2026-12-14T08:00:00+00:00"}
    plan = await weekly.plan()
    assert (plan.enabled, plan.next_at, plan.zone) == (
        True,
        datetime(2026, 12, 14, 8, 0, tzinfo=UTC),
        "Europe/Berlin",
    )
    clock.now = NOW + timedelta(minutes=29)
    assert await weekly.check() == {"next_at": "2026-12-14T08:00:00+00:00"}
    assert await _written(session_factory) == []

    clock.now = NOW + timedelta(minutes=31)
    result = await weekly.check()
    again = await weekly.check()

    [event] = await _written(session_factory)
    assert result == {"next_at": "2026-12-21T08:00:00+00:00", "event_id": event.id}
    assert again == {"next_at": "2026-12-21T08:00:00+00:00"}
    assert event.message == GERMAN
    assert event.actor == "system"
    assert (await weekly.plan()).last_at == event.occurred_at


async def test_changing_day_or_time_never_sends_at_once(
    session_factory: async_sessionmaker[AsyncSession], store: SettingsStore
) -> None:
    async with session_factory() as session:
        await _world(session)
    clock = Clock()
    weekly = _weekly(session_factory, store, clock)
    await store.update("summary", {"enabled": True, "day": "sunday", "time": "08:00"})
    await weekly.check()

    # A time that has just passed today: the next one is in a week.
    await store.update("summary", {"day": "monday", "time": "08:00"})
    assert await weekly.check() == {"next_at": "2026-12-21T07:00:00+00:00"}
    assert await _written(session_factory) == []
    # Off and on again: the same.
    await store.update("summary", {"enabled": False})
    await weekly.check()
    await store.update("summary", {"enabled": True})
    assert await weekly.check() == {"next_at": "2026-12-21T07:00:00+00:00"}
    assert await _written(session_factory) == []


async def test_an_empty_week_sends_nothing(
    session_factory: async_sessionmaker[AsyncSession], store: SettingsStore
) -> None:
    clock = Clock()
    weekly = _weekly(session_factory, store, clock)
    await store.update("summary", {"enabled": True, "time": "09:00"})
    await weekly.check()
    clock.now = NOW + DAY

    assert await weekly.check() == {
        "next_at": "2026-12-21T08:00:00+00:00",
        "event_id": None,
        "skipped": "empty",
    }
    assert await _written(session_factory) == []


async def test_send_now_sends_even_an_empty_one(
    session_factory: async_sessionmaker[AsyncSession], store: SettingsStore
) -> None:
    weekly = _weekly(session_factory, store, Clock())

    written = await weekly.send_now()

    [event] = await _written(session_factory)
    assert written.event_id == event.id
    assert written.summary.empty


async def test_the_demo_world_writes_nothing(
    session_factory: async_sessionmaker[AsyncSession], store: SettingsStore
) -> None:
    async with session_factory() as session:
        await _world(session)
    clock = Clock()
    weekly = _weekly(session_factory, store, clock, demo=True)
    await store.update("summary", {"enabled": True, "time": "09:00"})
    await weekly.check()
    clock.now = NOW + DAY

    scheduled = await weekly.check()
    pressed = await weekly.send_now()

    assert scheduled["skipped"] == "demo"
    assert pressed.event_id is None
    assert not pressed.summary.empty
    assert await _written(session_factory) == []


async def test_weekday_and_time_are_checked(store: SettingsStore) -> None:
    await store.update("summary", {"time": " 7.30 "})
    with pytest.raises(InvalidSettingError, match="time of day"):
        await store.update("summary", {"time": "25:00"})
    with pytest.raises(InvalidSettingError, match="day"):
        await store.update("summary", {"day": "someday"})

    settings = store.get(SummarySettings)
    assert (settings.enabled, settings.day, settings.time) == (False, Weekday.MONDAY, "07:30")


# --- Over the channels --------------------------------------------------------------------


async def test_the_message_is_written_in_the_language_of_the_notifications(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        await _world(session)
        summary = await build_summary(session, now=NOW)
        event = record(session, EVENT_TYPE, "deutsch", data=summary.data())
        await session.commit()

    english = render_event(event, language=Language.EN, base_url="https://filmarr.example")

    assert english is not None
    assert english.title == "Weekly summary"
    assert english.group is Group.SUMMARY
    assert english.message.startswith("New in Jellyfin (2):")
    assert english.link == "https://filmarr.example/problems", "something waits for a decision"


@pytest.fixture
def network(app: FastAPI) -> Network:
    network = Network()
    channels: ChannelSet = app.state.context.service(channel_set)
    channels.tools.transport = httpx.MockTransport(network)
    return network


async def test_the_page_says_when_and_where_and_sends_now(
    app: FastAPI,
    client: httpx.AsyncClient,
    network: Network,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The world below is that of NOW: the summary must not look a week back from the real day.
    monkeypatch.setattr(app.state.context.service(weekly_summary), "_clock", Clock())
    async with app.state.session_factory() as session:
        await _world(session)
    off = (await client.get("/api/v1/notifications/summary")).json()
    nowhere = (await client.post("/api/v1/notifications/summary/send")).json()

    await client.patch("/api/v1/settings/summary", json={"enabled": True})
    await client.patch("/api/v1/settings/ntfy", json={"enabled": True, "topic": "filme"})
    await client.patch(
        "/api/v1/settings/webhook",
        json={"enabled": True, "groups": ["service"], "url": "https://hooks.example.org/x"},
    )
    on = (await client.get("/api/v1/notifications/summary")).json()
    sent = (await client.post("/api/v1/notifications/summary/send")).json()

    assert off["enabled"] is False
    assert off["next_at"] is None
    assert off["channels"] == []
    assert off["demo"] is False
    assert nowhere["sent"] is False
    assert nowhere["title"] == "Wochenübersicht"
    assert nowhere["text"].startswith("Neu in Jellyfin (")
    assert on["next_at"] is not None
    assert on["channels"] == ["ntfy"], "the webhook does not have the summary in its rules"
    assert sent["sent"] is True
    assert sent["channels"] == ["ntfy"]

    # It travels like every message: over ntfy, not over the webhook, and into the log.
    async with app.state.session_factory() as session:
        event_id = await session.scalar(
            select(func.max(Event.id)).where(Event.event_type == EVENT_TYPE)
        )
    assert event_id is not None
    await _send(app, event_id)
    [request] = network.requests
    assert request.url.host == "ntfy.sh"
    log = (await client.get("/api/v1/notifications/deliveries")).json()
    assert [(row["channel"], row["event_type"], row["status"]) for row in log] == [
        ("ntfy", EVENT_TYPE, "sent")
    ]


async def test_the_weekly_job_is_registered(app: FastAPI) -> None:
    assert app.state.context.service(weekly_summary).demo is False
    assert app.state.jobs.registry.get("notify.summary") is not None


def test_hermes_does_not_get_the_summary() -> None:
    # Hermes reports per request to the person who asked; the summary is for the admins.
    assert not reported(EVENT_TYPE)
