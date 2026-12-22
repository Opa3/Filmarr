"""Seerr: reading requests and counting them."""

import logging
from datetime import UTC, datetime

import httpx
import pytest

from filmarr.integrations.base import IntegrationResponseError
from filmarr.integrations.portal.base import (
    MediaStatus,
    RequestFilter,
    RequestSort,
    RequestStatus,
    TitleKind,
)
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused

REQUEST_PARAMS_3 = {
    "take",
    "skip",
    "filter",
    "sort",
    "sortDirection",
    "requestedBy",
    "mediaType",
}
"""Seerr 3 and Jellyseerr 2.6 and newer. Older ones do not know ``mediaType``."""


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/request", fixture("request_list"), params=REQUEST_PARAMS_3)
    return fake


# --------------------------------------------------------------------------------- list


async def test_a_page_of_requests(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        page = await portal.list_requests()

    assert (page.total, page.page, page.pages, page.page_size) == (5, 1, 2, 3)
    assert [request.id for request in page.items] == [44, 43, 42]
    assert [request.kind for request in page.items] == [
        TitleKind.MOVIE,
        TitleKind.SERIES,
        TitleKind.MOVIE,
    ]
    assert [request.status for request in page.items] == [
        RequestStatus.PENDING,
        RequestStatus.APPROVED,
        RequestStatus.FAILED,
    ]
    assert [request.tmdb_id for request in page.items] == [693134, 95396, 438631]
    assert [request.tvdb_id for request in page.items] == [None, 371980, None]


async def test_a_waiting_request_for_a_film(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        waiting = (await portal.list_requests()).items[0]

    assert waiting.is_4k is False
    assert waiting.seasons == ()
    assert waiting.requested_by is not None
    assert (waiting.requested_by.id, waiting.requested_by.display_name) == (7, "mara")
    assert waiting.decided_by is None
    assert waiting.created_at == datetime(2026, 12, 8, 19, 12, 44, tzinfo=UTC)
    assert waiting.updated_at == waiting.created_at
    assert waiting.server_id is None
    assert waiting.profile_id is None
    assert waiting.tags == ()
    assert waiting.state.status is MediaStatus.PENDING
    assert waiting.state.server_id is None
    assert waiting.state.jellyfin_media_id is None
    assert waiting.media.added_at is None


async def test_an_approved_request_for_seasons_of_a_series(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        approved = (await portal.list_requests()).items[1]

    assert [(season.season_number, season.status) for season in approved.seasons] == [
        (1, RequestStatus.APPROVED),
        (2, RequestStatus.APPROVED),
    ]
    assert approved.decided_by is not None
    assert approved.decided_by.id == 8
    # What was wished for ...
    assert (approved.server_id, approved.profile_id, approved.profile_name) == (0, 6, "HD-1080p")
    assert approved.root_folder == "/data/media/tv"
    assert approved.tags == (3,)
    # ... and where the series is and how far.
    assert approved.state.status is MediaStatus.PARTIALLY_AVAILABLE
    assert (approved.state.server_id, approved.state.server_item_id) == (0, 12)
    assert approved.state.jellyfin_media_id == "d4e5f60718293a4b5c6d7e8f9a0b1c2d"
    assert approved.media.added_at == datetime(2026, 12, 6, 7, 30, tzinfo=UTC)
    # Seerr leaves the seasons of the title out of the list.
    assert approved.media.seasons == ()


async def test_a_request_in_4k_has_its_own_state(seerr: FakeSeerr) -> None:
    """Seerr writes ``is4k`` and ``status4k``. Read as ``status4K`` they would stay empty
    without anybody noticing."""
    async with seerr.portal() as portal:
        failed = (await portal.list_requests()).items[2]

    assert failed.is_4k is True
    assert failed.status is RequestStatus.FAILED
    assert failed.media.standard.status is MediaStatus.AVAILABLE
    assert failed.media.four_k.status is MediaStatus.PROCESSING
    assert failed.state is failed.media.four_k
    assert failed.state.server_id is None
    assert failed.media.standard.server_item_id == 101
    assert (failed.server_id, failed.profile_id, failed.profile_name) == (1, 5, "Ultra-HD")
    assert failed.decided_by is not None
    assert failed.decided_by.is_admin


async def test_the_plain_list_sends_only_what_every_version_knows(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.list_requests()

    assert seerr.asked == ["GET /request?take=50&skip=0"]


async def test_the_list_can_be_narrowed_and_sorted(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.list_requests(
            only=RequestFilter.PENDING,
            kind=TitleKind.SERIES,
            requested_by=7,
            sort=RequestSort.MODIFIED,
            descending=False,
            take=20,
            skip=40,
        )
        await portal.list_requests(kind=TitleKind.MOVIE, take=0, skip=-5)

    assert seerr.calls[0].query == {
        "take": "20",
        "skip": "40",
        "filter": "pending",
        "sort": "modified",
        "sortDirection": "asc",
        "requestedBy": "7",
        "mediaType": "tv",
    }
    assert seerr.calls[1].query == {"take": "1", "skip": "0", "mediaType": "movie"}


async def test_the_list_of_jellyseerr_2(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request", fixture("request_list_jellyseerr"))

    async with seerr.portal() as portal:
        page = await portal.list_requests()

    assert (page.total, page.page_size) == (2, 20)
    assert [(request.id, request.is_4k, request.status) for request in page.items] == [
        (44, False, RequestStatus.PENDING),
        (42, True, RequestStatus.FAILED),
    ]
    assert page.items[1].media.four_k.status is MediaStatus.PROCESSING


async def test_an_older_seerr_refuses_a_filter_it_does_not_know(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request", fixture("request_list"), params=REQUEST_PARAMS_3 - {"mediaType"})

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationResponseError) as error:
            await portal.list_requests(kind=TitleKind.MOVIE)

    assert error.value.status_code == 400
    assert "Unknown query parameter 'mediaType'" in str(error.value)


async def test_a_state_filmarr_does_not_know_is_unknown(
    seerr: FakeSeerr, caplog: pytest.LogCaptureFixture
) -> None:
    newer = fixture("request_list")
    for entry in newer["results"]:
        entry["status"] = 9
        entry["media"]["status"] = 11
    seerr.on("GET", "/request", newer)

    async with seerr.portal() as portal:
        with caplog.at_level(logging.WARNING, logger="filmarr.integrations.portal.seerr"):
            page = await portal.list_requests()

    assert {request.status for request in page.items} == {RequestStatus.UNKNOWN}
    assert {request.media.standard.status for request in page.items} == {MediaStatus.UNKNOWN}
    # Said once per state, however many requests carry it.
    assert caplog.text.count("state of a request that Filmarr does not know: 9") == 1
    assert caplog.text.count("state of a title that Filmarr does not know: 11") == 1


@pytest.mark.parametrize("missing", ["media", "createdAt", "id"])
async def test_a_request_without_its_essentials_is_a_broken_answer(
    seerr: FakeSeerr, missing: str
) -> None:
    broken = fixture("request_list")
    del broken["results"][0][missing]
    seerr.on("GET", "/request", broken)

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationResponseError, match="not what Seerr usually sends"):
            await portal.list_requests()


async def test_something_that_is_neither_film_nor_series_is_a_broken_answer(
    seerr: FakeSeerr,
) -> None:
    odd = fixture("request_list")
    odd["results"][0]["media"]["mediaType"] = "music"
    seerr.on("GET", "/request", odd)

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationResponseError):
            await portal.list_requests()


# ---------------------------------------------------------------------------- one request


async def test_one_request_for_a_film(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/44", fixture("request_movie"))

    async with seerr.portal() as portal:
        request = await portal.get_request(44)

    assert request is not None
    assert (request.id, request.kind, request.status) == (
        44,
        TitleKind.MOVIE,
        RequestStatus.PENDING,
    )
    assert request.media.id == 30
    assert request.media.kind is TitleKind.MOVIE
    assert seerr.asked == ["GET /request/44"]


async def test_one_request_for_a_series_knows_the_seasons_of_the_title(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/43", fixture("request_series"))

    async with seerr.portal() as portal:
        request = await portal.get_request(43)

    assert request is not None
    assert [
        (season.season_number, season.status, season.status_4k) for season in request.media.seasons
    ] == [
        (1, MediaStatus.AVAILABLE, MediaStatus.UNKNOWN),
        (2, MediaStatus.PROCESSING, MediaStatus.UNKNOWN),
    ]
    assert request.media.tvdb_id == 371980


async def test_a_request_that_does_not_exist_is_none(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/99", refused(404, "Request not found."))

    async with seerr.portal() as portal:
        assert await portal.get_request(99) is None


# -------------------------------------------------------------------------------- counts


async def test_counts_with_the_failed_ones_from_the_list(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/count", fixture("request_count"))
    seerr.on(
        "GET",
        "/request",
        {**fixture("request_empty_list"), "pageInfo": {"pages": 2, "results": 2, "page": 1}},
        params=REQUEST_PARAMS_3,
    )

    async with seerr.portal() as portal:
        counts = await portal.count_requests()

    assert counts.model_dump() == {
        "total": 5,
        "movies": 3,
        "series": 2,
        "pending": 1,
        "approved": 2,
        "declined": 1,
        "failed": 2,
        "processing": 1,
        "available": 1,
        "completed": 1,
    }
    # Seerr counts no failed requests, so the list is asked for its total.
    assert seerr.asked == ["GET /request/count", "GET /request?take=1&skip=0&filter=failed"]


async def test_jellyseerr_2_counts_no_completed_requests_either(seerr: FakeSeerr) -> None:
    counted = fixture("request_count")
    del counted["completed"]
    seerr.on("GET", "/request/count", counted)

    totals = {"failed": 0, "completed": 4}
    seerr.on(
        "GET",
        "/request",
        lambda request: _total(totals[request.url.params["filter"]]),
        params=REQUEST_PARAMS_3,
    )

    async with seerr.portal() as portal:
        counts = await portal.count_requests()

    assert (counts.failed, counts.completed) == (0, 4)
    assert seerr.asked[1:] == [
        "GET /request?take=1&skip=0&filter=failed",
        "GET /request?take=1&skip=0&filter=completed",
    ]


async def test_before_jellyseerr_2_6_nothing_is_ever_completed(seerr: FakeSeerr) -> None:
    counted = fixture("request_count")
    del counted["completed"]
    seerr.on("GET", "/request/count", counted)
    seerr.on(
        "GET",
        "/request",
        lambda request: (
            refused(400, "request/query/filter must be equal to one of the allowed values")
            if request.url.params["filter"] == "completed"
            else _total(1)
        ),
    )

    async with seerr.portal() as portal:
        counts = await portal.count_requests()

    assert (counts.failed, counts.completed) == (1, 0)


def _total(count: int) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "pageInfo": {"pages": count, "pageSize": 1, "results": count, "page": 1},
            "results": [],
        },
    )
