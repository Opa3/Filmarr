"""How the adapters read what Radarr and Sonarr write, and the small helpers of the types."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from filmarr.integrations.managers import arr
from filmarr.integrations.managers.base import (
    Command,
    CommandStatus,
    DownloadProtocol,
    ImportCandidate,
    Language,
    Page,
    Quality,
    QueueItem,
    QueueStatus,
    TrackedDownloadState,
    collect_pages,
)

WEB = Quality(id=3, name="WEBDL-1080p", source="webdl", resolution=1080)
GERMAN = Language(id=4, name="German")


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("2026-12-09T19:02:11Z", datetime(2026, 12, 9, 19, 2, 11, tzinfo=UTC)),
        # .NET writes seven digits after the point.
        ("2026-12-09T19:02:11.4567891Z", datetime(2026, 12, 9, 19, 2, 11, 456789, tzinfo=UTC)),
        ("2026-12-09T20:02:11+01:00", datetime(2026, 12, 9, 19, 2, 11, tzinfo=UTC)),
        ("2026-12-09T19:02:11", datetime(2026, 12, 9, 19, 2, 11, tzinfo=UTC)),
        ("0001-01-01T00:00:00Z", None),
        ("soon", None),
        ("", None),
        (None, None),
        (1765306931, None),
    ],
)
def test_points_in_time_become_utc(written: object, expected: datetime | None) -> None:
    assert arr.moment(written) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("00:14:30", timedelta(minutes=14, seconds=30)),
        ("1.02:03:04", timedelta(days=1, hours=2, minutes=3, seconds=4)),
        ("00:00:41.1234567", timedelta(seconds=41.1234567)),
        ("-00:05:00", timedelta(minutes=-5)),
        ("soon", None),
        (870, None),
        (None, None),
    ],
)
def test_durations_are_read_as_dotnet_writes_them(
    written: object, expected: timedelta | None
) -> None:
    assert arr.span(written) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("1:58:03", 7083),
        ("44:58", 2698),
        ("0:00", None),
        ("1:2:3:4", None),
        ("soon", None),
        (870, None),
        (None, None),
    ],
)
def test_the_run_time_of_a_file_is_read(written: object, expected: int | None) -> None:
    assert arr.run_time(written) == expected


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (7, 7),
        (8589934592.0, 8589934592),
        (0, 0),
        (True, None),
        ("7", None),
        (float("nan"), None),
        (float("inf"), None),
        (None, None),
    ],
)
def test_numbers_are_whole_numbers_or_nothing(written: object, expected: int | None) -> None:
    assert arr.number(written) == expected


def test_small_readers_take_missing_and_wrong_as_not_there() -> None:
    assert arr.text("  Nordlicht ") == "Nordlicht"
    assert arr.text("   ") is None
    assert arr.text(14) is None
    assert arr.flag(True) is True
    assert arr.flag("true") is False
    assert arr.day("2026-11-14") == date(2026, 11, 14)
    assert arr.day("2026-11-14T19:15:00Z") == date(2026, 11, 14)
    assert arr.day("tomorrow") is None
    assert arr.obj([1]) == {}
    assert arr.objs([{"id": 1}, "x", None]) == [{"id": 1}]
    assert arr.objs({"id": 1}) == []
    assert arr.numbers([5, "6", 7.0, None]) == (5, 7)
    assert arr.numbers("5") == ()


def test_words_of_the_services_are_matched_whatever_their_case() -> None:
    assert arr.word(QueueStatus, "downloadClientUnavailable") is (
        QueueStatus.DOWNLOAD_CLIENT_UNAVAILABLE
    )
    assert arr.word(TrackedDownloadState, "ImportBlocked") is TrackedDownloadState.IMPORT_BLOCKED
    assert arr.word(DownloadProtocol, "somethingNew") is None
    assert arr.word(DownloadProtocol, 2) is None


def test_an_entry_needs_its_number() -> None:
    assert arr.entry_id({"id": 12}) == 12
    with pytest.raises(ValueError, match="entry without id"):
        arr.entry_id({"title": "x"})


def test_a_broken_object_inside_an_entry_is_left_out() -> None:
    assert arr.maybe(arr.parse_tag, {"id": 1, "label": "seerr"}) is not None
    assert arr.maybe(arr.parse_tag, {"label": "no number"}) is None
    assert arr.maybe(arr.parse_tag, None) is None
    assert arr.maybe(arr.parse_tag, {}) is None


def test_times_in_a_query_are_utc_and_need_a_time_zone() -> None:
    berlin = datetime.fromisoformat("2026-12-09T20:00:00+01:00")

    assert arr.iso(berlin) == "2026-12-09T19:00:00Z"
    with pytest.raises(ValueError, match="time zone"):
        arr.iso(datetime(2026, 12, 9, 20, 0))
    assert (arr.boolean(True), arr.boolean(False)) == ("true", "false")


def test_a_quality_goes_back_the_way_it_came() -> None:
    remux = {
        "quality": {
            "id": 31,
            "name": "Remux-2160p",
            "source": "bluray",
            "resolution": 2160,
            "modifier": "remux",
        },
        "revision": {"version": 2, "real": 0, "isRepack": True},
    }

    quality = arr.parse_quality(remux)

    assert quality == Quality(
        id=31,
        name="Remux-2160p",
        source="bluray",
        resolution=2160,
        modifier="remux",
        revision=2,
        is_repack=True,
    )
    assert arr.quality_json(quality) == remux


def test_a_quality_without_extras_and_one_that_is_none() -> None:
    # Sonarr has no modifier, and both write 0 for an unknown resolution.
    unknown = arr.parse_quality({"quality": {"id": 0, "name": "Unknown", "resolution": 0}})

    assert unknown == Quality(id=0, name="Unknown")
    assert arr.quality_json(unknown) == {
        "quality": {"id": 0, "name": "Unknown"},
        "revision": {"version": 1, "real": 0, "isRepack": False},
    }
    assert arr.parse_quality({"quality": {"name": "no number"}}) is None
    assert arr.parse_quality(None) is None
    # Radarr writes "none" where there is no modifier.
    plain = arr.parse_quality({"quality": {"id": 7, "name": "Bluray-1080p", "modifier": "none"}})
    assert plain is not None
    assert plain.modifier is None


def test_languages_of_new_and_old_versions() -> None:
    assert arr.parse_languages({"languages": [{"id": 4, "name": "German"}, {"id": 1}]}) == (GERMAN,)
    # Sonarr 3 had one language per entry.
    assert arr.parse_languages({"language": {"id": 4, "name": "German"}}) == (GERMAN,)
    assert arr.parse_languages({}) == ()


def test_reasons_of_a_release_are_strings_or_objects() -> None:
    assert arr.rejection_texts(["Unknown Movie", "  ", 7]) == ("Unknown Movie",)
    assert arr.rejection_texts(
        [{"reason": "unknownSeries", "type": "permanent", "message": "Unknown Series"}]
    ) == ("Unknown Series",)
    assert arr.rejection_texts([{"reason": "Sample"}]) == ("Sample",)
    assert arr.rejection_texts(None) == ()


def test_the_public_poster_is_taken_never_the_local_one() -> None:
    images = [
        {"coverType": "fanart", "remoteUrl": "https://image.example.test/fanart.jpg"},
        {
            "coverType": "poster",
            "url": "/MediaCover/14/poster.jpg",
            "remoteUrl": "https://image.example.test/poster.jpg",
        },
    ]

    assert arr.poster_url({"images": images}) == "https://image.example.test/poster.jpg"
    # A hit of the lookup carries the poster in a field of its own.
    assert arr.poster_url({"remotePoster": "https://image.example.test/lookup.jpg"}) == (
        "https://image.example.test/lookup.jpg"
    )
    assert arr.poster_url({"images": [{"coverType": "poster", "url": "/MediaCover/1.jpg"}]}) is None


def response(status: int, **content: object) -> httpx.Response:
    return httpx.Response(status, **content)  # type: ignore[arg-type]


def test_what_the_service_says_when_it_refuses() -> None:
    rejected = [
        {"propertyName": "TmdbId", "errorMessage": "This movie has already been added"},
        {"propertyName": "Path", "errorMessage": "Path is\n  already configured"},
        {"propertyName": "TmdbId", "errorMessage": "This movie has already been added"},
    ]

    assert arr.refusal_text(response(400, json=rejected)) == (
        "This movie has already been added; Path is already configured"
    )
    assert arr.refusal_text(response(404, json={"message": "NotFound"})) == "NotFound"
    assert arr.refusal_text(response(401, json={"error": "Unauthorized"})) == "Unauthorized"
    assert arr.refusal_text(response(400, json={"message": ""})) is None
    assert arr.refusal_text(response(400, json="nope")) is None
    assert arr.refusal_text(response(400, text="<html>Bad Request</html>")) is None


# ------------------------------------------------------------------------------- the types


def test_a_page_knows_whether_more_follow() -> None:
    assert Page(items=(1, 2), page=1, page_size=2, total=5).has_more
    assert Page(items=(5,), page=3, page_size=2, total=5).has_more is False
    assert Page[int](items=(), page=1, page_size=50, total=0).has_more is False


async def test_all_pages_are_collected() -> None:
    asked: list[int] = []

    async def fetch(number: int) -> Page[int]:
        asked.append(number)
        first = (number - 1) * 2
        return Page(items=tuple(range(first, min(first + 2, 5))), page=number, page_size=2, total=5)

    assert await collect_pages(fetch) == [0, 1, 2, 3, 4]
    assert asked == [1, 2, 3]


async def test_collecting_stops_at_the_limit_and_at_an_empty_page() -> None:
    async def endless(number: int) -> Page[int]:
        return Page(items=(number,), page=number, page_size=1, total=1_000_000)

    async def empty(number: int) -> Page[int]:
        return Page(items=(), page=number, page_size=50, total=7)

    assert await collect_pages(endless, max_pages=3) == [1, 2, 3]
    assert await collect_pages(empty) == []


def queue_item(size: int, left: int) -> QueueItem:
    return QueueItem(
        id=1, title="x", status=QueueStatus.DOWNLOADING, size_bytes=size, size_left_bytes=left
    )


def test_progress_of_a_download() -> None:
    assert queue_item(8, 2).progress == 0.75
    assert queue_item(8, 0).progress == 1.0
    assert queue_item(0, 0).progress == 0.0
    # More left than there is: a client that reports nonsense while it checks the files.
    assert queue_item(8, 16).progress == 0.0


@pytest.mark.parametrize(
    ("status", "finished"),
    [
        (CommandStatus.QUEUED, False),
        (CommandStatus.STARTED, False),
        (CommandStatus.COMPLETED, True),
        (CommandStatus.FAILED, True),
        (CommandStatus.ABORTED, True),
        (CommandStatus.CANCELLED, True),
        (CommandStatus.ORPHANED, True),
    ],
)
def test_a_command_is_finished_once_it_no_longer_runs(
    status: CommandStatus, finished: bool
) -> None:
    assert Command(id=1, name="MoviesSearch", status=status).finished is finished


def test_a_candidate_becomes_a_choice() -> None:
    candidate = ImportCandidate(
        id=77,
        path="/data/usenet/movies/x/x.mkv",
        folder_name="x",
        download_id="SABnzbd_nzo_x7k2m9qa",
        quality=WEB,
        languages=(GERMAN,),
        release_group="GROUP",
    )

    same = candidate.choose(movie_id=15)
    other = candidate.choose(
        series_id=5,
        episode_ids=[2002, 2003],
        quality=Quality(id=4, name="HDTV-720p"),
        languages=[Language(id=1, name="English")],
    )

    assert (same.path, same.folder_name, same.download_id) == (
        candidate.path,
        "x",
        candidate.download_id,
    )
    assert (same.movie_id, same.quality, same.languages, same.release_group) == (
        15,
        WEB,
        (GERMAN,),
        "GROUP",
    )
    assert (other.series_id, other.episode_ids) == (5, (2002, 2003))
    assert other.quality.name == "HDTV-720p"
    assert [language.name for language in other.languages] == ["English"]


def test_a_choice_needs_a_quality() -> None:
    candidate = ImportCandidate(id=78, path="/data/usenet/movies/x/sample.mkv")

    with pytest.raises(ValueError, match="no quality known"):
        candidate.choose(movie_id=15)
    assert candidate.choose(movie_id=15, quality=WEB).quality == WEB


def test_the_types_cannot_be_changed() -> None:
    with pytest.raises(ValueError, match="frozen"):
        GERMAN.name = "Deutsch"  # type: ignore[misc]
