"""Reports to the agent (core/hermes/reports, channels/hermes.py): which events become which
report, for which titles, and how they reach the agent's webhook, over the demo world."""

import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.channels import ChannelSet, channel_set
from filmarr.config import Settings
from filmarr.core.events import record
from filmarr.core.hermes import HermesTools
from filmarr.core.hermes import reports as reports_package
from filmarr.core.hermes.follow import follow_title
from filmarr.core.notifications.dispatch import Dispatcher, NotificationFailedError
from filmarr.core.titles import events
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.notifications import NotificationDelivery
from filmarr.db.models.titles import Title, TitleKind
from filmarr.integrations.base import ServiceKind
from tests.support import DropIn
from tests.sync.support import SyncWorld, sync_world

SECRET = "a-secret-of-the-route-0123456789"
WEBHOOK = "http://hermes:8644/webhooks/filmarr"
PUBLIC = "https://requests.example.com"
ALEX = 1


@dataclass
class FakeHermes:
    """The webhook platform of Hermes: checks the signature like ``signature: generic`` and
    answers a wrong one with 404."""

    status: int = 202
    posts: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        timestamp = request.headers["X-Webhook-Timestamp"]
        expected = hmac.new(
            SECRET.encode(), timestamp.encode() + b"." + request.content, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, request.headers.get("X-Webhook-Signature-V2", "")):
            return httpx.Response(404, json={"error": "Unknown route"})
        self.posts.append(request)
        return httpx.Response(self.status, json={"status": "accepted"})

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(post.content) for post in self.posts]

    def texts(self) -> list[str]:
        return [body["text"] for body in self.bodies()]


class Queue:
    """The job queue as the dispatcher sees it: remembers which events are to be sent."""

    def __init__(self) -> None:
        self.event_ids: list[int] = []

    async def enqueue(
        self,
        kind: str,
        payload: Mapping[str, Any] | None = None,
        *,
        dedupe_key: str | None = None,
        session: AsyncSession | None = None,
    ) -> object:
        assert payload is not None
        self.event_ids.append(payload["event_id"])
        return None


@dataclass
class Reports:
    app: FastAPI
    demo: SyncWorld
    hermes: FakeHermes
    queue: Queue
    dispatcher: Dispatcher

    async def later(self, minutes: float) -> list[dict[str, Any]]:
        """Let the demo world move on, then send what the channel wants. Returns what arrived."""
        self.demo.clock.advance(minutes=minutes)
        await self.demo.make_all_due()
        await self.demo.all_beats()
        return await self.deliver()

    async def deliver(self) -> list[dict[str, Any]]:
        already = len(self.hermes.posts)
        await self.dispatcher.collect()
        for event_id in self.queue.event_ids:
            await self.dispatcher.send(event_id)
        self.queue.event_ids.clear()
        return self.hermes.bodies()[already:]

    async def settings(self, **values: Any) -> None:
        await self.app.state.settings_store.update("hermes_reports", values)

    async def title(self, name: str) -> Title:
        return await self.demo.title(name)

    async def record(self, event_type: str, title: Title | None = None, **data: Any) -> Event:
        async with self.app.state.session_factory() as session:
            event = record(
                session,
                event_type,
                f"{event_type} (test)",
                title_id=title.id if title is not None else None,
                data=data,
            )
            await session.commit()
            return event


@pytest.fixture
async def reports(app: FastAPI, settings: Settings) -> Reports:
    """The demo world after its first sync, reports on and filled in, a fake Hermes behind the
    webhook and a dispatcher that knows only the channel ``hermes``."""
    await app.state.job_worker.stop()
    demo = await sync_world(app.state.session_factory, settings.config_dir)
    await demo.all_beats()
    channels: ChannelSet = app.state.context.service(channel_set)
    hermes = FakeHermes()
    channels.tools.transport = httpx.MockTransport(hermes)
    channels.tools.clock = demo.clock
    queue = Queue()
    dispatcher = Dispatcher(
        session_factory=app.state.session_factory,
        settings=app.state.settings_store,
        queue=queue,
        channels=lambda: [channel for channel in channels.all() if channel.name == "hermes"],
        clock=demo.clock,
    )
    await dispatcher.collect()  # the first pass only remembers where the history ends
    store = app.state.settings_store
    await store.update("hermes", {"seerr_user_id": ALEX})
    await store.update("general", {"public_url": PUBLIC})
    await store.update(
        "hermes_reports", {"enabled": True, "webhook_url": WEBHOOK, "webhook_secret": SECRET}
    )
    return Reports(app, demo, hermes, queue, dispatcher)


def _tools(reports: Reports) -> HermesTools:
    return HermesTools(
        session_factory=reports.app.state.session_factory,
        settings_store=reports.app.state.settings_store,
        services=lambda: None,  # type: ignore[arg-type,return-value]
        clock=reports.demo.clock,
    )


async def _jellyfin_off(reports: Reports) -> None:
    async with reports.app.state.session_factory() as session:
        await session.execute(
            update(Connection).where(Connection.kind == ServiceKind.JELLYFIN).values(enabled=False)
        )
        await session.commit()


# ------------------------------------------------------------------------------- arrivals


async def test_the_series_the_agent_requested_is_reported_when_its_season_is_in_jellyfin(
    reports: Reports,
) -> None:
    arrived = await reports.later(14)

    # Oppenheimer arrived as well, but Ben requested it: the agent does not follow it.
    [severance] = arrived
    title = await reports.title("Severance")
    assert severance["text"] == (
        "„Severance“ (Serie, 2022), Staffel 2 ist jetzt vollständig in Jellyfin. "
        f"{severance['jellyfin_url']}"
    )
    assert severance == {
        "source": "filmarr",
        "event_type": "request.available",
        "kind": "available",
        "text": severance["text"],
        "language": "de",
        "occurred_at": "2026-12-10T12:13:00+00:00",
        "title": {
            "title_id": title.id,
            "kind": "series",
            "name": "Severance",
            "year": 2022,
            "tmdb_id": 95396,
            "tvdb_id": 371980,
            "status": "complete",
        },
        "link": f"{PUBLIC}/titles/{title.id}",
        "request": {
            "request_id": 20,
            "status": "completed",
            "seasons": [2],
            "requested_by": "Alex",
        },
        "jellyfin_url": severance["jellyfin_url"],
        "in_jellyfin": True,
        "seasons": [2],
        "new_episodes": 6,
        "new_in_seasons": [2],
        "episodes": 10,
        "episodes_there": 10,
    }
    assert severance["jellyfin_url"].startswith("http://jellyfin.demo.invalid/web/")


async def test_a_report_is_signed_and_keeps_its_id_when_sent_again(reports: Reports) -> None:
    await reports.later(14)

    [post] = reports.hermes.posts
    async with reports.app.state.session_factory() as session:
        available = await session.scalar(
            select(Event)
            .where(Event.event_type == events.TITLE_AVAILABLE)
            .order_by(Event.id.desc())
        )
        [row] = (await session.scalars(select(NotificationDelivery))).all()
    assert available is not None
    assert post.url == WEBHOOK
    assert post.headers["X-Webhook-Timestamp"] == str(int(reports.demo.clock().timestamp()))
    assert post.headers["X-Request-ID"] == f"filmarr-event-{available.id}"
    assert post.headers["Content-Type"] == "application/json"
    assert (row.channel, row.recipient, row.status) == ("hermes", "hermes", "sent")
    assert row.title.startswith("„Severance“ (Serie, 2022), Staffel 2 ist jetzt vollständig")


async def test_a_title_the_agent_asked_about_is_reported_too(reports: Reports) -> None:
    status = await _tools(reports).call("get_status", {"query": "Oppenheimer"})

    arrived = await reports.later(14)

    assert status["text"].endswith("Filmarr meldet sich, sobald es da ist.")
    assert [body["title"]["name"] for body in arrived] == ["Oppenheimer", "Severance"]
    assert arrived[0]["text"] == (
        f"„Oppenheimer“ (Film, 2023) ist jetzt in Jellyfin. {arrived[0]['jellyfin_url']}"
    )
    assert arrived[0]["request"] == {
        "request_id": 4,
        "status": "completed",
        "requested_by": "Ben",
    }


async def test_a_title_followed_before_filmarr_knew_it_is_found_by_its_tmdb_id(
    reports: Reports,
) -> None:
    async with reports.app.state.session_factory() as session:
        await follow_title(
            session,
            None,
            kind=TitleKind.MOVIE,
            tmdb_id=872585,
            name="Oppenheimer",
            reason="requested",
        )
        await session.commit()

    arrived = await reports.later(14)

    assert [body["title"]["name"] for body in arrived] == ["Oppenheimer", "Severance"]


async def test_with_all_requests_every_requested_title_is_reported(reports: Reports) -> None:
    await reports.settings(all_requests=True)

    arrived = await reports.later(14)

    assert [body["title"]["name"] for body in arrived] == ["Oppenheimer", "Severance"]


async def test_new_episodes_of_a_season_that_is_not_complete_yet(reports: Reports) -> None:
    severance = await reports.title("Severance")
    await reports.record(
        events.TITLE_AVAILABLE,
        severance,
        url="http://jellyfin.demo.invalid/web/#/details?id=sev",
        episodes=13,
        new_episodes=2,
        new_seasons=[2],
        seasons={"1": 9, "2": 4},
    )

    [partly] = await reports.deliver()

    assert partly["kind"] == "partially_available"
    assert partly["event_type"] == "request.partially_available"
    assert partly["text"] == (
        "Neu in Jellyfin: 2 Folgen von „Severance“ (Serie, 2022), Staffel 2. "
        "4 von 10 Folgen sind da. http://jellyfin.demo.invalid/web/#/details?id=sev"
    )
    assert (partly["new_episodes"], partly["new_in_seasons"]) == (2, [2])
    assert (partly["episodes"], partly["episodes_there"]) == (10, 4)


async def test_without_the_seasons_named_the_last_arrival_tells_which_grew(
    reports: Reports,
) -> None:
    severance = await reports.title("Severance")
    for count in (3, 4):
        await reports.record(
            events.TITLE_AVAILABLE,
            severance,
            new_episodes=1,
            seasons={"1": 9, "2": count},
        )

    first, second = await reports.deliver()

    assert first["new_in_seasons"] == [1, 2]
    assert second["new_in_seasons"] == [2]
    assert second["text"] == (
        "Neu in Jellyfin: eine Folge von „Severance“ (Serie, 2022), Staffel 2. "
        "4 von 10 Folgen sind da."
    )


async def test_with_jellyfin_the_import_is_not_reported(reports: Reports) -> None:
    await reports.record(events.TITLE_IMPORTED, await reports.title("Dune: Part Two"))

    assert await reports.deliver() == []


async def test_without_jellyfin_the_import_is_the_arrival(reports: Reports) -> None:
    await _jellyfin_off(reports)
    await reports.record(events.TITLE_IMPORTED, await reports.title("Dune: Part Two"))
    await reports.record(
        events.TITLE_IMPORTED,
        await reports.title("Severance"),
        seasons=[2],
        episodes=[{"season": 2, "episode": number} for number in (5, 6)],
    )

    film, series = await reports.deliver()

    assert film["text"] == "„Dune: Part Two“ (Film, 2024) ist geladen und importiert."
    assert film["in_jellyfin"] is False
    assert "jellyfin_url" not in film
    assert series["kind"] == "partially_available"
    assert series["text"] == (
        "Neu geladen: 2 Folgen von „Severance“ (Serie, 2022), Staffel 2. 4 von 10 Folgen sind da."
    )


# --------------------------------------------------------------------- declined, problems


async def test_a_declined_request_names_who_declined_it(reports: Reports) -> None:
    batman = await reports.title("The Batman Part II")
    await reports.record(
        events.REQUEST_DECLINED,
        batman,
        request_id=9,
        status="declined",
        seasons=[],
        requested_by="Alex",
        decided_by="Anna",
    )
    await reports.record(events.REQUEST_DECLINED, batman, request_id=9, status="declined")

    by_anna, plain = await reports.deliver()

    assert (
        by_anna["text"]
        == "Anna hat die Anfrage für „The Batman Part II“ (Film, 2027) in Seerr abgelehnt."
    )
    assert by_anna["event_type"] == "request.declined"
    assert by_anna["decided_by"] == "Anna"
    assert by_anna["request"] == {"request_id": 9, "status": "declined", "requested_by": "Alex"}
    assert (
        plain["text"]
        == "Die Anfrage für „The Batman Part II“ (Film, 2027) wurde in Seerr abgelehnt."
    )


async def test_problems_say_what_failed_and_link_the_title(reports: Reports) -> None:
    await reports.settings(all_requests=True)
    dune = await reports.title("Dune: Part Two")
    severance = await reports.title("Severance")
    civil_war = await reports.title("Civil War")
    await reports.record(events.DOWNLOAD_FAILED, dune, reason="Not enough free space")
    await reports.record(events.DOWNLOAD_FAILED, severance, seasons=[2], episodes=[])
    await reports.record(events.REQUEST_FAILED, civil_war, request_id=12)

    failed, plain, request = await reports.deliver()

    assert failed["text"] == (
        "Der Download von „Dune: Part Two“ (Film, 2024) ist fehlgeschlagen: Not enough free "
        f"space. {PUBLIC}/titles/{dune.id}"
    )
    assert (failed["kind"], failed["problem"], failed["reason"]) == (
        "problem",
        "download_failed",
        "Not enough free space.",
    )
    assert plain["text"] == (
        "Der Download von „Severance“ (Serie, 2022), Staffel 2 ist fehlgeschlagen. "
        f"{PUBLIC}/titles/{severance.id}"
    )
    assert request["text"] == (
        "Seerr konnte die Anfrage für „Civil War“ (Film, 2024) nicht an Radarr geben. "
        f"{PUBLIC}/titles/{civil_war.id}"
    )
    assert request["problem"] == "request_failed"


async def test_titles_the_agent_does_not_follow_stay_quiet(reports: Reports) -> None:
    await reports.record(events.DOWNLOAD_FAILED, await reports.title("Perfect Days"))
    await reports.record("title.added", await reports.title("Dune: Part Two"))

    assert await reports.deliver() == []


# ---------------------------------------------------------------------------- services


async def test_a_service_going_down_and_up_is_reported_for_any_title(reports: Reports) -> None:
    await reports.app.state.settings_store.update("hermes", {"language": "en"})
    await reports.record(
        "connection.down", kind="sonarr", name="Sonarr", state="unreachable", error="timed out"
    )
    await reports.record("connection.down", kind="radarr", name="Radarr 4K", state="auth_failed")
    await reports.record("connection.up", kind="sonarr", name="Sonarr", state="ok")

    down, refused, up = await reports.deliver()

    assert down == {
        "source": "filmarr",
        "event_type": "service.down",
        "kind": "service",
        "text": "Sonarr is not reachable.",
        "language": "en",
        "occurred_at": down["occurred_at"],
        "link": f"{PUBLIC}/settings/connections",
        "service": {
            "kind": "sonarr",
            "name": "Sonarr",
            "state": "unreachable",
            "problem": "timed out",
        },
    }
    assert refused["text"] == "Radarr 4K does not let Filmarr in."
    assert (up["event_type"], up["text"]) == ("service.up", "Sonarr is reachable again.")
    assert "problem" not in up["service"]


# ------------------------------------------------------------------- switched off, refused


async def test_nothing_goes_out_while_the_reports_are_off_or_not_filled_in(
    reports: Reports,
) -> None:
    await reports.settings(enabled=False)
    await reports.record("connection.down", kind="sonarr", name="Sonarr", state="unreachable")
    assert await reports.deliver() == []

    await reports.settings(enabled=True, webhook_url="")
    await reports.record("connection.down", kind="sonarr", name="Sonarr", state="unreachable")
    assert await reports.deliver() == []
    assert reports.queue.event_ids == []


async def test_a_report_hermes_refuses_is_tried_again_and_the_secret_stays_out_of_the_log(
    reports: Reports, caplog: pytest.LogCaptureFixture
) -> None:
    await reports.settings(webhook_secret="not-the-secret-hermes-knows-0123")
    event = await reports.record("connection.down", kind="sonarr", name="Sonarr")
    await reports.dispatcher.collect()

    with pytest.raises(NotificationFailedError):
        await reports.dispatcher.send(event.id)

    async with reports.app.state.session_factory() as session:
        [row] = (await session.scalars(select(NotificationDelivery))).all()
    assert (row.channel, row.status, row.attempts) == ("hermes", "failed", 1)
    assert "404" in (row.error or "")
    assert "not-the-secret" not in (row.error or "") + caplog.text
    assert reports.hermes.posts == []


# ------------------------------------------------------------------- kinds of other areas


async def test_an_area_adds_its_kinds_of_report_by_itself(
    reports: Reports, drop_in: DropIn
) -> None:
    drop_in(
        reports_package,
        "probe",
        """
from filmarr.core.hermes.reports import ReportSpec


async def build(context):
    return context.report("decision", context.say("report.available", title=context.label()))


REPORTS = (ReportSpec(("intervention.opened",), build),)
""",
    )
    reports_package.specs.cache_clear()
    try:
        await reports.record("intervention.opened", await reports.title("Severance"))
        await reports.record("intervention.opened", await reports.title("Perfect Days"))
        [decision] = await reports.deliver()
    finally:
        reports_package.specs.cache_clear()

    assert (decision["kind"], decision["event_type"]) == ("decision", "request.decision")
    assert decision["text"] == "„Severance“ (Serie, 2022) ist jetzt in Jellyfin."


def test_an_event_reported_twice_is_refused(drop_in: DropIn) -> None:
    drop_in(
        reports_package,
        "twice",
        """
from filmarr.core.hermes.reports import ReportSpec


async def build(context):
    return None


REPORTS = (ReportSpec(("connection.down",), build),)
""",
    )
    reports_package.specs.cache_clear()
    try:
        with pytest.raises(TypeError, match="reported twice"):
            reports_package.specs()
    finally:
        reports_package.specs.cache_clear()
