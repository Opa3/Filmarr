"""Live updates: the feed that reads the history and the runs of the sync, and the SSE stream
built on it (FP-12.6)."""

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.api.v1.live import BACKLOG, stream_live
from filmarr.core.auth import AuthMethod, Principal, Role
from filmarr.core.events import record
from filmarr.core.live import RESET, LiveEvent, LiveFeed, SyncRun
from filmarr.db.models.sync import SyncState

type Sessions = async_sessionmaker[AsyncSession]

AT = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


async def _record(session_factory: Sessions, event_type: str, title_id: int | None = None) -> int:
    async with session_factory() as session:
        event = record(session, event_type, f"{event_type} message", title_id=title_id)
        await session.commit()
        return event.id


async def _ran(session_factory: Sessions, source: str, at: datetime) -> None:
    async with session_factory() as session:
        state = await session.get(SyncState, source) or SyncState(
            source=source, failures=0, cursor={}
        )
        state.last_run_at = at
        session.add(state)
        await session.commit()


@pytest.fixture
async def feed(session_factory: Sessions) -> AsyncIterator[LiveFeed]:
    await _record(session_factory, "title.added")  # before the start: never sent
    await _ran(session_factory, "radarr.queue", AT)  # before the start: no run
    live = LiveFeed(session_factory, autostart=False)  # the tests poll by hand
    await live.prime()
    yield live


async def _next(stream: AsyncGenerator[str]) -> str:
    return await asyncio.wait_for(anext(stream), 2)


def _data(frame: str) -> dict[str, object]:
    line = next(line for line in frame.splitlines() if line.startswith("data: "))
    loaded: dict[str, object] = json.loads(line.removeprefix("data: "))
    return loaded


async def test_the_feed_starts_at_the_end_of_the_history(
    feed: LiveFeed, session_factory: Sessions
) -> None:
    start = feed.position
    async with feed.subscribe() as subscription:
        assert await feed.poll() == 0
        new_id = await _record(session_factory, "title.imported", title_id=4)
        assert await feed.poll() == 1

        event = subscription.queue.get_nowait()
        assert isinstance(event, LiveEvent)
        assert event.id == new_id > start
        assert (event.event_type, event.title_id) == ("title.imported", 4)
    assert feed.subscribers == 0


async def test_a_run_of_the_sync_is_passed_on(feed: LiveFeed, session_factory: Sessions) -> None:
    async with feed.subscribe() as subscription:
        await _ran(session_factory, "radarr.queue", AT + timedelta(seconds=20))
        await _ran(session_factory, "sabnzbd.downloads", AT)
        assert await feed.poll() == 1
        assert subscription.queue.get_nowait() == SyncRun(("radarr.queue", "sabnzbd.downloads"))

        assert await feed.poll() == 0, "nothing ran since"


async def test_a_slow_subscriber_gets_a_reset(feed: LiveFeed, session_factory: Sessions) -> None:
    async with feed.subscribe() as subscription:
        for _ in range(subscription.queue.maxsize + 1):
            await _record(session_factory, "release.grabbed")
        await feed.poll()

        assert subscription.queue.qsize() == 1
        assert subscription.queue.get_nowait() is RESET


async def test_the_loop_runs_only_while_somebody_listens(session_factory: Sessions) -> None:
    feed = LiveFeed(session_factory, interval=0.01)
    async with feed.subscribe() as subscription:
        assert feed.running
        await _record(session_factory, "title.available")
        event = await asyncio.wait_for(subscription.queue.get(), 2)
        assert isinstance(event, LiveEvent)
    assert not feed.running


async def test_the_stream_sends_new_events_with_their_id(
    feed: LiveFeed, session_factory: Sessions
) -> None:
    stream = stream_live(feed)
    assert await _next(stream) == "retry: 3000\n\n"
    waiting = asyncio.ensure_future(_next(stream))
    await asyncio.sleep(0)
    event_id = await _record(session_factory, "download.failed", title_id=7)
    await feed.poll()

    frame = await waiting
    assert frame.startswith(f"id: {event_id}\nevent: history\n")
    data = _data(frame)
    assert (data["message"], data["title_id"]) == ("download.failed message", 7)
    await stream.aclose()
    assert feed.subscribers == 0


async def test_the_stream_names_the_sources_that_ran(
    feed: LiveFeed, session_factory: Sessions
) -> None:
    stream = stream_live(feed)
    await _next(stream)
    waiting = asyncio.ensure_future(_next(stream))
    await asyncio.sleep(0)
    await _ran(session_factory, "qbittorrent.downloads", AT)
    await feed.poll()

    frame = await waiting
    assert frame.startswith("event: sync\n")
    assert "id:" not in frame, "a run keeps the position in the history"
    assert _data(frame) == {"sources": ["qbittorrent.downloads"]}
    await stream.aclose()


async def test_the_stream_pings_while_nothing_happens(feed: LiveFeed) -> None:
    stream = stream_live(feed, keepalive=0.01)
    await _next(stream)
    assert await _next(stream) == ": ping\n\n"
    await stream.aclose()


async def test_a_reconnect_gets_what_it_missed(feed: LiveFeed, session_factory: Sessions) -> None:
    seen = feed.position
    first = await _record(session_factory, "title.imported")
    second = await _record(session_factory, "title.available")
    await feed.poll()

    stream = stream_live(feed, last_event_id=seen)
    await _next(stream)
    assert _data(await _next(stream))["id"] == first
    assert _data(await _next(stream))["id"] == second
    await stream.aclose()


async def test_a_reconnect_after_too_much_gets_a_reset(
    feed: LiveFeed, session_factory: Sessions
) -> None:
    seen = feed.position
    for _ in range(BACKLOG + 1):
        await _record(session_factory, "release.grabbed")
    await feed.poll()

    stream = stream_live(feed, last_event_id=seen)
    await _next(stream)
    assert await _next(stream) == "event: reset\ndata: {}\n\n"
    await stream.aclose()


async def test_a_reader_gets_the_titles_and_only_hints_of_problems(
    feed: LiveFeed, session_factory: Sessions
) -> None:
    stream = stream_live(feed, reader=True, keepalive=5)
    await _next(stream)  # retry
    waiting = asyncio.create_task(_next(stream))
    await asyncio.sleep(0)
    await _record(session_factory, "connection.changed")
    await _record(session_factory, "system.backup")
    problem = await _record(session_factory, "problem.opened")
    title = await _record(session_factory, "title.imported")
    await feed.poll()

    hint = _data(await waiting)
    assert (hint["id"], hint["event_type"]) == (problem, "problem.opened")
    assert (hint["message"], hint["actor"], hint["data"]) == (None, "", {})
    full = _data(await _next(stream))
    assert (full["id"], full["message"]) == (title, "title.imported message")
    await stream.aclose()


async def test_the_stream_ends_with_the_login(feed: LiveFeed, session_factory: Sessions) -> None:
    users: list[Principal | None] = [
        Principal(name="sam", method=AuthMethod.OIDC, role=Role.ADMIN),
        Principal(name="sam", method=AuthMethod.OIDC, role=Role.READER),
        None,
    ]
    stream = stream_live(feed, keepalive=5, caller=lambda: users.pop(0))
    await _next(stream)  # retry
    waiting = asyncio.create_task(_next(stream))
    await asyncio.sleep(0)
    for _ in range(3):
        await _record(session_factory, "problem.opened")
    await feed.poll()

    assert _data(await waiting)["message"] == "problem.opened message"
    assert _data(await _next(stream))["message"] is None, "a reader by now"
    with pytest.raises(StopAsyncIteration):
        await _next(stream)


async def test_the_stream_needs_a_login(anonymous_client: httpx.AsyncClient) -> None:
    response = await anonymous_client.get("/api/v1/live")
    assert response.status_code == 401
