"""The sync against the demo world: what it finds, what it reports, and how it copes."""

from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.sync.run import backoff
from filmarr.core.titles.track import Problem
from filmarr.db.models.connections import Connection
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import (
    DownloadItem,
    LibraryItem,
    QueueItem,
    Title,
    TitleInstance,
    TitleKind,
    TitleStatus,
)
from filmarr.integrations.base import ServiceKind
from tests.sync.support import START, SyncWorld, sync_world


@pytest.fixture
async def demo(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    return await sync_world(session_factory, tmp_path)


async def _step(demo: SyncWorld, minutes: float) -> None:
    demo.clock.advance(minutes=minutes)
    await demo.make_all_due()
    await demo.all_beats()


# ------------------------------------------------------------------------ first run


async def test_the_first_run_learns_the_world_and_reports_nothing(demo: SyncWorld) -> None:
    await demo.all_beats()

    assert await demo.events() == []
    async with demo.session_factory() as session:
        titles = {
            (title.kind, title.name): title
            for title in (await session.scalars(select(Title))).all()
        }
    statuses = {name: title.status for (_kind, name), title in titles.items()}
    assert statuses == {
        "Arrival": TitleStatus.COMPLETE,
        "Blade Runner 2049": TitleStatus.AVAILABLE,  # German subtitles missing
        "Dune: Part Two": TitleStatus.DOWNLOADING,
        "Oppenheimer": TitleStatus.DOWNLOADING,
        "The Zone of Interest": TitleStatus.IMPORTING,
        "Past Lives": TitleStatus.WANTED,
        "Inception": TitleStatus.COMPLETE,
        "The Batman Part II": TitleStatus.UPCOMING,
        "Perfect Days": TitleStatus.DOWNLOADING,
        "Anatomy of a Fall": TitleStatus.DOWNLOADING,
        "Poor Things": TitleStatus.REQUESTED,
        "Civil War": TitleStatus.APPROVED,
        "Severance": TitleStatus.DOWNLOADING,
        "Dark": TitleStatus.COMPLETE,
        "Shōgun": TitleStatus.AVAILABLE,
        "Slow Horses": TitleStatus.COMPLETE,
        "Babylon Berlin": TitleStatus.COMPLETE,
        "The Bear": TitleStatus.REQUESTED,
    }
    # Every title once, though most are known to several services.
    assert len(titles) == len(statuses)


async def test_the_first_run_says_why_titles_are_stuck(demo: SyncWorld) -> None:
    await demo.all_beats()

    zone = await demo.title("The Zone of Interest")
    assert zone.problem == Problem.IMPORT_BLOCKED
    assert zone.problem_detail == "No files found are eligible for import"
    perfect_days = await demo.title("Perfect Days")
    assert perfect_days.problem == Problem.STALLED
    anatomy = await demo.title("Anatomy of a Fall")
    assert anatomy.problem == Problem.DOWNLOAD_FAILED
    assert anatomy.problem_detail == "Unpacking failed, write error or disk is full?"
    civil_war = await demo.title("Civil War")
    assert civil_war.problem == Problem.REQUEST_FAILED
    assert (await demo.title("Arrival")).problem is None


async def test_the_progress_is_the_download_clients(demo: SyncWorld) -> None:
    await demo.all_beats()

    # qBittorrent says 42 %; Radarr's own count of bytes left would say the same here.
    assert (await demo.title("Dune: Part Two")).progress == pytest.approx(0.42)
    assert (await demo.title("Oppenheimer")).progress == pytest.approx(0.87)
    # A season pack: six entries in Sonarr's queue, one download.
    assert (await demo.title("Severance")).progress == pytest.approx(0.35)


async def test_what_cannot_be_matched_stays_visible(demo: SyncWorld) -> None:
    await demo.all_beats()

    async with demo.session_factory() as session:
        queue = (await session.scalars(select(QueueItem).where(QueueItem.title_id.is_(None)))).all()
        downloads = (
            await session.scalars(select(DownloadItem).where(DownloadItem.title_id.is_(None)))
        ).all()
        library = (
            await session.scalars(select(LibraryItem).where(LibraryItem.title_id.is_(None)))
        ).all()
        categories = set((await session.scalars(select(DownloadItem.category))).all())

    assert [item.release for item in queue] == ["Some.Unknown.Film.2023.1080p.WEB.h264-DEMO"]
    assert sorted(item.name for item in downloads) == [
        "Some.Old.Film.2019.1080p.BluRay.x264-DEMO",
        "Some.Unknown.Film.2023.1080p.WEB.h264-DEMO",
    ]
    assert [item.name for item in library] == ["Sommerfest 2019"]
    # Downloads of other applications in the same clients are left alone.
    assert categories == {"movies", "tv", "radarr"}


async def test_a_series_known_by_different_ids_is_one_title(demo: SyncWorld) -> None:
    # Sonarr knows Babylon Berlin by TVDB only, Jellyfin by TMDB only; Seerr names both.
    await demo.all_beats()

    babylon = await demo.title("Babylon Berlin")
    assert (babylon.tmdb_id, babylon.tvdb_id) == (70522, 328634)
    async with demo.session_factory() as session:
        library = (
            await session.scalars(select(LibraryItem).where(LibraryItem.name == "Babylon Berlin"))
        ).one()
    assert library.title_id == babylon.id


# ------------------------------------------------------------------- as time goes by


async def test_each_step_is_reported_once(demo: SyncWorld) -> None:
    await demo.all_beats()

    await _step(demo, 5)  # Poor Things approved, Past Lives grabbed
    await _step(demo, 3)  # Oppenheimer imported
    await _step(demo, 2)  # Oppenheimer in Jellyfin
    await _step(demo, 3)  # Severance imported and in Jellyfin
    await _step(demo, 2)  # Oppenheimer's subtitles complete
    await _step(demo, 1)  # nothing new
    await _step(demo, 1)

    reported = [(event.event_type, event.data["name"]) for event in await demo.events()]
    assert Counter(reported) == Counter(
        {
            ("title.added", "Poor Things"): 1,
            ("request.approved", "Poor Things"): 1,
            ("release.grabbed", "Past Lives"): 1,
            ("title.imported", "Oppenheimer"): 1,
            ("title.available", "Oppenheimer"): 1,
            ("title.imported", "Severance"): 1,
            ("title.available", "Severance"): 1,
            ("subtitles.complete", "Oppenheimer"): 1,
        }
    )
    assert (await demo.title("Oppenheimer")).status is TitleStatus.COMPLETE
    assert (await demo.title("Severance")).status is TitleStatus.COMPLETE
    assert (await demo.title("Poor Things")).status is TitleStatus.WANTED
    assert (await demo.title("Past Lives")).status is TitleStatus.DOWNLOADING


async def test_events_carry_the_time_the_service_gives(demo: SyncWorld) -> None:
    await demo.all_beats()
    await _step(demo, 10)

    times = {
        (event.event_type, event.data["name"]): event.occurred_at for event in await demo.events()
    }
    assert times[("release.grabbed", "Past Lives")] == START.replace(minute=3)
    assert times[("title.imported", "Oppenheimer")] == START.replace(minute=7)
    assert times[("title.available", "Oppenheimer")] == START.replace(minute=9)


async def test_a_season_pack_is_one_event_with_its_episodes(demo: SyncWorld) -> None:
    await demo.all_beats()
    await _step(demo, 13)

    events = {
        event.event_type: event
        for event in await demo.events()
        if event.data["name"] == "Severance"
    }
    imported = events["title.imported"]
    assert imported.message == "„Severance“ importiert: 6 Folgen (Staffel 2)"
    assert imported.data["seasons"] == [2]
    assert len(imported.data["episodes"]) == 6
    assert imported.data["download_id"] == "sabnzbd_nzo_severance_s02"
    available = events["title.available"]
    assert available.message == "„Severance“: 6 Folgen (Staffel 2) neu in Jellyfin"
    assert available.data["new_episodes"] == 6


async def test_seen_from_both_sides_a_request_is_reported_once(demo: SyncWorld) -> None:
    # The quick look at the newest requests and the full read both see the approval.
    await demo.all_beats()
    demo.clock.advance(minutes=5)
    await demo.make_all_due()
    await demo.syncer.medium()
    await demo.syncer.slow()
    await demo.make_all_due()
    await demo.syncer.medium()

    approvals = [event for event in await demo.events() if event.event_type == "request.approved"]
    assert len(approvals) == 1
    assert approvals[0].data["requested_by"] == "Ben"
    assert approvals[0].data["decided_by"] == "Alex"


# ------------------------------------------------------------------------- the beats


async def test_the_fast_beat_knows_whether_something_loads(demo: SyncWorld) -> None:
    result = await demo.syncer.fast()

    assert result.active
    assert set(result.sources) == {
        "radarr.queue",
        "sonarr.queue",
        "sabnzbd.downloads",
        "qbittorrent.downloads",
    }


async def test_sources_wait_for_their_turn(demo: SyncWorld) -> None:
    await demo.syncer.slow()
    demo.clock.advance(minutes=16)

    result = await demo.syncer.slow()

    # Bazarr every 15 minutes, the titles every 30, the full requests every 60.
    assert set(result.sources) == {"bazarr.subtitles"}


async def test_a_service_that_is_switched_off_is_skipped_quietly(demo: SyncWorld) -> None:
    demo.services.off.add(ServiceKind.SEERR)

    result = await demo.syncer.medium()

    assert "seerr.requests" not in result.sources
    assert await demo.state("seerr.requests") is None


async def test_a_failing_service_is_asked_less_often(demo: SyncWorld) -> None:
    demo.services.down.add(ServiceKind.BAZARR)

    first = await demo.syncer.slow()
    state = await demo.state("bazarr.subtitles")
    assert state is not None
    assert first.sources["bazarr.subtitles"] == {
        "error": "IntegrationUnavailableError: Bazarr (Demo): connection refused"
    }
    assert state.failures == 1
    assert state.next_run_at == START + backoff(1)

    demo.clock.advance(seconds=10)  # not yet
    assert "bazarr.subtitles" not in (await demo.syncer.slow()).sources

    demo.clock.advance(seconds=30)
    await demo.syncer.slow()
    state = await demo.state("bazarr.subtitles")
    assert state is not None
    assert state.failures == 2
    assert state.next_run_at == demo.clock.now + backoff(2)
    # The others went on.
    radarr = await demo.state("radarr.titles")
    assert radarr is not None and radarr.failures == 0 and radarr.last_ok_at is not None


async def test_back_again_a_service_starts_where_it_stopped(demo: SyncWorld) -> None:
    await demo.all_beats()
    demo.services.down.add(ServiceKind.BAZARR)
    await _step(demo, 1)
    demo.services.down.clear()

    await _step(demo, 1)

    state = await demo.state("bazarr.subtitles")
    assert state is not None
    assert (state.failures, state.last_error) == (0, None)


def test_the_pause_grows_up_to_half_an_hour() -> None:
    assert [backoff(n).total_seconds() for n in (1, 2, 3, 4)] == [30, 60, 120, 240]
    assert backoff(50).total_seconds() == 30 * 60


async def test_a_deleted_connection_takes_its_rows_along(demo: SyncWorld) -> None:
    await demo.all_beats()
    radarr = demo.services.configs[ServiceKind.RADARR]

    async with demo.session_factory() as session:
        await session.execute(delete(Connection).where(Connection.id == radarr.id))
        await session.commit()
    del demo.services.configs[ServiceKind.RADARR]
    await _step(demo, 1)

    async with demo.session_factory() as session:
        left = await session.scalar(
            select(func.count())
            .select_from(TitleInstance)
            .where(TitleInstance.connection_id == radarr.id)
        )
        queue = await session.scalar(
            select(func.count()).select_from(QueueItem).where(QueueItem.connection_id == radarr.id)
        )
        state = await session.get(SyncState, "radarr.titles")
    assert (left, queue) == (0, 0)
    # A film nobody but Seerr knows any more stands where its request stands.
    assert (await demo.title("Past Lives")).status is TitleStatus.APPROVED
    # One only Radarr knew is kept, as removed: its history stays readable.
    assert (await demo.title("Perfect Days", TitleKind.MOVIE)).status is TitleStatus.REMOVED
    assert state is not None  # the state stays; a new Radarr starts with a first run


async def test_an_import_counts_its_files_before_the_next_full_read(demo: SyncWorld) -> None:
    await demo.all_beats()
    for _minute in range(12):  # each source only when its turn has come: no full read of Sonarr
        demo.clock.advance(minutes=1)
        await demo.all_beats()

    severance = await demo.title("Severance")
    async with demo.session_factory() as session:
        instance = await session.scalar(
            select(TitleInstance).where(TitleInstance.title_id == severance.id)
        )
    assert instance is not None
    assert instance.episode_file_count == 19  # season 2 imported at minute 12, not 13 of 19


async def test_each_season_keeps_its_size(demo: SyncWorld) -> None:
    """For "Nicht mehr angeschaut" per season (FP-25): Sonarr's size of each season."""
    await demo.all_beats()

    async with demo.session_factory() as session:
        dark = (
            await session.scalars(select(TitleInstance).join(Title).where(Title.name == "Dark"))
        ).one()
    sizes = {season["season"]: season["size"] for season in dark.seasons}
    files = {season["season"]: season["files"] for season in dark.seasons}
    assert sizes == {number: count * 3 * 1024**3 for number, count in files.items()}
    assert sum(sizes.values()) == dark.size_bytes
