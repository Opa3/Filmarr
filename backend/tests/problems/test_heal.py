"""Letting go of a stuck download by itself (``core/problems/heal.py``), against services that
remember what they were asked to do."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import SYSTEM, record
from filmarr.core.problems import heal, store, texts
from filmarr.core.problems.actions import ActionError, Actions
from filmarr.core.problems.heal import (
    FRESH,
    HEALED,
    MAX_TRIES,
    PAUSE,
    PER_WINDOW,
    READINGS_FRESH,
    TRIES_WINDOW,
    WINDOW,
    Healed,
    heal_stalled,
)
from filmarr.core.problems.options import Option
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import LatestReadings, Readings, ServiceReading, get_readings
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.jobs import Job
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import DownloadItem, QueueItem, Title, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.download_clients.base import ClientOverview, ConnectionState
from filmarr.jobs.handlers import problems as problem_jobs
from filmarr.jobs.registry import JobContext
from tests.problems.fakes import NOW, FakeServices
from tests.problems.test_actions import queue_entry

HOURS = 50
"""How long a download stands in most tests: more than the 48 hours of the setting."""


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def actions(session_factory: async_sessionmaker[AsyncSession], services: FakeServices) -> Actions:
    return Actions(session_factory, services, clock=lambda: NOW)


@pytest.fixture
def readings() -> LatestReadings:
    """The services were read a minute ago and none of them is in trouble."""
    kept = LatestReadings()
    kept.keep(Readings(at=NOW - timedelta(minutes=1)))
    return kept


def switched_on(**values: Any) -> ProblemSettings:
    return ProblemSettings(heal_stalled=True, **values)


@dataclass(frozen=True)
class Stuck:
    problem_id: int
    title_id: int
    connection_id: int


async def connection(session: AsyncSession, kind: ServiceKind) -> int:
    found = await session.scalar(select(Connection.id).where(Connection.kind == kind))
    if found is not None:
        return found
    row = Connection(kind=kind, name=kind.value, base_url="http://x", webhook_secret="unused")
    session.add(row)
    await session.flush()
    return row.id


async def stuck_download(
    session_factory: async_sessionmaker[AsyncSession],
    services: FakeServices,
    name: str = "Anatomy of a Fall",
    *,
    hours: float = HOURS,
    state: ProblemState = ProblemState.OPEN,
    kind: ProblemKind = ProblemKind.STALLED,
    queue_synced: datetime | None = None,
    download_synced: datetime | None = None,
    with_queue: bool = True,
    now: datetime = NOW,
    title_id: int | None = None,
    part: int = 0,
    **problem: Any,
) -> Stuck:
    """A film whose download has made no progress for ``hours``: the intervention, the rows of
    the sync, and Radarr's queue (the upper-case ID the client gave). With ``title_id`` and
    another ``part``, one more download of the same title."""
    queue_synced = queue_synced or now - timedelta(minutes=1)
    download_synced = download_synced or now - timedelta(minutes=1)
    slug = name.lower().replace(" ", "_") + (f"_{part}" if part else "")
    download_id = f"sabnzbd_nzo_{slug}"
    async with session_factory() as session:
        radarr = await connection(session, ServiceKind.RADARR)
        sabnzbd = await connection(session, ServiceKind.SABNZBD)
        title = (await session.get(Title, title_id)) if title_id is not None else None
        if title is None:
            title = Title(
                kind=TitleKind.MOVIE,
                name=name,
                sort_name=name.lower(),
                year=2023,
                status=TitleStatus.DOWNLOADING,
            )
            session.add(title)
            await session.flush()
        queue_id = 300 + title.id + 1000 * part
        if with_queue:
            session.add(
                QueueItem(
                    title_id=title.id,
                    connection_id=radarr,
                    service_id=queue_id,
                    item_id=21,
                    download_id=download_id,
                    release=f"{slug}.2023.1080p-OLD",
                    status="downloading",
                    tracked_state="downloading",
                    size_bytes=1000,
                    size_left_bytes=800,
                    progress=0.2,
                    first_seen_at=now - timedelta(hours=hours),
                    synced_at=queue_synced,
                )
            )
            session.add(
                DownloadItem(
                    title_id=title.id,
                    connection_id=sabnzbd,
                    download_id=download_id,
                    protocol="usenet",
                    name=f"{slug}.2023.1080p-OLD",
                    state="downloading",
                    client_state="Downloading",
                    progress=0.2,
                    size_bytes=1000,
                    remaining_bytes=800,
                    synced_at=download_synced,
                )
            )
        row = Problem(
            key=f"stalled:{radarr}:{download_id}",
            kind=kind,
            state=state,
            title_id=title.id,
            connection_id=radarr,
            download_id=download_id,
            data={
                "service": "radarr",
                "item_id": 21,
                "release": f"{slug}.2023.1080p-OLD",
                "quality": "Bluray-1080p",
                "reason": "no_progress",
                "progress": 0.2,
                "marker": "left:800",
            },
            since=now - timedelta(hours=hours),
            opened_at=now - timedelta(hours=hours - 1),
            seen_at=now,
            **problem,
        )
        session.add(row)
        await session.commit()
        problem_id, title_id = row.id, title.id
    services.radarr_fake.entries.append(
        queue_entry(queue_id, download_id.upper(), movie_id=21, title=f"{slug}.2023.1080p-OLD")
    )
    return Stuck(problem_id, title_id, radarr)


async def run(
    session_factory: async_sessionmaker[AsyncSession],
    actions: Actions,
    readings: LatestReadings,
    settings: ProblemSettings | None = None,
    *,
    now: datetime = NOW,
) -> Healed:
    if settings is None:
        settings = switched_on()
    return await heal_stalled(session_factory, actions, readings, settings, now=now)


async def events(session_factory: async_sessionmaker[AsyncSession], kind: str) -> list[Event]:
    async with session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type == kind).order_by(Event.id)
        )
        return list(found.all())


async def load(session_factory: async_sessionmaker[AsyncSession], problem_id: int) -> Problem:
    async with session_factory() as session:
        row = await session.get(Problem, problem_id)
        assert row is not None
        return row


async def earlier_heals(
    session_factory: async_sessionmaker[AsyncSession], title_id: int, *ago: timedelta
) -> None:
    async with session_factory() as session:
        for age in ago:
            record(session, HEALED, "(test)", title_id=title_id, occurred_at=NOW - age)
        await session.commit()


# ------------------------------------------------------------------------- what is done


async def test_a_download_that_stood_for_the_whole_time_is_let_go_of(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)
    other = await stuck_download(session_factory, services, "Perfect Days", hours=3)

    result = await run(session_factory, actions, readings)

    assert result.problems == [stuck.problem_id]
    assert (result.failed, result.skipped) == ([], None)
    assert result.summary() == {"healed": 1, "failed": 0}
    # Out of the queue and the client, release blocked, and Radarr searches by itself.
    assert services.radarr_fake.made("remove") == [(stuck.title_id + 300, True, True, False)]
    assert [entry.id for entry in services.radarr_fake.entries] == [other.title_id + 300]
    # The sync and the detection look at what changed.
    [outcome] = result.outcomes
    assert outcome.problem_id == stuck.problem_id
    assert outcome.sources
    row = await load(session_factory, stuck.problem_id)
    assert (row.decided_by, row.action, row.action_at) == (SYSTEM, "blocklist_search", NOW)
    assert (await load(session_factory, other.problem_id)).action is None


async def test_the_history_says_what_was_done_and_to_whom(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)

    await run(session_factory, actions, readings)

    [removed] = await events(session_factory, "action.download_removed")
    assert removed.actor == SYSTEM
    assert removed.message is not None and removed.message.startswith("Filmarr hat den Download")
    [healed] = await events(session_factory, HEALED)
    assert (healed.actor, healed.title_id, healed.connection_id) == (
        SYSTEM,
        stuck.title_id,
        stuck.connection_id,
    )
    assert healed.occurred_at == NOW
    assert healed.message == (
        "Der Download von „Anatomy of a Fall“ (Film, 2023) stand seit 2 Tagen still "
        "(20 % geladen). Filmarr hat ihn entfernt und das Release gesperrt, Radarr sucht ein "
        "anderes (Versuch 1 von 3)."
    )
    assert healed.data["problem_id"] == stuck.problem_id
    assert healed.data["problem"] == "stalled"
    assert healed.data["name"] == "Anatomy of a Fall"
    assert healed.data["service"] == "radarr"
    assert healed.data["release"] == "anatomy_of_a_fall.2023.1080p-OLD"
    assert healed.data["progress"] == 20
    assert (healed.data["hours"], healed.data["tries"], healed.data["max_tries"]) == (
        HOURS,
        1,
        MAX_TRIES,
    )
    assert "marker" not in healed.data  # what the detection keeps for itself stays out


async def test_the_longest_standing_goes_first_and_only_a_few_are_let_go_of_in_a_while(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    names = [f"Film {number}" for number in range(PER_WINDOW + 2)]
    stuck = [
        await stuck_download(session_factory, services, name, hours=HOURS + number)
        for number, name in enumerate(names)
    ]

    first = await run(session_factory, actions, readings)
    # The job runs after every run of the sync: a minute later the window is still full (and the
    # five let go of rest for an hour).
    again = await run(session_factory, actions, readings, now=NOW + timedelta(minutes=1))
    later = await run(session_factory, actions, readings, now=NOW + WINDOW + timedelta(minutes=1))

    by_age = [s.problem_id for s in reversed(stuck)]
    assert PER_WINDOW == 5 and timedelta(minutes=10) == WINDOW
    assert first.problems == by_age[:PER_WINDOW]
    assert first.held == {"window": 2}
    assert (again.problems, again.held) == ([], {"pause": PER_WINDOW, "window": 2})
    assert later.problems == by_age[PER_WINDOW:]
    assert len(await events(session_factory, HEALED)) == PER_WINDOW + 2


# ----------------------------------------------------------------------- when not to act


async def test_nothing_is_done_while_the_switch_is_off(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    assert ProblemSettings().heal_stalled is False
    await stuck_download(session_factory, services)

    result = await run(session_factory, actions, readings, ProblemSettings())

    assert (result.problems, result.skipped) == ([], "off")
    assert result.summary() == {"healed": 0, "failed": 0, "skipped": "off"}
    assert services.radarr_fake.calls == []
    assert await events(session_factory, HEALED) == []


@pytest.mark.parametrize(
    ("hours", "wait", "healed"),
    [(47.9, 48, False), (48, 48, True), (5, 6, False), (6.1, 6, True), (24 * 30, 24 * 30, True)],
)
async def test_the_time_is_the_one_of_the_setting(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
    hours: float,
    wait: int,
    healed: bool,
) -> None:
    stuck = await stuck_download(session_factory, services, hours=hours)

    result = await run(session_factory, actions, readings, switched_on(heal_after_hours=wait))

    assert result.problems == ([stuck.problem_id] if healed else [])
    assert bool(services.radarr_fake.made("remove")) is healed


@pytest.mark.parametrize(
    "state",
    [
        ProblemState.WATCHING,
        ProblemState.SNOOZED,
        ProblemState.DISMISSED,
        ProblemState.RESOLVED,
    ],
)
async def test_what_a_person_put_off_or_left_alone_is_not_overruled(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
    state: ProblemState,
) -> None:
    await stuck_download(session_factory, services, state=state)

    result = await run(session_factory, actions, readings)

    assert result.problems == []
    assert services.radarr_fake.calls == []


async def test_a_closed_intervention_is_not_touched(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await stuck_download(session_factory, services, closed_at=NOW - timedelta(minutes=5))

    result = await run(session_factory, actions, readings)

    assert (result.problems, result.failed) == ([], [])
    assert services.radarr_fake.calls == []


@pytest.mark.parametrize("person", ["alex", "hermes"])
async def test_an_intervention_somebody_decided_about_is_left_to_them(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
    person: str,
) -> None:
    """Whoever pressed "Warten", put it off, left it alone or took that back keeps it: after
    the time is up, a card that comes back is not healed in the same minute."""
    await stuck_download(
        session_factory,
        services,
        state=ProblemState.OPEN,
        decided_by=person,
        decided_at=NOW - timedelta(hours=3),
    )

    result = await run(session_factory, actions, readings)

    assert (result.problems, result.failed, result.held) == ([], [], {"person": 1})
    assert services.radarr_fake.calls == []


async def test_an_intervention_that_comes_back_after_being_put_off_is_not_healed(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    later = NOW + timedelta(hours=2)
    seen = later - timedelta(minutes=1)
    waited = await stuck_download(
        session_factory, services, "Waited", hours=HOURS, queue_synced=seen, download_synced=seen
    )
    reopened = await stuck_download(
        session_factory,
        services,
        "Reopened",
        hours=HOURS,
        state=ProblemState.DISMISSED,
        queue_synced=seen,
        download_synced=seen,
    )
    await actions.run(waited.problem_id, Option.WAIT, actor="alex", who="Alex")
    async with session_factory() as session:
        await store.reopen(session, reopened.problem_id, actor="alex", now=NOW)
        row = await session.get(Problem, waited.problem_id)
        assert row is not None
        # What the detection does when the time of "Warten" is over.
        row.state, row.snoozed_until = ProblemState.OPEN, None
        await session.commit()
    current = LatestReadings()
    current.keep(Readings(at=later - timedelta(minutes=1)))

    result = await run(session_factory, actions, current, now=later)

    assert (result.skipped, result.problems) == (None, [])
    assert result.held == {"person": 2}


async def test_an_intervention_filmarr_tried_itself_stays_its_own(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    again = await stuck_download(
        session_factory,
        services,
        decided_by=SYSTEM,
        decided_at=NOW - PAUSE,
        action="blocklist_search",
        action_at=NOW - PAUSE,
        action_error="Radarr is not reachable",
    )

    assert (await run(session_factory, actions, readings)).problems == [again.problem_id]


@pytest.mark.parametrize(
    "kind", [ProblemKind.DOWNLOAD_FAILED, ProblemKind.IMPORT_BLOCKED, ProblemKind.NOT_FOUND]
)
async def test_only_a_stuck_download_is_let_go_of(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
    kind: ProblemKind,
) -> None:
    await stuck_download(session_factory, services, kind=kind)

    assert (await run(session_factory, actions, readings)).problems == []
    assert services.radarr_fake.calls == []


async def test_a_download_that_belongs_to_no_title_is_left_to_a_person(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)
    async with session_factory() as session:
        row = await session.get(Problem, stuck.problem_id)
        assert row is not None
        row.title_id = None
        await session.commit()

    assert (await run(session_factory, actions, readings)).problems == []


# ---------------------------------------------------------- what Filmarr knows for certain


async def test_without_a_recent_reading_of_the_services_nothing_is_done(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await stuck_download(session_factory, services)

    never = await run(session_factory, actions, LatestReadings())
    stale = LatestReadings()
    stale.keep(Readings(at=NOW - READINGS_FRESH - timedelta(minutes=1)))
    old = await run(session_factory, actions, stale)
    recent = LatestReadings()
    recent.keep(Readings(at=NOW - READINGS_FRESH))
    ok = await run(session_factory, actions, recent)

    assert (never.skipped, old.skipped, ok.skipped) == ("no_reading", "no_reading", None)
    assert ok.problems != []


@pytest.mark.parametrize(
    "reading",
    [
        ServiceReading(ServiceKind.SABNZBD, None, error="timed out"),
        ServiceReading(ServiceKind.QBITTORRENT, None, error="refused"),
        ServiceReading(
            ServiceKind.QBITTORRENT,
            None,
            client=ClientOverview(connection=ConnectionState.DISCONNECTED),
        ),
    ],
    ids=["usenet client away", "torrent client away", "no network"],
)
async def test_a_download_client_in_trouble_stops_everything(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
    reading: ServiceReading,
) -> None:
    """They stand still for the client's sake, not the release's."""
    await stuck_download(session_factory, services)
    trouble = LatestReadings()
    trouble.keep(Readings(at=NOW, services=(reading,)))

    result = await run(session_factory, actions, trouble)

    assert (result.problems, result.skipped) == ([], "clients")
    assert services.radarr_fake.calls == []


async def test_a_client_that_is_fine_or_only_firewalled_does_not_stop_it(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await stuck_download(session_factory, services)
    fine = LatestReadings()
    fine.keep(
        Readings(
            at=NOW,
            services=(
                ServiceReading(
                    ServiceKind.QBITTORRENT,
                    None,
                    client=ClientOverview(connection=ConnectionState.FIREWALLED),
                ),
                ServiceReading(ServiceKind.SABNZBD, None, client=ClientOverview()),
            ),
        )
    )

    assert (await run(session_factory, actions, fine)).skipped is None


async def test_the_time_starts_again_after_a_client_was_out_of_reach(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)
    # The VPN in front of qBittorrent was down 10 hours ago; since then everything is fine.
    away = LatestReadings()
    away.keep(
        Readings(
            at=NOW - timedelta(hours=10),
            services=(ServiceReading(ServiceKind.SABNZBD, None, error="timed out"),),
        )
    )
    away.keep(Readings(at=NOW - timedelta(minutes=1)))
    assert away.clients_at_fault_at == NOW - timedelta(hours=10)

    waiting = await run(session_factory, actions, away)
    away.clients_at_fault_at = NOW - timedelta(hours=49)
    due = await run(session_factory, actions, away)

    assert waiting.problems == []
    assert due.problems == [stuck.problem_id]
    [healed] = await events(session_factory, HEALED)
    assert healed.data["hours"] == 49  # counted from the end of the outage, not from the start


async def test_what_the_sync_saw_long_ago_is_not_acted_on(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    old = NOW - FRESH - timedelta(minutes=1)
    await stuck_download(session_factory, services, "Queue Old", queue_synced=old)
    await stuck_download(session_factory, services, "Client Old", download_synced=old)
    await stuck_download(session_factory, services, "No Queue", with_queue=False)

    result = await run(session_factory, actions, readings)

    assert result.problems == []
    assert result.held == {"stale": 3}
    assert services.radarr_fake.calls == []

    fresh = await stuck_download(
        session_factory, services, "Fresh", queue_synced=NOW - FRESH, download_synced=NOW - FRESH
    )
    assert (await run(session_factory, actions, readings)).problems == [fresh.problem_id]


async def test_a_download_no_client_reports_on_is_not_acted_on(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Radarr's queue alone says nothing about whether the client behind it is out of reach."""
    stuck = await stuck_download(session_factory, services)
    async with session_factory() as session:
        for item in await session.scalars(select(DownloadItem)):
            await session.delete(item)
        await session.commit()

    result = await run(session_factory, actions, readings)

    assert (result.problems, result.held) == ([], {"stale": 1})
    assert (await load(session_factory, stuck.problem_id)).action is None


async def test_an_intervention_that_was_just_acted_on_waits_an_hour(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    recent = await stuck_download(
        session_factory,
        services,
        "Recent",
        action="blocklist_search",
        action_at=NOW - PAUSE + timedelta(minutes=1),
        action_error="Radarr is not reachable",
    )
    older = await stuck_download(
        session_factory,
        services,
        "Older",
        action="blocklist_search",
        action_at=NOW - PAUSE,
        action_error="Radarr is not reachable",
    )

    result = await run(session_factory, actions, readings)

    assert result.problems == [older.problem_id]
    assert recent.problem_id not in result.problems
    assert result.held == {"pause": 1}


# --------------------------------------------------------------------------- how often


async def test_a_title_is_let_go_of_only_a_few_times_before_a_person_picks(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)
    await earlier_heals(session_factory, stuck.title_id, *[timedelta(days=n) for n in (1, 3, 6)])

    third = await run(session_factory, actions, readings)

    assert MAX_TRIES == 3
    assert (third.problems, third.held) == ([], {"cap": 1})
    assert services.radarr_fake.calls == []
    # The intervention stays open for a person.
    assert (await load(session_factory, stuck.problem_id)).state is ProblemState.OPEN


async def test_the_downloads_of_one_title_in_a_run_count_as_tries_too(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    first = await stuck_download(session_factory, services, "Shōgun", hours=HOURS + 4)
    more = [
        await stuck_download(
            session_factory, services, "Shōgun", title_id=first.title_id, part=part, hours=HOURS
        )
        for part in range(1, MAX_TRIES + 1)
    ]

    result = await run(session_factory, actions, readings)

    # Not every download of the series in one go: the same number of tries as over days.
    assert result.problems == [first.problem_id, *[m.problem_id for m in more]][:MAX_TRIES]
    assert len(services.radarr_fake.made("remove")) == MAX_TRIES
    attempts = [e.data["tries"] for e in await events(session_factory, HEALED)]
    assert attempts == list(range(1, MAX_TRIES + 1))


async def test_older_heals_and_other_titles_do_not_count(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)
    other = await stuck_download(session_factory, services, "Perfect Days")
    await earlier_heals(
        session_factory,
        stuck.title_id,
        TRIES_WINDOW + timedelta(minutes=1),
        TRIES_WINDOW + timedelta(days=30),
        timedelta(days=2),
    )
    await earlier_heals(session_factory, other.title_id, *[timedelta(days=1)] * MAX_TRIES)

    result = await run(session_factory, actions, readings)

    assert result.problems == [stuck.problem_id]  # not the other one: it has had its tries
    [*_, healed] = await events(session_factory, HEALED)
    assert (healed.data["tries"], healed.data["max_tries"]) == (2, MAX_TRIES)
    assert healed.message is not None and healed.message.endswith("(Versuch 2 von 3).")


async def test_only_heals_count_as_tries_and_not_the_other_events_of_the_title(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)
    async with session_factory() as session:
        for kind in (
            "problem.opened",
            "action.download_removed",
            "release.grabbed",
            "problem.heal",
        ):
            record(
                session,
                kind,
                "(test)",
                title_id=stuck.title_id,
                occurred_at=NOW - timedelta(days=1),
            )
        await session.commit()

    result = await run(session_factory, actions, readings)

    assert result.problems == [stuck.problem_id]
    [healed] = await events(session_factory, HEALED)
    assert healed.data["tries"] == 1


def test_the_documented_numbers() -> None:
    """The docs, the changelog and the settings page name these; a change has to be on purpose."""
    assert timedelta(minutes=15) == FRESH
    assert timedelta(minutes=30) == READINGS_FRESH
    assert timedelta(hours=1) == PAUSE
    assert timedelta(days=14) == TRIES_WINDOW
    assert (5, timedelta(minutes=10), 3) == (PER_WINDOW, WINDOW, MAX_TRIES)
    defaults = ProblemSettings()
    assert (defaults.heal_stalled, defaults.heal_after_hours) == (False, 48)
    for fine in (1, 720):
        assert ProblemSettings(heal_after_hours=fine).heal_after_hours == fine
    for wrong in (0, 721):
        with pytest.raises(ValidationError):
            ProblemSettings(heal_after_hours=wrong)


# ------------------------------------------------------------------------------ failures


async def test_a_service_that_cannot_do_it_is_counted_and_does_not_stop_the_others(
    session_factory: async_sessionmaker[AsyncSession],
    readings: LatestReadings,
) -> None:
    services = FakeServices()
    first = await stuck_download(session_factory, services, "Gone", hours=HOURS + 5)
    second = await stuck_download(session_factory, services, "Still There")
    services.radarr_fake.entries = [  # the download of the first left the queue by itself
        entry for entry in services.radarr_fake.entries if entry.id != first.title_id + 300
    ]

    result = await heal_stalled(
        session_factory,
        Actions(session_factory, services, clock=lambda: NOW),
        readings,
        switched_on(),
        now=NOW,
    )

    assert (result.failed, result.problems) == ([first.problem_id], [second.problem_id])
    assert result.summary() == {"healed": 1, "failed": 1}
    assert (await load(session_factory, first.problem_id)).action_error is not None
    # Only what was done is told.
    assert [e.data["problem_id"] for e in await events(session_factory, HEALED)] == [
        second.problem_id
    ]


async def test_a_missing_connection_is_a_failure_and_not_a_crash(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    stuck = await stuck_download(session_factory, services)
    services.missing.add(ServiceKind.RADARR)

    result = await run(session_factory, actions, readings)

    assert (result.problems, result.failed) == ([], [stuck.problem_id])
    assert await events(session_factory, HEALED) == []


async def test_an_unexpected_fault_does_not_take_the_detection_down(
    readings: LatestReadings,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Broken:
        async def run(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("the adapter fell over")

    stuck = await stuck_download(session_factory, services)

    result = await heal_stalled(
        session_factory, cast(Actions, Broken()), readings, switched_on(), now=NOW
    )

    assert (result.problems, result.failed) == ([], [stuck.problem_id])
    assert "the adapter fell over" in caplog.text


async def test_a_history_that_cannot_be_written_does_not_undo_what_was_done(
    actions: Actions,
    services: FakeServices,
    readings: LatestReadings,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the database is locked")

    monkeypatch.setattr(heal, "_tell", broken)
    stuck = await stuck_download(session_factory, services)

    result = await run(session_factory, actions, readings)

    # The download is gone, so the sync and the detection still get to look at it.
    assert (result.problems, result.failed) == ([stuck.problem_id], [])
    assert len(result.outcomes) == 1
    assert "the database is locked" in caplog.text


async def test_an_option_that_is_refused_is_counted_as_failed(
    readings: LatestReadings,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    class Refusing:
        async def run(self, *args: Any, **kwargs: Any) -> Any:
            raise ActionError("closed", "intervention is resolved")

    stuck = await stuck_download(session_factory, services)

    result = await heal_stalled(
        session_factory, cast(Actions, Refusing()), readings, switched_on(), now=NOW
    )

    assert result.failed == [stuck.problem_id]


# --------------------------------------------------------------------------- the words


def test_the_sentence_in_both_languages() -> None:
    facts = {
        "kind": "movie",
        "service": "radarr",
        "progress": 20,
        "tries": 2,
        "max_tries": 3,
        "release": "Old.Release.2023.1080p-OLD",
    }
    span = timedelta(hours=50)

    german = texts.healed("de", facts, name="Anatomy of a Fall", year=2023, span=span)
    english = texts.healed("en", facts, name="Anatomy of a Fall", year=2023, span=span)

    assert german == (
        "Der Download von „Anatomy of a Fall“ (Film, 2023) stand seit 2 Tagen still "
        "(20 % geladen). Filmarr hat ihn entfernt und das Release gesperrt, Radarr sucht ein "
        "anderes (Versuch 2 von 3)."
    )
    assert english == (
        "The download of “Anatomy of a Fall” (film, 2023) had stood still for 2 days "
        "(20 % loaded). Filmarr removed it and blocked the release, Radarr searches for another "
        "(attempt 2 of 3)."
    )


def test_a_release_without_a_title_and_without_numbers_still_makes_a_sentence() -> None:
    facts = {"service": "sonarr", "release": "Severance.S02.1080p"}

    german = texts.healed("de", facts, name=None, span=timedelta(hours=26))
    english = texts.healed("en", facts, name=None, span=timedelta(minutes=30))

    assert german == (
        "Der Download von „Severance.S02.1080p“ stand seit 26 Std. still. Filmarr hat ihn entfernt "
        "und das Release gesperrt, Sonarr sucht ein anderes."
    )
    assert english == (
        "The download of “Severance.S02.1080p” had stood still for 30 min. Filmarr removed it "
        "and blocked the release, Sonarr searches for another."
    )


# ------------------------------------------------------------------------------ the job


@pytest.fixture
async def stopped(app: FastAPI) -> FastAPI:
    """No worker: the jobs the detection queues stay in the table to be looked at."""
    await app.state.job_worker.stop()
    return app


async def detect(app: FastAPI) -> Any:
    handler = app.state.job_registry.require(problem_jobs.DETECT).handler
    return await handler(
        JobContext(job_id=0, kind=problem_jobs.DETECT, payload={}, attempt=1, max_attempts=1)
    )


async def queued(app: FastAPI) -> set[str]:
    async with app.state.session_factory() as session:
        return set((await session.scalars(select(Job.kind))).all())


async def stuck_in_the_app(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> tuple[FakeServices, Stuck]:
    """A download that stood for two days, as the detection of this very moment finds it, and
    services that were read a minute ago."""
    services = FakeServices()
    actions = Actions(app.state.session_factory, services)
    monkeypatch.setattr(problem_jobs, "get_actions", lambda context: actions)
    now = utcnow()
    stuck = await stuck_download(app.state.session_factory, services, now=now)
    get_readings(app.state.context).keep(Readings(at=now - timedelta(minutes=1)))
    return services, stuck


async def test_the_detection_lets_go_of_a_stuck_download_when_it_is_switched_on(
    stopped: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    services, stuck = await stuck_in_the_app(stopped, monkeypatch)
    await stopped.state.settings_store.update(
        "problems", {"heal_stalled": True, "heal_after_hours": 48}
    )

    summary = await detect(stopped)

    assert summary["healed"] == 1 and summary["failed"] == 0
    assert services.radarr_fake.made("remove") == [(stuck.title_id + 300, True, True, False)]
    # The sync and the detection look at what changed, the history tells it.
    assert {"sync.now", "problems.detect"} <= await queued(stopped)
    [healed] = await events(stopped.state.session_factory, HEALED)
    assert healed.data["problem_id"] == stuck.problem_id


async def test_the_detection_leaves_a_stuck_download_alone_by_default(
    stopped: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    services, stuck = await stuck_in_the_app(stopped, monkeypatch)

    summary = await detect(stopped)

    assert "healed" not in summary
    assert services.radarr_fake.calls == []
    row = await load(stopped.state.session_factory, stuck.problem_id)
    assert (row.state, row.action) == (ProblemState.OPEN, None)
    assert await events(stopped.state.session_factory, HEALED) == []


async def test_the_time_of_the_setting_is_the_one_the_detection_waits(
    stopped: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    services, _stuck = await stuck_in_the_app(stopped, monkeypatch)
    store = stopped.state.settings_store
    await store.update("problems", {"heal_stalled": True, "heal_after_hours": 72})

    waiting = await detect(stopped)
    await store.update("problems", {"heal_after_hours": 24})
    due = await detect(stopped)

    assert (waiting["healed"], due["healed"]) == (0, 1)
    assert [call[0] for call in services.radarr_fake.calls] == ["remove"]
