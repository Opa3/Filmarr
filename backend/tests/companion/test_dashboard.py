"""The shared overview: the feed of this app, the merge with AudioARR's, the page
(``docs/gesamtuebersicht.md``)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.api.security import reader_may
from filmarr.connections import get_companions
from filmarr.core.dashboard.feed import Feed, FeedItem, FeedSection, build_feed
from filmarr.core.dashboard.merge import merge
from filmarr.core.settings.sections.dashboard import DashboardSettings
from filmarr.db.base import utcnow
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title, TitleKind, TitleStatus

from .fake_audioarr import AUDIOARR_KEY, AUDIOARR_URL, FakeAudioarr

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

type Sessions = async_sessionmaker[AsyncSession]


async def add_title(
    session_factory: Sessions,
    name: str,
    *,
    kind: TitleKind = TitleKind.MOVIE,
    status: TitleStatus = TitleStatus.DOWNLOADING,
    progress: float | None = None,
    problem: str | None = None,
) -> int:
    async with session_factory() as session:
        title = Title(
            kind=kind,
            name=name,
            sort_name=name.lower(),
            year=2024,
            status=status,
            progress=progress,
            problem=problem,
            status_changed_at=NOW - timedelta(hours=2),
        )
        session.add(title)
        await session.commit()
        return title.id


async def add_problem(
    session_factory: Sessions,
    kind: ProblemKind,
    *,
    title_id: int | None,
    since: datetime,
    state: ProblemState = ProblemState.OPEN,
    data: dict[str, Any] | None = None,
) -> None:
    async with session_factory() as session:
        session.add(
            Problem(
                key=f"{kind.value}:{title_id}",
                kind=kind,
                state=state,
                title_id=title_id,
                data=data or {"service": "radarr"},
                since=since,
                opened_at=since,
                seen_at=since,
            )
        )
        await session.commit()


async def add_arrival(session_factory: Sessions, title_id: int, at: datetime) -> None:
    async with session_factory() as session:
        session.add(Event(event_type="title.available", title_id=title_id, occurred_at=at))
        await session.commit()


# ------------------------------------------------------------------------- the feed


async def test_an_empty_installation_has_an_empty_feed(session_factory: Sessions) -> None:
    async with session_factory() as session:
        feed = await build_feed(session, now=NOW)

    assert feed.app == "filmarr"
    assert [feed.stuck.total, feed.loading.total, feed.recent.total] == [0, 0, 0]


async def test_the_feed_tells_what_is_stuck_what_loads_and_what_is_new(
    session_factory: Sessions,
) -> None:
    stuck = await add_title(session_factory, "Dune", problem="import_blocked")
    await add_problem(
        session_factory, ProblemKind.IMPORT_BLOCKED, title_id=stuck, since=NOW - timedelta(days=1)
    )
    await add_problem(  # put off: not for the page
        session_factory,
        ProblemKind.STALLED,
        title_id=stuck,
        since=NOW,
        state=ProblemState.SNOOZED,
    )
    await add_title(session_factory, "Andor", kind=TitleKind.SERIES, progress=0.8)
    await add_title(session_factory, "Alien", progress=0.2)
    arrived = await add_title(session_factory, "Heat", status=TitleStatus.AVAILABLE)
    await add_arrival(session_factory, arrived, NOW - timedelta(days=2))
    old = await add_title(session_factory, "Brazil", status=TitleStatus.AVAILABLE)
    await add_arrival(session_factory, old, NOW - timedelta(days=30))

    async with session_factory() as session:
        feed = await build_feed(session, now=NOW, language="en", days=7)

    assert [item.title for item in feed.stuck.items] == ["Dune"]
    assert feed.stuck.items[0].kind == "import_blocked"
    assert feed.stuck.items[0].media == "movie"
    assert feed.stuck.items[0].subtitle == "2024"
    assert feed.stuck.items[0].text
    assert feed.stuck.items[0].text.startswith("Radarr does not import")
    assert feed.stuck.items[0].path == "/problems"
    # Dune loads as well but is stuck: it appears once. The furthest comes first.
    assert [item.title for item in feed.loading.items] == ["Andor", "Alien"]
    assert feed.loading.items[0].media == "series"
    assert feed.loading.items[0].progress == pytest.approx(0.8)
    assert feed.loading.items[0].path.startswith("/titles/")
    assert [item.title for item in feed.recent.items] == ["Heat"]
    assert feed.recent.items[0].kind == "available"
    assert (feed.stuck.total, feed.loading.total, feed.recent.total) == (1, 2, 1)


async def test_a_title_is_in_stuck_or_in_loading_never_both_never_neither(
    session_factory: Sessions,
) -> None:
    # The queue says "warning", but no intervention is open: it still loads, so it is listed.
    await add_title(session_factory, "Warned", progress=0.4, problem="queue_warning")
    # Moving by the client's account, but an intervention about it is open: it is stuck.
    quiet = await add_title(session_factory, "Quiet", progress=0.6)
    await add_problem(
        session_factory, ProblemKind.STALLED, title_id=quiet, since=NOW - timedelta(hours=3)
    )
    # An intervention that is only watched is not shown in stuck, so the title keeps loading.
    watched = await add_title(session_factory, "Watched", progress=0.1)
    await add_problem(
        session_factory,
        ProblemKind.STALLED,
        title_id=watched,
        since=NOW,
        state=ProblemState.WATCHING,
    )

    async with session_factory() as session:
        feed = await build_feed(session, now=NOW)

    assert [item.title for item in feed.stuck.items] == ["Quiet"]
    assert sorted(item.title for item in feed.loading.items) == ["Warned", "Watched"]
    assert feed.loading.total == 2


async def test_a_title_that_arrived_twice_counts_once(session_factory: Sessions) -> None:
    title_id = await add_title(session_factory, "Andor", kind=TitleKind.SERIES)
    await add_arrival(session_factory, title_id, NOW - timedelta(days=5))
    await add_arrival(session_factory, title_id, NOW - timedelta(hours=3))

    async with session_factory() as session:
        feed = await build_feed(session, now=NOW)

    assert feed.recent.total == 1
    assert [(item.title, item.at) for item in feed.recent.items] == [
        ("Andor", NOW - timedelta(hours=3))
    ]


def test_a_path_of_the_feed_stays_inside_the_other_app() -> None:
    now = NOW.isoformat()
    for path in ("/titles/1", "/library?view=books&q=Dune", "/"):
        assert FeedItem.model_validate(
            {"id": "a", "kind": "k", "title": "T", "at": now, "path": path}
        )

    for path in ("@evil.example/x", ".evil.example", "//evil.example", "titles/1", "/a\\b", ""):
        with pytest.raises(ValueError, match="one slash"):
            FeedItem.model_validate({"id": "a", "kind": "k", "title": "T", "at": now, "path": path})


# ------------------------------------------------------------------------- merging


def _item(
    item_id: str, at: datetime, *, progress: float | None = None, path: str = "/x"
) -> FeedItem:
    return FeedItem(id=item_id, kind="k", title=item_id, at=at, progress=progress, path=path)


def _feed(app: str, **sections: list[FeedItem]) -> Feed:
    def section(name: str) -> FeedSection:
        items = sections.get(name, [])
        return FeedSection(total=len(items), items=items)

    return Feed(
        app=app,
        version="1",
        stuck=section("stuck"),
        loading=section("loading"),
        recent=section("recent"),
    )


def test_the_feed_of_the_other_app_is_limited_not_trusted() -> None:
    now = NOW
    assert len(_item("x" * 500, now).id) == 120

    cut = FeedItem(id="a", kind="k", title="t" * 900, text="s" * 900, at=now, path="/x")
    assert len(cut.title) == 300
    assert cut.text is not None and len(cut.text) == 600

    assert _item("a", now, progress=1.7).progress == 1.0
    assert _item("a", now, progress=-3).progress == 0.0

    # A time without a zone is UTC; one that no clock shows is a mistake of the sender.
    assert _item("a", datetime(2026, 12, 1, 12, 0)).at == datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    for at in (datetime(1, 1, 1), datetime(1969, 12, 31, tzinfo=UTC), datetime(2100, 1, 1)):
        with pytest.raises(ValueError, match="between 1970 and 2100"):
            _item("a", at)

    too_many = {"total": 101, "items": [_item(str(n), now).model_dump() for n in range(101)]}
    with pytest.raises(ValueError, match="at most 100"):
        FeedSection.model_validate(too_many)
    with pytest.raises(ValueError, match="greater than or equal to 0"):
        FeedSection.model_validate({"total": -1, "items": []})


def test_merge_shows_an_id_that_comes_twice_once() -> None:
    other = _feed(
        "audioarr",
        stuck=[_item("same", NOW), _item("same", NOW - timedelta(days=1)), _item("b", NOW)],
    )

    stuck, _, _ = merge(
        _feed("filmarr", stuck=[_item("same", NOW)]), other, other_url="https://a.test"
    )

    assert sorted((item.app, item.id) for item in stuck.items) == [
        ("audioarr", "b"),
        ("audioarr", "same"),
        ("filmarr", "same"),
    ]
    assert stuck.total == 4


def test_merge_orders_each_column_and_marks_where_an_item_comes_from() -> None:
    own = _feed(
        "filmarr",
        stuck=[_item("own-new", NOW - timedelta(hours=1))],
        loading=[_item("own-slow", NOW, progress=0.1), _item("own-none", NOW)],
        recent=[_item("own-old", NOW - timedelta(days=3), path="/titles/1")],
    )
    other = _feed(
        "audioarr",
        stuck=[_item("other-old", NOW - timedelta(days=2), path="/wishes/9")],
        loading=[_item("other-far", NOW, progress=0.9)],
        recent=[_item("other-new", NOW - timedelta(hours=1), path="/library?q=Dune")],
    )

    stuck, loading, recent = merge(own, other, other_url="https://a.test/")

    assert [item.id for item in stuck.items] == ["other-old", "own-new"]
    assert [item.id for item in loading.items] == ["other-far", "own-slow", "own-none"]
    assert [item.id for item in recent.items] == ["other-new", "own-old"]
    assert [(item.app, item.external, item.href) for item in stuck.items] == [
        ("audioarr", True, "https://a.test/wishes/9"),
        ("filmarr", False, "/x"),
    ]
    assert recent.items[1].href == "/titles/1"


def test_merge_without_the_other_app_and_with_more_than_a_column_holds() -> None:
    own = _feed("filmarr", recent=[_item(f"t{n}", NOW - timedelta(hours=n)) for n in range(20)])
    own.recent.total = 57

    _, _, recent = merge(own, None, other_url=None)

    assert recent.total == 57
    assert len(recent.items) == 12
    assert recent.items[0].id == "t0"
    assert all(not item.external for item in recent.items)


# --------------------------------------------------------------------------- the API


async def switch_on(app: FastAPI, **changes: Any) -> None:
    await app.state.settings_store.update("dashboard", {"enabled": True, **changes})


async def connect(app: FastAPI, audioarr: FakeAudioarr) -> None:
    get_companions(app.state.context).use_audioarr_transport(audioarr.transport)
    await app.state.settings_store.update(
        "audioarr",
        {"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY, "public_url": "https://a.test"},
    )


def audioarr_feed(**sections: list[dict[str, Any]]) -> dict[str, Any]:
    def section(name: str) -> dict[str, Any]:
        items = sections.get(name, [])
        return {"total": len(items), "items": items}

    return {
        "app": "audioarr",
        "version": "0.12.0",
        "stuck": section("stuck"),
        "loading": section("loading"),
        "recent": section("recent"),
    }


async def test_the_page_is_off_after_the_installation(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    assert DashboardSettings().enabled is False

    answer = await client.get("/api/v1/dashboard")
    feed = await client.get("/api/v1/dashboard/feed")

    assert answer.json()["enabled"] is False
    assert answer.json()["other"] is None
    assert answer.json()["stuck"] == {"total": 0, "items": []}
    assert feed.status_code == 200, "the other app reads the feed whatever this app shows"
    assert feed.json()["app"] == "filmarr"


async def test_the_page_puts_both_apps_together(app: FastAPI, client: httpx.AsyncClient) -> None:
    await switch_on(app, new_days=3)
    audioarr = FakeAudioarr(
        routes={
            "/api/v1/dashboard/feed": audioarr_feed(
                stuck=[
                    {
                        "id": "wish:4",
                        "media": "book",
                        "kind": "attention",
                        "title": "Die Chroniken von Narnia",
                        "subtitle": "C. S. Lewis",
                        "text": "Eingriff nötig",
                        "at": "2026-12-09T10:00:00Z",
                        "path": "/wishes/4",
                    }
                ]
            )
        }
    )
    await connect(app, audioarr)

    answer = await client.get("/api/v1/dashboard", params={"lang": "de"})

    body = answer.json()
    assert body["enabled"] is True
    assert body["other"] == {
        "app": "audioarr",
        "state": "ok",
        "message": None,
        "version": "0.12.0",
        "url": "https://a.test/",
    }
    [item] = body["stuck"]["items"]
    assert item["app"] == "audioarr"
    assert item["href"] == "https://a.test/wishes/4"
    assert item["external"] is True
    request = audioarr.requests[-1]
    assert request.url.params["lang"] == "de"
    assert request.url.params["days"] == "3"
    assert request.headers["x-api-key"] == AUDIOARR_KEY


@pytest.mark.parametrize(
    ("setup", "state"),
    [
        ("unset", "not_set_up"),
        ("down", "unreachable"),
        ("key", "refused"),
        ("old", "outdated"),
        ("nofeed", "invalid"),
        ("other_app", "invalid"),
        ("garbled", "invalid"),
        ("nested", "invalid"),
        ("date", "invalid"),
    ],
)
async def test_the_page_works_without_the_other_app(
    app: FastAPI, client: httpx.AsyncClient, setup: str, state: str
) -> None:
    await switch_on(app)
    title_id = await add_title(app.state.context.session_factory, "Alien", progress=0.5)
    audioarr = FakeAudioarr(routes={"/api/v1/dashboard/feed": {"hello": "world"}})
    if setup != "unset":
        await connect(app, audioarr)
    if setup == "down":
        audioarr.down = True
    if setup == "key":
        await app.state.settings_store.update("audioarr", {"api_key": "wrong-key-0123456789abcdef"})
    if setup == "old":
        audioarr.routes.clear()
    if setup == "other_app":
        audioarr.routes["/api/v1/dashboard/feed"] = audioarr_feed() | {"app": "filmarr"}
    if setup == "garbled":
        # Says it is compressed and is not: reading the answer fails inside httpx.
        audioarr.routes["/api/v1/dashboard/feed"] = httpx.Response(
            200, stream=httpx.ByteStream(b"not gzip"), headers={"content-encoding": "gzip"}
        )
    if setup == "nested":
        audioarr.routes["/api/v1/dashboard/feed"] = httpx.Response(
            200, content=b"[" * 200_000, headers={"content-type": "application/json"}
        )
    if setup == "date":
        broken = {
            "id": "x",
            "kind": "approval",
            "title": "T",
            "at": "0001-01-01T00:00:00",
            "path": "/x",
        }
        audioarr.routes["/api/v1/dashboard/feed"] = audioarr_feed(stuck=[broken])

    answer = await client.get("/api/v1/dashboard")

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["other"]["state"] == state
    assert [item["id"] for item in body["loading"]["items"]] == [f"title:{title_id}"]
    assert body["loading"]["items"][0]["external"] is False


async def test_the_other_app_reads_the_feed_only_with_a_login(
    anonymous_client: httpx.AsyncClient,
) -> None:
    assert (await anonymous_client.get("/api/v1/dashboard/feed")).status_code == 401
    assert (await anonymous_client.get("/api/v1/dashboard")).status_code == 401


def test_the_page_and_the_feed_are_for_admins_only() -> None:
    assert not reader_may("GET", "/api/v1/dashboard")
    assert not reader_may("GET", "/api/v1/dashboard/feed")


async def test_the_switch_and_the_days_are_settings(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    saved = await client.patch("/api/v1/settings/dashboard", json={"enabled": True, "new_days": 14})
    refused = await client.patch("/api/v1/settings/dashboard", json={"new_days": 0})

    assert saved.json() == {"enabled": True, "new_days": 14}
    assert refused.status_code == 422
    assert utcnow().tzinfo is not None
