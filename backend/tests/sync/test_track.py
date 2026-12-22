"""The track of a title, worked out from its rows alone (no database needed)."""

from datetime import timedelta
from typing import Any

from filmarr.core.titles.track import Problem, StepState, TitleRows, compute_track
from filmarr.db.models.titles import (
    LibraryItem,
    QueueItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
    TrackStage,
)
from tests.sync.support import START

NOW = START


def _title(kind: TitleKind = TitleKind.MOVIE) -> Title:
    return Title(id=1, kind=kind, name="Test", sort_name="test")


def _movie(**values: Any) -> TitleInstance:
    defaults: dict[str, Any] = {
        "title_id": 1,
        "connection_id": 1,
        "service_id": 1,
        "monitored": True,
        "status": "released",
        "has_file": False,
        "episode_file_count": 0,
        "episode_count": 0,
        "seasons": [],
        "added_at": NOW - timedelta(days=1),
    }
    return TitleInstance(**{**defaults, **values})


def _series(seasons: list[dict[str, Any]], **values: Any) -> TitleInstance:
    files = sum(int(season.get("files", 0)) for season in seasons)
    episodes = sum(int(season.get("episodes", 0)) for season in seasons)
    return _movie(
        status="continuing",
        seasons=seasons,
        episode_file_count=files,
        episode_count=episodes,
        **values,
    )


def _request(status: str = "approved", **values: Any) -> TitleRequest:
    defaults: dict[str, Any] = {
        "title_id": 1,
        "connection_id": 2,
        "service_id": 1,
        "status": status,
        "seasons": [],
        "requested_at": NOW - timedelta(hours=2),
        "changed_at": NOW - timedelta(hours=1),
    }
    return TitleRequest(**{**defaults, **values})


def _queue(**values: Any) -> QueueItem:
    defaults: dict[str, Any] = {
        "title_id": 1,
        "connection_id": 1,
        "service_id": 1,
        "item_id": 1,
        "download_id": "abc",
        "release": "Test.2024.1080p",
        "status": "downloading",
        "tracked_state": "downloading",
        "tracked_status": "ok",
        "messages": [],
        "protocol": "usenet",
        "size_bytes": 1000,
        "size_left_bytes": 500,
        "progress": 0.5,
        "first_seen_at": NOW - timedelta(minutes=5),
    }
    return QueueItem(**{**defaults, **values})


def _library(episodes: int = 0, seasons: dict[str, int] | None = None) -> LibraryItem:
    return LibraryItem(
        title_id=1,
        connection_id=3,
        item_id="x",
        kind=TitleKind.MOVIE,
        name="Test",
        episode_count=episodes,
        seasons=seasons or {},
        first_seen_at=NOW - timedelta(minutes=1),
    )


def _states(track: Any) -> dict[TrackStage, StepState]:
    return {step.stage: step.state for step in track.steps}


def test_a_title_added_straight_to_radarr_starts_at_found() -> None:
    track = compute_track(_title(), TitleRows(instances=[_movie()]), now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.WANTED
    assert _states(track) == {
        TrackStage.REQUESTED: StepState.SKIPPED,
        TrackStage.APPROVED: StepState.SKIPPED,
        TrackStage.FOUND: StepState.CURRENT,  # Radarr searches
        TrackStage.DOWNLOADING: StepState.PENDING,
        TrackStage.IMPORTED: StepState.PENDING,
        TrackStage.AVAILABLE: StepState.PENDING,
        TrackStage.SUBTITLES: StepState.PENDING,
    }
    assert track.stage is None


def test_a_request_waits_for_approval() -> None:
    track = compute_track(
        _title(), TitleRows(requests=[_request("pending")]), now=NOW, subtitles_known=True
    )

    assert track.status is TitleStatus.REQUESTED
    assert _states(track)[TrackStage.APPROVED] is StepState.CURRENT
    assert track.stage is TrackStage.REQUESTED


def test_a_declined_request_is_declined() -> None:
    track = compute_track(
        _title(), TitleRows(requests=[_request("declined")]), now=NOW, subtitles_known=True
    )

    assert track.status is TitleStatus.DECLINED
    assert _states(track)[TrackStage.APPROVED] is StepState.FAILED


def test_a_newer_request_counts_over_a_declined_one() -> None:
    rows = TitleRows(
        requests=[
            _request("declined", service_id=1, requested_at=NOW - timedelta(days=3)),
            _request("pending", service_id=2, requested_at=NOW - timedelta(days=1)),
        ]
    )

    assert compute_track(_title(), rows, now=NOW, subtitles_known=True).status is (
        TitleStatus.REQUESTED
    )


def test_a_download_in_progress() -> None:
    rows = TitleRows(instances=[_movie()], requests=[_request()], queue=[_queue()])

    track = compute_track(_title(), rows, now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.DOWNLOADING
    assert track.progress == 0.5
    assert track.stage is TrackStage.FOUND
    assert _states(track)[TrackStage.DOWNLOADING] is StepState.CURRENT


def test_an_import_that_waits_for_a_person() -> None:
    rows = TitleRows(
        instances=[_movie()],
        queue=[
            _queue(
                status="completed",
                tracked_state="importBlocked",
                tracked_status="warning",
                messages=["No files found are eligible for import"],
                progress=1.0,
                size_left_bytes=0,
            )
        ],
    )

    track = compute_track(_title(), rows, now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.IMPORTING
    assert (track.problem, track.problem_detail) == (
        Problem.IMPORT_BLOCKED,
        "No files found are eligible for import",
    )
    assert _states(track)[TrackStage.IMPORTED] is StepState.CURRENT


def test_without_bazarr_nothing_is_said_about_subtitles() -> None:
    rows = TitleRows(instances=[_movie(has_file=True)], library=[_library()])

    with_bazarr = compute_track(_title(), rows, now=NOW, subtitles_known=True)
    without = compute_track(_title(), rows, now=NOW, subtitles_known=False)

    assert (with_bazarr.status, with_bazarr.stage) == (TitleStatus.COMPLETE, TrackStage.SUBTITLES)
    assert (without.status, without.stage) == (TitleStatus.AVAILABLE, TrackStage.AVAILABLE)
    assert _states(without)[TrackStage.SUBTITLES] is StepState.SKIPPED


def test_missing_subtitles_keep_a_title_from_complete() -> None:
    rows = TitleRows(
        instances=[_movie(has_file=True)],
        library=[_library()],
        subtitles=[
            SubtitleState(
                title_id=1,
                connection_id=4,
                kind=TitleKind.MOVIE,
                service_id=1,
                missing=["de"],
                episodes_missing=0,
                seasons={},
                first_seen_at=NOW - timedelta(hours=5),
            )
        ],
    )

    track = compute_track(_title(), rows, now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.AVAILABLE
    assert _states(track)[TrackStage.SUBTITLES] is StepState.CURRENT
    [subtitles] = [step for step in track.steps if step.stage is TrackStage.SUBTITLES]
    assert subtitles.at == NOW - timedelta(hours=5)


def test_an_announced_film_is_upcoming_until_its_release() -> None:
    later = _movie(status="announced", released_at=NOW + timedelta(days=30))
    past = _movie(status="announced", released_at=NOW - timedelta(days=1))

    assert compute_track(
        _title(), TitleRows(instances=[later]), now=NOW, subtitles_known=True
    ).status is (TitleStatus.UPCOMING)
    assert compute_track(
        _title(), TitleRows(instances=[past]), now=NOW, subtitles_known=True
    ).status is (TitleStatus.WANTED)


def test_a_film_radarr_does_not_search_yet_is_upcoming() -> None:
    """In the cinemas, and Radarr waits for the digital release (its minimum availability)."""
    waiting = _movie(status="inCinemas", released_at=NOW - timedelta(days=10), available=False)
    searched = _movie(status="inCinemas", released_at=NOW - timedelta(days=10), available=True)

    track = compute_track(_title(), TitleRows(instances=[waiting]), now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.UPCOMING
    assert _states(track)[TrackStage.FOUND] is StepState.PENDING
    assert compute_track(
        _title(), TitleRows(instances=[searched]), now=NOW, subtitles_known=True
    ).status is (TitleStatus.WANTED)


def test_a_series_has_a_track_per_season() -> None:
    instance = _series(
        [
            {"season": 0, "monitored": False, "files": 0, "episodes": 0, "total": 3},
            {"season": 1, "monitored": True, "files": 8, "episodes": 8, "total": 8},
            {"season": 2, "monitored": True, "files": 12, "episodes": 20, "total": 20},
            {
                "season": 3,
                "monitored": True,
                "files": 0,
                "episodes": 0,
                "total": 10,
                "next_airing": (NOW + timedelta(days=5)).isoformat(),
            },
        ]
    )
    rows = TitleRows(
        instances=[instance],
        queue=[_queue(season_number=2, episode_number=13)],
        library=[_library(20, {"1": 8, "2": 12})],
    )

    track = compute_track(_title(TitleKind.SERIES), rows, now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.DOWNLOADING
    seasons = {season.season_number: season for season in track.seasons}
    assert sorted(seasons) == [1, 2, 3]  # the specials nobody asked for are left out
    assert seasons[1].status is TitleStatus.COMPLETE
    assert (seasons[2].files, seasons[2].episodes, seasons[2].status) == (
        12,
        20,
        TitleStatus.DOWNLOADING,
    )
    assert seasons[2].downloading == 1
    assert seasons[3].status is TitleStatus.UPCOMING
    imported = next(step for step in track.steps if step.stage is TrackStage.IMPORTED)
    assert (imported.done, imported.total) == (20, 28)


def test_a_series_in_parts_without_a_download() -> None:
    instance = _series(
        [
            {"season": 1, "monitored": True, "files": 8, "episodes": 8, "total": 8},
            {"season": 2, "monitored": True, "files": 4, "episodes": 10, "total": 10},
        ]
    )
    rows = TitleRows(instances=[instance], library=[_library(12, {"1": 8, "2": 4})])

    track = compute_track(_title(TitleKind.SERIES), rows, now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.PARTIAL
    assert [season.status for season in track.seasons] == [
        TitleStatus.COMPLETE,
        TitleStatus.PARTIAL,
    ]


def test_a_deleted_title_with_its_old_request_is_removed() -> None:
    rows = TitleRows(requests=(_request("completed", media_status="deleted"),))

    track = compute_track(_title(), rows, now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.REMOVED
    # Asked for again: Seerr has the media on its way, and so has Filmarr.
    again = _request("approved", service_id=2, media_status="processing", requested_at=NOW)
    rows = TitleRows(requests=(*rows.requests, again))
    assert compute_track(_title(), rows, now=NOW, subtitles_known=True).status is (
        TitleStatus.APPROVED
    )


def test_a_title_nobody_knows_any_more_is_removed() -> None:
    track = compute_track(_title(), TitleRows(), now=NOW, subtitles_known=True)

    assert track.status is TitleStatus.REMOVED
