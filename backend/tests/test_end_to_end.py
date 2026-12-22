"""The whole way of a request, end to end (FP-24.2, #103).

The chat agent asks for a title over ``/mcp``, Seerr approves it, Radarr or Sonarr grabs a
release, SABnzbd loads it, it is imported, Jellyfin has it, and the agent hears about it on its
webhook. Everything runs as in ``FILMARR_DEMO=1``: the adapters of the demo world behind the
real connections, the real sync, the real notification dispatch. Only the agent (MCP client and
webhook) is played by the test, and the clock is the test's: the sync runs each source when its
turn has come, as in the running application.

The titles nobody has asked for yet and their fates are in ``filmarr/demo/asked.py``.
"""

from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from filmarr.channels import ChannelSet, channel_set
from filmarr.config import Settings
from filmarr.connections import get_connections
from filmarr.core.hermes.access import create_token
from filmarr.core.notifications.dispatch import Dispatcher
from filmarr.core.sync import Syncer
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleStatus
from filmarr.demo import DemoWorld, adapters
from filmarr.demo.asked import FAILURE, HANGING
from filmarr.jobs.handlers import problems as problem_jobs
from filmarr.jobs.registry import JobContext, RetryLater
from filmarr.main import create_app
from tests.hermes.test_reports import SECRET, WEBHOOK, FakeHermes, Queue
from tests.sync.support import Clock

START = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
AGENT = 4
"""The Seerr account of the agent: "Hermes" in the demo world."""
PUBLIC = "https://requests.example.com"
MCP_URL = "http://filmarr.test/mcp"


@dataclass
class Way:
    """Filmarr in demo mode, the agent, and the clock that moves the world."""

    app: FastAPI
    clock: Clock
    world: DemoWorld
    syncer: Syncer
    dispatcher: Dispatcher
    hermes: FakeHermes
    queue: Queue
    token: str

    @property
    def reports(self) -> list[dict[str, Any]]:
        return self.hermes.bodies()

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """One tool call over ``/mcp``, as the agent makes it."""
        async with (
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://filmarr.test",
                headers={"Authorization": f"Bearer {self.token}"},
            ) as http,
            Client(
                streamable_http_client(MCP_URL, http_client=http, terminate_on_close=False),
                mode="auto",
            ) as client,
        ):
            answer = await client.call_tool(tool, arguments)
        assert answer.is_error is not True, answer.content
        content: dict[str, Any] | None = answer.structured_content
        assert content is not None
        return content

    async def wait(self, minutes: float) -> None:
        """Let the world move on in steps of half a minute. Each step runs the beats of the sync
        (each source only when it is due) and sends what the agent is to hear."""
        for _step in range(int(minutes * 2)):
            self.clock.advance(seconds=30)
            await self.syncer.slow()
            await self.syncer.medium()
            await self.syncer.fast()
            await self.deliver()

    async def deliver(self) -> None:
        await self.dispatcher.collect()
        for event_id in self.queue.event_ids:
            await self.dispatcher.send(event_id)
        self.queue.event_ids.clear()

    async def title(self, name: str) -> Title:
        async with self.app.state.session_factory() as session:
            title: Title = (await session.scalars(select(Title).where(Title.name == name))).one()
            return title

    async def statuses(self, name: str, minutes: float) -> list[TitleStatus]:
        """Every status the title passes through while the world moves on for ``minutes``."""
        seen: list[TitleStatus] = []
        for _step in range(int(minutes * 2)):
            await self.wait(0.5)
            status = (await self.title(name)).status
            if not seen or seen[-1] is not status:
                seen.append(status)
        return seen

    async def events(self, name: str) -> list[str]:
        title = await self.title(name)
        async with self.app.state.session_factory() as session:
            found = await session.scalars(
                select(Event.event_type).where(Event.title_id == title.id).order_by(Event.id)
            )
            return list(found.all())


@pytest.fixture
async def way(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Way]:
    settings = Settings(config_dir=tmp_path / "config", static_dir=tmp_path / "static", demo=True)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        await app.state.job_worker.stop()  # the test runs the sync and the dispatch itself
        clock = Clock(START)
        world = DemoWorld.at(START, clock)
        monkeypatch.setattr(adapters, "_shared", world)
        monkeypatch.setattr(problem_jobs, "utcnow", clock)  # the jobs problems.* look at this
        context = app.state.context
        syncer = Syncer(app.state.session_factory, get_connections(context), clock=clock)
        await syncer.slow()
        await syncer.medium()
        await syncer.fast()

        channels: ChannelSet = context.service(channel_set)
        hermes = FakeHermes()
        channels.tools.transport = httpx.MockTransport(hermes)
        channels.tools.clock = clock
        queue = Queue()
        dispatcher = Dispatcher(
            session_factory=app.state.session_factory,
            settings=app.state.settings_store,
            queue=queue,
            channels=lambda: [channel for channel in channels.all() if channel.name == "hermes"],
            clock=clock,
        )
        await dispatcher.collect()  # the first pass only remembers where the history ends

        store = app.state.settings_store
        await store.update("general", {"public_url": PUBLIC})
        await store.update("hermes", {"enabled": True, "seerr_user_id": AGENT})
        await store.update(
            "hermes_reports", {"enabled": True, "webhook_url": WEBHOOK, "webhook_secret": SECRET}
        )
        token = await create_token(store)
        yield Way(app, clock, world, syncer, dispatcher, hermes, queue, token)


# ------------------------------------------------------------------------------ arrives


async def test_a_film_the_agent_asks_for_arrives_and_the_agent_hears_it(way: Way) -> None:
    found = await way.call("search_media", {"query": "Holdovers"})
    [hit] = found["results"]
    assert (hit["kind"], hit["tmdb_id"], hit["state"]) == ("movie", 840430, "not_requested")

    asked = await way.call("request_media", {"kind": "movie", "tmdb_id": 840430})

    assert asked["result"] == "requested"
    assert asked["request"]["status"] == "approved"  # no approval needed
    assert asked["followed"] is True

    seen = await way.statuses("The Holdovers", minutes=9)

    # Without webhooks Filmarr hears that Radarr has the film when Radarr grabs a release, or
    # at the next full read of Radarr (every 30 minutes): "wanted" does not show in between.
    assert seen == [
        TitleStatus.APPROVED,  # Seerr approved it
        TitleStatus.DOWNLOADING,  # Radarr grabbed a release, it loads in SABnzbd
        TitleStatus.IMPORTING,  # loaded, Radarr is about to import it
        TitleStatus.IMPORTED,
        TitleStatus.COMPLETE,  # in Jellyfin, and Bazarr misses no subtitles
    ]
    assert await way.events("The Holdovers") == [
        "request.created",
        "request.approved",
        "title.added",
        "release.grabbed",
        "title.imported",
        "title.available",
    ]
    [report] = way.reports
    title = await way.title("The Holdovers")
    assert report["kind"] == "available"
    assert report["event_type"] == "request.available"
    assert report["text"] == (
        "„The Holdovers“ (Film, 2023) ist jetzt in Jellyfin. " + report["jellyfin_url"]
    )
    assert report["jellyfin_url"].startswith("http://jellyfin.demo.invalid/web/#/details?id=")
    assert report["link"] == f"{PUBLIC}/titles/{title.id}"
    assert report["request"]["requested_by"] == "Hermes"

    status = await way.call("get_status", {"query": "The Holdovers"})
    assert "in Jellyfin" in status["text"]


async def test_seasons_of_a_series_the_agent_asks_for_arrive(way: Way) -> None:
    asked = await way.call("request_media", {"kind": "series", "tmdb_id": 83867, "seasons": [1]})
    assert asked["result"] == "requested"
    assert asked["request"]["seasons"] == [1]

    await way.wait(9)

    title = await way.title("Andor")
    assert title.status is TitleStatus.COMPLETE  # season 2 was not asked for, it does not count
    [report] = way.reports
    assert report["kind"] == "available"
    # Sonarr watches season 1 only, so that is the whole series as far as Filmarr is concerned.
    assert report["text"].startswith("„Andor“ (Serie, 2022) ist jetzt in Jellyfin.")
    assert (report["seasons"], report["episodes"], report["episodes_there"]) == ([1], 12, 12)


# ----------------------------------------------------------------------- goes wrong


async def test_a_failed_download_is_a_problem_the_agent_hears_about(way: Way) -> None:
    await way.call("request_media", {"kind": "movie", "tmdb_id": 965150})

    await way.wait(5)

    title = await way.title("Aftersun")
    assert (title.status, title.problem) == (TitleStatus.DOWNLOADING, "download_failed")
    [report] = way.reports
    assert report["kind"] == "problem"
    assert report["problem"] == "download_failed"
    assert report["reason"] == f"{FAILURE}."
    assert report["text"].startswith("Der Download von „Aftersun“ (Film, 2022)")
    assert FAILURE in report["text"]


async def test_a_stuck_import_is_a_problem_the_agent_can_ask_about(way: Way) -> None:
    await way.call("request_media", {"kind": "movie", "tmdb_id": 758866})

    await way.wait(8)

    title = await way.title("Drive My Car")
    assert (title.status, title.problem) == (TitleStatus.IMPORTING, "import_blocked")
    assert title.problem_detail == HANGING
    status = await way.call("get_status", {"query": "Drive My Car"})
    assert "der Import hängt und wartet auf einen Menschen" in status["text"]

    await _detect_problems(way)
    await way.deliver()

    [report] = way.reports
    assert report["kind"] == "decision"
    assert report["text"].startswith("Radarr importiert „Drive My Car“ (Film, 2021) nicht")
    assert "Das braucht eine Entscheidung in Filmarr." in report["text"]
    assert "options" not in report["decision"]  # the agent may not answer it

    await way.app.state.settings_store.update("hermes", {"decisions": True})
    listed = await way.call("list_decisions", {"kind": "import_blocked"})
    [decision] = [
        d for d in listed["decisions"] if d.get("title", {}).get("title") == "Drive My Car"
    ]
    options = [(option["option"], option["tool"]) for option in decision["options"]]
    assert options[:3] == [
        ("import", "manual_import"),
        ("other_release", "find_releases"),
        ("remove", "remove_download"),
    ]


# ------------------------------------------------------------------------ nothing found


async def _detect_problems(way: Way) -> None:
    """Run what the Eingriffe (FP-14) bring to find titles that hang: every job ``problems.*``,
    on the clock of the world."""
    registry = way.app.state.job_registry
    for kind in registry.kinds:
        if kind.startswith("problems."):
            with suppress(RetryLater):
                await registry.require(kind).handler(
                    JobContext(job_id=0, kind=kind, payload={}, attempt=1, max_attempts=1)
                )


async def test_the_agent_hears_when_no_release_is_found(way: Way) -> None:
    await way.call("request_media", {"kind": "movie", "tmdb_id": 986280})

    for _step in range(24):  # two days
        await way.wait(0.5)
        way.clock.advance(minutes=119.5)
        await _detect_problems(way)
        await way.deliver()

    assert (await way.title("Fallen Leaves")).status is TitleStatus.WANTED
    assert [report["kind"] for report in way.reports] == ["not_found"]
