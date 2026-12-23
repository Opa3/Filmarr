"""Finding interventions in Filmarr's copy of the demo world, and their states over time."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems import store, texts
from filmarr.core.problems.detect import Candidate, Findings, _stall_marker
from filmarr.core.problems.options import Option
from filmarr.core.problems.run import detect_rows
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.titles.queries import QueueGroup
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import (
    DownloadItem,
    LibraryItem,
    QueueItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
)
from filmarr.integrations.base import ServiceKind
from tests.sync.support import START, SyncWorld, sync_world

SETTINGS = ProblemSettings()


@pytest.fixture
async def world(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    synced = await sync_world(session_factory, tmp_path)
    await synced.all_beats()
    return synced


async def detect(world: SyncWorld, settings: ProblemSettings = SETTINGS) -> store.Changes:
    return await detect_rows(world.session_factory, settings, now=world.clock())


async def problems(world: SyncWorld) -> list[Problem]:
    async with world.session_factory() as session:
        return list((await session.scalars(select(Problem).order_by(Problem.id))).all())


async def problem_events(world: SyncWorld) -> list[Event]:
    async with world.session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type.like("problem.%")).order_by(Event.id)
        )
        return list(found.all())


def by_kind(rows: list[Problem], kind: ProblemKind) -> list[Problem]:
    return [row for row in rows if row.kind is kind]


async def resync(world: SyncWorld, **delta: float) -> None:
    world.clock.advance(**delta)
    await world.make_all_due()
    await world.all_beats()


# ---------------------------------------------------------------------------- finding


async def test_what_hangs_now_is_opened_at_once(world: SyncWorld) -> None:
    changes = await detect(world)

    rows = await problems(world)
    opened = {(row.kind, row.state) for row in rows if row.state is ProblemState.OPEN}
    assert {kind for kind, _ in opened} == {
        ProblemKind.IMPORT_BLOCKED,
        ProblemKind.DOWNLOAD_FAILED,
        ProblemKind.APPROVAL,
        ProblemKind.REQUEST_FAILED,
        # Approved two days ago, nothing found since (until it is grabbed at minute 4).
        ProblemKind.NOT_FOUND,
    }
    assert changes.summary()["opened"] == len(
        [row for row in rows if row.state is ProblemState.OPEN]
    )

    zone = await world.title("The Zone of Interest")
    blocked = next(row for row in rows if row.title_id == zone.id)
    assert blocked.kind is ProblemKind.IMPORT_BLOCKED
    assert blocked.data["service"] == "radarr"
    assert blocked.data["item_id"] is not None
    assert blocked.data["release"].startswith("The.Zone.of.Interest")
    assert store.options(blocked)[:3] == (
        Option.IMPORT,
        Option.OTHER_RELEASE,
        Option.REMOVE,
    )

    # A download Radarr cannot match: nothing to import it as, no title to search for.
    unknown = next(row for row in by_kind(rows, ProblemKind.IMPORT_BLOCKED) if row.title_id is None)
    assert store.options(unknown) == (
        Option.REMOVE,
        Option.RETRY_IMPORT,
        Option.BLOCKLIST_SEARCH,
    )


async def test_what_sonarr_cannot_match_is_asked_of_sonarr(world: SyncWorld) -> None:
    # Sonarr's entry for a series it does not know has no series, season or episode, so only
    # the queue it stands in says whose it is.
    async with world.session_factory() as session:
        sonarr = (
            await session.scalars(select(Connection).where(Connection.kind == ServiceKind.SONARR))
        ).one()
        session.add(
            QueueItem(
                connection_id=sonarr.id,
                service_id=999,
                download_id="unknown-series",
                release="Some.Unknown.Show.S01.1080p.WEB.h264-DEMO",
                status="completed",
                tracked_state="importBlocked",
                tracked_status="warning",
                messages=["Series title mismatch; automatic import is not possible."],
                protocol="torrent",
                size_bytes=1000,
                size_left_bytes=0,
                progress=1.0,
            )
        )
        await session.commit()

    await detect(world)

    row = next(r for r in await problems(world) if r.download_id == "unknown-series")
    assert row.data["service"] == "sonarr"
    events = await problem_events(world)
    said = [event.message or "" for event in events if "Some.Unknown.Show" in (event.message or "")]
    assert said and said[0].startswith("Sonarr weiß nicht, wohin")


async def test_an_opened_intervention_says_why_in_the_history(world: SyncWorld) -> None:
    await detect(world)

    events = await problem_events(world)
    zone = await world.title("The Zone of Interest")
    opened = next(event for event in events if event.title_id == zone.id)
    assert opened.event_type == store.OPENED
    assert opened.actor == "system"
    assert opened.message is not None
    assert opened.message.startswith("Radarr importiert „The Zone of Interest“ (Film, 2023)")
    assert opened.message.endswith(".")
    assert opened.data["problem"] == "import_blocked"
    assert opened.data["name"] == "The Zone of Interest"
    assert "queue_ids" not in opened.data and "item_id" not in opened.data


async def test_causes_that_need_time_are_watched_first(world: SyncWorld) -> None:
    await detect(world)

    rows = await problems(world)
    stalled = by_kind(rows, ProblemKind.STALLED)
    assert not by_kind(rows, ProblemKind.SUBTITLES_MISSING)  # not late enough yet
    assert stalled and all(row.state is ProblemState.WATCHING for row in stalled)
    # Watched ones are nobody's business yet: not in the history, not in the counts.
    assert {event.data["problem"] for event in await problem_events(world)}.isdisjoint(
        {"subtitles_missing", "stalled"}
    )
    async with world.session_factory() as session:
        counts = await store.counts(session)
    assert ProblemKind.STALLED not in counts.by_kind


async def test_missing_subtitles_are_one_intervention_for_all_titles(world: SyncWorld) -> None:
    async with world.session_factory() as session:
        missing = [
            state
            for state in (await session.scalars(select(SubtitleState))).all()
            if state.title_id is not None and state.missing
        ]
    titles = len({state.title_id for state in missing})
    languages = sorted({code for state in missing for code in state.missing})
    assert titles > 1
    world.clock.advance(hours=49)

    await detect(world)
    await detect(world)

    [row] = by_kind(await problems(world), ProblemKind.SUBTITLES_MISSING)
    assert (row.key, row.title_id, row.state) == ("subtitles:all", None, ProblemState.OPEN)
    assert (row.data["count"], row.data["languages"]) == (titles, languages)
    assert store.options(row) == ()
    [event] = [
        event
        for event in await problem_events(world)
        if event.data["problem"] == "subtitles_missing"
    ]
    assert event.data["count"] == titles
    assert event.message == (
        f"Für {titles} Titel findet Bazarr keine Untertitel ({', '.join(languages)})."
    )


async def test_left_alone_subtitles_are_asked_again_when_another_title_joins(
    world: SyncWorld,
) -> None:
    world.clock.advance(hours=49)
    await detect(world)
    [row] = by_kind(await problems(world), ProblemKind.SUBTITLES_MISSING)
    async with world.session_factory() as session:
        await store.dismiss(session, row.id, actor="user:alex", now=world.clock())
        # Left before Filmarr kept what a card covers: it takes what it covers now.
        old = await session.get(Problem, row.id)
        assert old is not None
        old.data = {key: value for key, value in old.data.items() if key != "covers"}
        await session.commit()

    await detect(world)
    await detect(world)
    [row] = by_kind(await problems(world), ProblemKind.SUBTITLES_MISSING)
    assert (row.state, row.closed_at) == (ProblemState.DISMISSED, None)

    async with world.session_factory() as session:
        states = (await session.scalars(select(SubtitleState))).all()
        taken = [state.title_id for state in states if state.title_id is not None]
        other = (await session.scalars(select(Title).where(Title.id.not_in(taken)))).all()[0]
        session.add(
            SubtitleState(
                title_id=other.id,
                connection_id=states[0].connection_id,
                kind=other.kind,
                service_id=9999,
                name=other.name,
                missing=["de"],
                first_seen_at=world.clock(),
            )
        )
        await session.commit()
    await detect(world)  # not late enough yet
    [row] = by_kind(await problems(world), ProblemKind.SUBTITLES_MISSING)
    assert row.state is ProblemState.DISMISSED

    world.clock.advance(hours=49)
    await detect(world)

    left, asked = by_kind(await problems(world), ProblemKind.SUBTITLES_MISSING)
    assert (left.state, left.closed_at) == (ProblemState.DISMISSED, world.clock())
    assert (asked.state, asked.data["count"]) == (ProblemState.OPEN, len(set(taken)) + 1)


async def test_missing_subtitles_can_be_left_alone(world: SyncWorld) -> None:
    world.clock.advance(days=30)

    await detect(world, ProblemSettings(subtitles_after_hours=0))

    assert not by_kind(await problems(world), ProblemKind.SUBTITLES_MISSING)


async def test_not_found_waits_from_when_the_film_can_be_searched(world: SyncWorld) -> None:
    """Wished for long ago, but Radarr searches it only since an hour (availability)."""
    async with world.session_factory() as session:
        [title] = [
            found
            for found in (
                await session.scalars(select(Title).where(Title.status == TitleStatus.WANTED))
            ).all()
            if found.kind is TitleKind.MOVIE
        ]
        await session.execute(
            update(TitleInstance)
            .where(TitleInstance.title_id == title.id)
            .values(available=True, available_since=world.clock() - timedelta(hours=1))
        )
        await session.commit()

    await detect(world)

    [row] = [row for row in await problems(world) if row.title_id == title.id]
    assert (row.kind, row.state) == (ProblemKind.NOT_FOUND, ProblemState.WATCHING)


async def _series_with_an_empty_season(world: SyncWorld) -> int:
    """Season 1 is there, season 2 was asked for five days ago and has aired."""
    now = world.clock()
    seasons = [
        {
            "season": number,
            "monitored": True,
            "files": files,
            "episodes": 8,
            "total": 8,
            "previous_airing": (now - timedelta(days=3)).isoformat(),
        }
        for number, files in ((1, 8), (2, 0))
    ]
    async with world.session_factory() as session:
        connections = {
            connection.kind: connection.id
            for connection in (await session.scalars(select(Connection))).all()
        }
        title = Title(
            kind=TitleKind.SERIES,
            tmdb_id=999_001,
            name="Die Serie",
            sort_name="die serie",
            status=TitleStatus.PARTIAL,
        )
        session.add(title)
        await session.flush()
        session.add(
            TitleInstance(
                title_id=title.id,
                connection_id=connections[ServiceKind.SONARR],
                service_id=999,
                monitored=True,
                has_file=True,
                episode_file_count=8,
                episode_count=16,
                seasons=seasons,
                added_at=now - timedelta(days=30),
            )
        )
        session.add(
            TitleRequest(
                title_id=title.id,
                connection_id=connections[ServiceKind.SEERR],
                service_id=999,
                status="approved",
                seasons=[2],
                requested_at=now - timedelta(days=5),
                changed_at=now - timedelta(days=5),
            )
        )
        await session.commit()
        return title.id


async def _ask_for_season_three(world: SyncWorld, title_id: int) -> None:
    async with world.session_factory() as session:
        [instance] = (
            await session.scalars(select(TitleInstance).where(TitleInstance.title_id == title_id))
        ).all()
        instance.seasons = [*instance.seasons, {**instance.seasons[1], "season": 3}]
        [first] = (
            await session.scalars(select(TitleRequest).where(TitleRequest.title_id == title_id))
        ).all()
        session.add(
            TitleRequest(
                title_id=title_id,
                connection_id=first.connection_id,
                service_id=1000,
                status="approved",
                seasons=[3],
                requested_at=world.clock(),
                changed_at=world.clock(),
            )
        )
        await session.commit()


async def test_a_requested_season_without_any_file_is_not_found(world: SyncWorld) -> None:
    """Season 1 is there, season 2 was asked for, has aired and nothing turned up."""
    title_id = await _series_with_an_empty_season(world)

    await detect(world)

    [row] = [row for row in await problems(world) if row.title_id == title_id]
    assert (row.kind, row.state) == (ProblemKind.NOT_FOUND, ProblemState.OPEN)
    assert (row.data["seasons"], row.data["partial"]) == ([2], True)
    [event] = [e for e in await problem_events(world) if e.title_id == title_id]
    assert event.message == (
        "Für Staffel 2 von „Die Serie“ (Serie) hat Sonarr seit 3 Tagen nichts gefunden."
    )


async def test_a_left_alone_season_does_not_hide_one_asked_for_later(world: SyncWorld) -> None:
    title_id = await _series_with_an_empty_season(world)
    await detect(world)
    [row] = [row for row in await problems(world) if row.title_id == title_id]
    async with world.session_factory() as session:
        await store.dismiss(session, row.id, actor="user:alex", now=world.clock())
        await session.commit()

    await _ask_for_season_three(world, title_id)
    await detect(world)  # season 3 is searched for only since now
    [row] = [row for row in await problems(world) if row.title_id == title_id]
    assert (row.state, row.closed_at) == (ProblemState.DISMISSED, None)

    world.clock.advance(hours=SETTINGS.not_found_after_hours + 1)
    await detect(world)

    left, asked = [row for row in await problems(world) if row.title_id == title_id]
    assert left.closed_at is not None
    assert (asked.state, asked.data["seasons"]) == (ProblemState.OPEN, [2, 3])


async def in_jellyfin(world: SyncWorld, name: str, seasons: dict[str, int]) -> None:
    title = await world.title(name)
    async with world.session_factory() as session:
        await session.execute(
            update(LibraryItem)
            .where(LibraryItem.title_id == title.id)
            .values(seasons=seasons, episode_count=sum(seasons.values()))
        )
        await session.commit()


async def imported(world: SyncWorld, name: str, season: int) -> None:
    title = await world.title(name)
    async with world.session_factory() as session:
        session.add(
            Event(event_type="title.imported", title_id=title.id, data={"seasons": [season]})
        )
        await session.commit()


async def test_a_new_episode_that_does_not_reach_jellyfin_is_an_intervention(
    world: SyncWorld,
) -> None:
    await in_jellyfin(world, "Dark", {"1": 10, "2": 8, "3": 7})  # Sonarr has 8 of season 3
    await imported(world, "Dark", 3)
    dark = await world.title("Dark")

    await detect(world)

    row = next(r for r in await problems(world) if r.title_id == dark.id)
    assert (row.kind, row.state) == (ProblemKind.NOT_IN_JELLYFIN, ProblemState.WATCHING)

    world.clock.advance(minutes=31)
    await detect(world)

    row = next(r for r in await problems(world) if r.title_id == dark.id)
    assert (row.state, row.data["seasons"], row.data["missing"]) == (ProblemState.OPEN, [3], 1)
    assert store.options(row) == (Option.SCAN_LIBRARY,)
    [event] = [e for e in await problem_events(world) if e.title_id == dark.id]
    assert event.message is not None
    assert event.message.startswith("Eine Folge von „Dark“")

    await in_jellyfin(world, "Dark", {"1": 10, "2": 8, "3": 8})
    changes = await detect(world)

    assert row.id in changes.resolved


@pytest.mark.parametrize(
    ("seasons", "season"),
    [
        ({"1": 10, "2": 8, "3": 7}, None),  # no import on record: it was like this already
        ({"1": 18, "3": 8}, 2),  # all there, only numbered differently
    ],
)
async def test_a_series_jellyfin_merely_counts_differently_is_left_alone(
    world: SyncWorld, seasons: dict[str, int], season: int | None
) -> None:
    await in_jellyfin(world, "Dark", seasons)
    if season is not None:
        await imported(world, "Dark", season)
    dark = await world.title("Dark")

    await detect(world)

    assert not [r for r in await problems(world) if r.title_id == dark.id]


async def test_a_download_without_data_is_opened_after_the_setting(world: SyncWorld) -> None:
    perfect_days = await world.title("Perfect Days")
    await detect(world)

    await resync(world, minutes=59)
    await detect(world)
    row = next(r for r in await problems(world) if r.title_id == perfect_days.id)
    assert (row.kind, row.state) == (ProblemKind.STALLED, ProblemState.WATCHING)

    await resync(world, minutes=2)
    await detect(world)
    row = next(r for r in await problems(world) if r.title_id == perfect_days.id)
    assert row.state is ProblemState.OPEN
    assert row.data["reason"] == "no_data"
    assert store.options(row)[0] is Option.WAIT


async def test_the_time_for_a_standstill_is_a_setting(world: SyncWorld) -> None:
    perfect_days = await world.title("Perfect Days")
    await detect(world)
    await resync(world, minutes=6)

    await detect(world, ProblemSettings(stalled_after_minutes=5))

    row = next(r for r in await problems(world) if r.title_id == perfect_days.id)
    assert row.state is ProblemState.OPEN


async def test_an_intervention_is_resolved_when_its_cause_is_gone(world: SyncWorld) -> None:
    await detect(world)
    poor_things = await world.title("Poor Things")
    waiting = next(
        r
        for r in await problems(world)
        if r.title_id == poor_things.id and r.kind is ProblemKind.APPROVAL
    )
    assert waiting.state is ProblemState.OPEN

    await resync(world, minutes=5)  # approved in Seerr at minute 4
    changes = await detect(world)

    async with world.session_factory() as session:
        row = await session.get(Problem, waiting.id)
    assert row is not None
    assert (row.state, row.closed_at) == (ProblemState.RESOLVED, world.clock())
    assert waiting.id in changes.resolved
    resolved = [e for e in await problem_events(world) if e.event_type == store.RESOLVED]
    resolved_poor_things = next(e for e in resolved if e.data["problem_id"] == waiting.id)
    assert resolved_poor_things.message == (
        "Eingriff bei „Poor Things“ erledigt, die Ursache ist weg"
    )


def stall(marker: str, at: datetime) -> Candidate:
    return Candidate(
        "stalled:1:abc",
        ProblemKind.STALLED,
        at,
        after=timedelta(hours=1),
        data={"service": "radarr", "reason": "no_progress"},
        marker=marker,
    )


async def test_a_watched_cause_that_goes_leaves_no_trace(session: AsyncSession) -> None:
    await store.apply(session, Findings([stall("left:100", START)], {"stalled:"}), now=START)
    later = START + timedelta(minutes=30)

    changes = await store.apply(session, Findings([], {"stalled:"}), now=later)

    assert (await session.scalars(select(Problem))).all() == []
    assert changes.summary() == {"opened": 0, "resolved": 0, "reopened": 0}
    assert (await session.scalars(select(Event))).all() == []


async def test_progress_starts_a_standstill_again(session: AsyncSession) -> None:
    await store.apply(session, Findings([stall("left:100", START)], {"stalled:"}), now=START)
    moved = START + timedelta(minutes=50)
    await store.apply(session, Findings([stall("left:50", moved)], {"stalled:"}), now=moved)

    not_yet = START + timedelta(minutes=70)
    await store.apply(session, Findings([stall("left:50", not_yet)], {"stalled:"}), now=not_yet)
    row = (await session.scalars(select(Problem))).one()
    assert (row.state, row.since) == (ProblemState.WATCHING, moved)

    due = moved + timedelta(hours=1)
    changes = await store.apply(session, Findings([stall("left:50", due)], {"stalled:"}), now=due)
    assert changes.opened == [row.id]
    assert row.state is ProblemState.OPEN


def _group(state: str, left: int | None, *, size: int = 1000, progress: float = 0.2) -> QueueGroup:
    entry = QueueItem(
        title_id=1,
        connection_id=1,
        service_id=1,
        download_id="abc",
        release="Some.Release",
        status="downloading",
        size_bytes=size,
        size_left_bytes=left or 0,
        progress=progress,
    )
    download = DownloadItem(
        title_id=1,
        connection_id=2,
        download_id="abc",
        protocol="usenet",
        name="Some.Release",
        state=state,
        client_state=state,
        progress=progress,
        size_bytes=size,
        remaining_bytes=left,
    )
    return QueueGroup(key="abc", entries=[entry], download=download, title=None)


def test_a_stalled_download_that_still_receives_a_little_is_not_a_standstill() -> None:
    same = _stall_marker(_group("stalled", 800)), _stall_marker(_group("stalled", 800))
    moved = _stall_marker(_group("stalled", 790))

    assert same[0] == same[1] == ("stalled:800", "no_data")
    assert moved == ("stalled:790", "no_data")
    # What is left is worked out from the size when the client does not say.
    assert _stall_marker(_group("stalled", None, size=1000, progress=0.25)) == (
        "stalled:750",
        "no_data",
    )
    assert _stall_marker(_group("downloading", 800)) == ("left:800", "no_progress")
    assert _stall_marker(_group("paused", 800)) == (None, "")


async def test_only_what_was_looked_at_can_be_gone(session: AsyncSession) -> None:
    candidate = Candidate("service:health:radarr:1:check:x", ProblemKind.SERVICE, START)
    await store.apply(session, Findings([candidate], {"service:health:radarr:"}), now=START)

    # Radarr could not be asked this time: its finding stays open.
    await store.apply(session, Findings([], {"service:health:sonarr:"}), now=START)
    row = (await session.scalars(select(Problem))).one()
    assert row.state is ProblemState.OPEN

    await store.apply(session, Findings([], {"service:health:radarr:"}), now=START)
    assert (await session.scalars(select(Problem.state))).one() is ProblemState.RESOLVED


async def test_a_service_that_is_down_is_an_intervention(world: SyncWorld) -> None:
    async with world.session_factory() as session:
        radarr = (
            await session.scalars(select(Connection).where(Connection.kind == ServiceKind.RADARR))
        ).one()
        radarr.state = ConnectionState.DOWN
        radarr.last_error = "Radarr (Demo): connection refused"
        await session.commit()

    await detect(world)

    service = next(r for r in await problems(world) if r.kind is ProblemKind.SERVICE)
    assert service.key == f"service:connection:{radarr.id}"
    assert service.state is ProblemState.OPEN
    assert service.data["subject"] == "connection"
    assert store.options(service) == (Option.CHECK_SERVICE,)

    async with world.session_factory() as session:
        row = await session.get(Connection, radarr.id)
        assert row is not None
        row.state = ConnectionState.OK
        await session.commit()
    await detect(world)
    async with world.session_factory() as session:
        again = await session.get(Problem, service.id)
    assert again is not None and again.state is ProblemState.RESOLVED


# --------------------------------------------------------------------- deciding


async def open_one(world: SyncWorld) -> Problem:
    await detect(world)
    zone = await world.title("The Zone of Interest")
    return next(r for r in await problems(world) if r.title_id == zone.id)


async def test_put_off_comes_back_when_the_time_has_passed(world: SyncWorld) -> None:
    row = await open_one(world)
    async with world.session_factory() as session:
        await store.snooze(
            session,
            row.id,
            until=world.clock() + timedelta(hours=2),
            actor="user:alex",
            now=world.clock(),
        )
        await session.commit()

    await resync(world, hours=1)
    await detect(world)
    async with world.session_factory() as session:
        snoozed = await session.get(Problem, row.id)
        counts = await store.counts(session)
    assert snoozed is not None and snoozed.state is ProblemState.SNOOZED
    assert counts.snoozed == 1

    await resync(world, hours=1, minutes=1)
    changes = await detect(world)

    async with world.session_factory() as session:
        back = await session.get(Problem, row.id)
    assert back is not None
    assert (back.state, back.snoozed_until) == (ProblemState.OPEN, None)
    assert changes.reopened == [row.id]
    kinds = [
        (e.event_type, e.actor)
        for e in await problem_events(world)
        if e.data.get("problem_id") == row.id
    ]
    assert kinds[-2:] == [(store.SNOOZED, "user:alex"), (store.REOPENED, "system")]


async def test_putting_off_is_capped_at_thirty_days(world: SyncWorld) -> None:
    row = await open_one(world)
    async with world.session_factory() as session:
        snoozed = await store.snooze(
            session,
            row.id,
            until=world.clock() + timedelta(days=90),
            actor="user:alex",
            now=world.clock(),
        )
    assert snoozed.snoozed_until == world.clock() + store.SNOOZE_LONGEST


async def test_a_dismissed_one_stays_away_and_closes_quietly(world: SyncWorld) -> None:
    await detect(world)
    poor_things = await world.title("Poor Things")
    row = next(
        r
        for r in await problems(world)
        if r.title_id == poor_things.id and r.kind is ProblemKind.APPROVAL
    )
    async with world.session_factory() as session:
        await store.dismiss(session, row.id, actor="user:alex", now=world.clock())
        await session.commit()
        listed, _total = await store.find(session, store.ProblemQuery())
    assert row.id not in {r.id for r in listed}

    await resync(world, minutes=5)
    await detect(world)

    async with world.session_factory() as session:
        closed = await session.get(Problem, row.id)
    assert closed is not None
    assert (closed.state, closed.closed_at) == (ProblemState.DISMISSED, world.clock())
    events = [
        e.event_type for e in await problem_events(world) if e.data.get("problem_id") == row.id
    ]
    assert events == [store.OPENED, store.DISMISSED]


async def test_closed_ones_cannot_be_decided(world: SyncWorld) -> None:
    row = await open_one(world)
    async with world.session_factory() as session:
        await store.dismiss(session, row.id, actor="user:alex", now=world.clock())
        await session.commit()
        with pytest.raises(store.ProblemError) as error:
            await store.dismiss(session, row.id, actor="user:alex", now=world.clock())
        assert error.value.code == "closed"
        reopened = await store.reopen(session, row.id, actor="user:alex", now=world.clock())
        assert reopened.state is ProblemState.OPEN
        with pytest.raises(store.ProblemError) as error:
            await store.load(session, 9999)
        assert error.value.code == "unknown_problem"


async def test_the_list_shows_the_longest_waiting_first(world: SyncWorld) -> None:
    await detect(world)
    async with world.session_factory() as session:
        listed, total = await store.find(session, store.ProblemQuery())
        only_failed, failed_total = await store.find(
            session, store.ProblemQuery(kinds=(ProblemKind.DOWNLOAD_FAILED,))
        )
    assert total == len(listed) >= 5
    assert [r.opened_at for r in listed] == sorted(r.opened_at for r in listed if r.opened_at)
    assert failed_total == 1
    assert only_failed[0].kind is ProblemKind.DOWNLOAD_FAILED


def test_a_sentence_ends_once_also_where_the_service_asks() -> None:
    data = {"service": "radarr", "release": "Anatomy.of.a.Fall.2023"}
    asked = texts.reason(
        "de",
        ProblemKind.DOWNLOAD_FAILED,
        data,
        name="Anatomy of a Fall",
        detail="Unpacking failed, write error or disk is full?",
    )
    told = texts.reason(
        "en", ProblemKind.DOWNLOAD_FAILED, data, name="Anatomy of a Fall", detail="Disk full."
    )

    assert asked.endswith("disk is full?")
    assert told.endswith("Disk full.")
    assert not told.endswith("..")
