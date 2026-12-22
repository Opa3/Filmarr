"""Seerr: asking for titles, deciding requests, deleting them."""

from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from filmarr.integrations.base import IntegrationAuthError, IntegrationUnavailableError
from filmarr.integrations.portal.base import (
    NewRequest,
    PortalNotFoundError,
    PortalRefusedError,
    RefusalReason,
    RequestStatus,
    TitleKind,
)
from tests.integrations.portal.fake_seerr import FakeSeerr, denied, fixture, refused

MARA, JONAS, NOBODY = 7, 8, 99


def created(request_id: int = 44) -> httpx.Response:
    """Seerr answers a new request with ``201`` and the request."""
    return httpx.Response(201, json={**fixture("request_movie"), "id": request_id})


def movie_request(status: int, *, decided_by: Any = None) -> Any:
    data = fixture("request_movie")
    data["status"] = status
    data["modifiedBy"] = decided_by
    return data


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("POST", "/request", created())
    fake.on("GET", "/request/44", fixture("request_movie"))
    fake.on("GET", "/request/43", fixture("request_series"))
    fake.on("GET", "/service/radarr", fixture("service_radarr"))
    fake.on("GET", "/service/sonarr", fixture("service_sonarr"))
    fake.on("GET", "/user/7", fixture("user"))
    fake.on("GET", "/user/8", fixture("user_advanced"))
    fake.on("GET", "/user/99", refused(404, "User not found."))
    return fake


# ----------------------------------------------------------------------------- asking


async def test_asking_for_a_film_as_the_owner_of_the_key(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        request = await portal.create_request(NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134))

    post = seerr.called("POST", "/request")[0]
    assert post.body == {"mediaType": "movie", "mediaId": 693134, "is4k": False}
    assert post.acting_user is None
    assert post.headers["content-type"] == "application/json"
    # The answer of the change is not relied upon: the request is read again.
    assert seerr.asked == ["POST /request", "GET /request/44"]
    assert (request.id, request.status) == (44, RequestStatus.PENDING)


async def test_asking_for_a_whole_series_and_for_single_seasons(seerr: FakeSeerr) -> None:
    seerr.on("POST", "/request", created(43))

    async with seerr.portal() as portal:
        await portal.create_request(NewRequest(kind=TitleKind.SERIES, tmdb_id=95396))
        await portal.create_request(
            NewRequest(kind=TitleKind.SERIES, tmdb_id=95396, seasons=(2, 1, 2), is_4k=True)
        )

    whole, some = (call.body for call in seerr.called("POST", "/request"))
    assert whole == {"mediaType": "tv", "mediaId": 95396, "is4k": False, "seasons": "all"}
    assert some == {"mediaType": "tv", "mediaId": 95396, "is4k": True, "seasons": [1, 2]}


async def test_in_the_name_of_a_person_seerr_applies_the_rules_of_that_person(
    seerr: FakeSeerr,
) -> None:
    async with seerr.portal() as portal:
        await portal.create_request(NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, user_id=MARA))

    post = seerr.called("POST", "/request")[0]
    assert post.acting_user == "7"
    assert "userId" not in post.body


async def test_approved_at_once_the_owner_asks_for_the_person(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.create_request(
            NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, user_id=MARA, approve=True)
        )

    post = seerr.called("POST", "/request")[0]
    assert post.acting_user is None
    assert post.body == {"mediaType": "movie", "mediaId": 693134, "is4k": False, "userId": 7}


async def test_wishes_for_server_profile_and_folder(seerr: FakeSeerr) -> None:
    seerr.on("POST", "/request", created(43))
    wish = NewRequest(
        kind=TitleKind.SERIES,
        tmdb_id=95396,
        seasons=(2,),
        user_id=JONAS,
        server_id=0,
        profile_id=6,
        root_folder="/data/media/tv",
        language_profile_id=1,
        tags=(3, 4),
    )

    async with seerr.portal() as portal:
        await portal.create_request(wish)

    # The server has to exist and the person has to be allowed to choose, then it is sent.
    assert seerr.asked == [
        "GET /service/sonarr",
        "GET /user/8",
        "POST /request",
        "GET /request/43",
    ]
    assert seerr.called("POST", "/request")[0].body == {
        "mediaType": "tv",
        "mediaId": 95396,
        "is4k": False,
        "seasons": [2],
        "serverId": 0,
        "profileId": 6,
        "rootFolder": "/data/media/tv",
        "languageProfileId": 1,
        "tags": [3, 4],
    }
    assert seerr.called("POST", "/request")[0].acting_user == "8"


async def test_a_person_who_may_not_choose_is_refused_before_seerr_drops_the_wish(
    seerr: FakeSeerr,
) -> None:
    """Seerr 3.5 would take the request and leave the wish out without a word."""
    async with seerr.portal() as portal:
        with pytest.raises(PortalRefusedError) as error:
            await portal.create_request(
                NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, user_id=MARA, profile_id=4)
            )

    assert error.value.reason is RefusalReason.NO_PERMISSION
    assert "may not choose the server, profile or folder" in str(error.value)
    assert seerr.called("POST", "/request") == []


async def test_the_owner_may_always_choose_for_a_person(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.create_request(
            NewRequest(
                kind=TitleKind.MOVIE,
                tmdb_id=693134,
                user_id=MARA,
                approve=True,
                is_4k=True,
                server_id=1,
                root_folder="/data/media/movies-4k",
            )
        )

    assert seerr.asked == ["GET /service/radarr", "POST /request", "GET /request/44"]
    assert seerr.called("POST", "/request")[0].body == {
        "mediaType": "movie",
        "mediaId": 693134,
        "is4k": True,
        "userId": 7,
        "serverId": 1,
        "rootFolder": "/data/media/movies-4k",
    }


@pytest.mark.parametrize(
    ("server_id", "is_4k", "words"),
    [
        (5, False, "has no server 5 for films in standard quality"),
        (1, False, "has no server 1 for films in standard quality"),
        (0, True, "has no server 0 for films in 4K"),
    ],
)
async def test_a_server_seerr_does_not_have_for_that_quality_is_refused(
    seerr: FakeSeerr, server_id: int, is_4k: bool, words: str
) -> None:
    """Since 3.5.2 Seerr falls back to its default server and drops the other wishes."""
    async with seerr.portal() as portal:
        with pytest.raises(PortalRefusedError) as error:
            await portal.create_request(
                NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, server_id=server_id, is_4k=is_4k)
            )

    assert error.value.reason is RefusalReason.UNKNOWN_SERVER
    assert words in str(error.value)
    assert seerr.called("POST", "/request") == []


@pytest.mark.parametrize(
    ("answer", "reason", "detail"),
    [
        (
            refused(403, "Movie Quota exceeded."),
            RefusalReason.QUOTA_EXCEEDED,
            "Movie Quota exceeded.",
        ),
        (
            refused(403, "Series Quota exceeded."),
            RefusalReason.QUOTA_EXCEEDED,
            "Series Quota exceeded.",
        ),
        (
            refused(403, "This media is blocklisted."),
            RefusalReason.BLOCKLISTED,
            "This media is blocklisted.",
        ),
        (
            refused(403, "This media is blacklisted."),
            RefusalReason.BLOCKLISTED,
            "This media is blacklisted.",
        ),
        (
            refused(403, "You do not have permission to make 4K movie requests."),
            RefusalReason.NO_PERMISSION,
            "You do not have permission to make 4K movie requests.",
        ),
        (
            refused(409, "Request for this media already exists."),
            RefusalReason.ALREADY_REQUESTED,
            "Request for this media already exists.",
        ),
        (
            httpx.Response(409),
            RefusalReason.ALREADY_REQUESTED,
            None,
        ),
        (
            httpx.Response(202, json={"message": "No seasons available to request"}),
            RefusalReason.NOTHING_TO_REQUEST,
            "No seasons available to request",
        ),
    ],
)
async def test_seerr_says_no_for_a_reason(
    seerr: FakeSeerr, answer: httpx.Response, reason: RefusalReason, detail: str | None
) -> None:
    seerr.on("POST", "/request", answer)

    async with seerr.portal() as portal:
        with pytest.raises(PortalRefusedError) as error:
            await portal.create_request(
                NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, user_id=MARA)
            )

    assert error.value.reason is reason
    assert error.value.detail == detail
    assert error.value.status_code == answer.status_code
    assert str(error.value).startswith("Seerr: ")
    if detail:
        assert detail in str(error.value)
    assert seerr.asked[-1] == "POST /request"


async def test_a_person_seerr_does_not_know(seerr: FakeSeerr) -> None:
    """For an unknown person the guard answers the same 403 as for a wrong key."""
    async with seerr.portal() as portal:
        with pytest.raises(PortalNotFoundError) as error:
            await portal.create_request(
                NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, user_id=NOBODY)
            )

    assert str(error.value) == "Seerr: the person does not exist in Seerr"
    assert seerr.asked == ["POST /request", "GET /user/99"]


async def test_a_person_seerr_does_not_know_when_the_owner_asks_for_them(
    seerr: FakeSeerr,
) -> None:
    """Seerr answers 500 with the words of its database layer."""
    seerr.on(
        "POST",
        "/request",
        refused(500, 'Could not find any entity of type "User" matching: {\n    "id": 99\n}'),
    )

    async with seerr.portal() as portal:
        with pytest.raises(PortalNotFoundError) as error:
            await portal.create_request(
                NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, user_id=NOBODY, approve=True)
            )

    assert str(error.value) == "Seerr: the person does not exist in Seerr"


async def test_a_wrong_key_is_still_a_wrong_key_when_acting_for_a_person(
    seerr: FakeSeerr,
) -> None:
    async with seerr.portal(api_key=SecretStr("seerr-wrong-key-9876543210")) as portal:
        with pytest.raises(IntegrationAuthError):
            await portal.create_request(
                NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134, user_id=MARA)
            )


async def test_a_failure_inside_seerr_while_asking(seerr: FakeSeerr) -> None:
    seerr.on(
        "POST",
        "/request",
        refused(500, "[TMDB] Failed to fetch movie details: Request failed with status code 404"),
    )

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationUnavailableError) as error:
            await portal.create_request(NewRequest(kind=TitleKind.MOVIE, tmdb_id=1))

    assert "[TMDB] Failed to fetch movie details" in str(error.value)


def test_a_new_request_checks_its_seasons() -> None:
    with pytest.raises(ValidationError, match="a film has no seasons"):
        NewRequest(kind=TitleKind.MOVIE, tmdb_id=1, seasons=(1,))
    with pytest.raises(ValidationError, match="use None for all of them"):
        NewRequest(kind=TitleKind.SERIES, tmdb_id=1, seasons=())

    plain = NewRequest(kind=TitleKind.SERIES, tmdb_id=1, seasons=(1,))
    assert not plain.has_wishes
    assert NewRequest(kind=TitleKind.MOVIE, tmdb_id=1, tags=()).has_wishes


# ---------------------------------------------------------------------------- deciding


async def test_approving_a_waiting_request(seerr: FakeSeerr) -> None:
    admin = fixture("user_list")["results"][0]
    seerr.on(
        "GET",
        "/request/44",
        movie_request(1),
        movie_request(2, decided_by=admin),
    )
    seerr.on("POST", "/request/44/approve", movie_request(2, decided_by=admin))

    async with seerr.portal() as portal:
        approved = await portal.approve_request(44)

    assert seerr.asked == ["GET /request/44", "POST /request/44/approve", "GET /request/44"]
    assert seerr.called("POST", "/request/44/approve")[0].body is None
    assert approved.status is RequestStatus.APPROVED
    assert approved.decided_by is not None
    assert approved.decided_by.display_name == "Admin"


async def test_declining_in_the_name_of_a_person(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/44", movie_request(1), movie_request(3))
    seerr.on("POST", "/request/44/decline", movie_request(3))

    async with seerr.portal() as portal:
        declined = await portal.decline_request(44, acting_user_id=JONAS)

    assert declined.status is RequestStatus.DECLINED
    assert seerr.called("POST", "/request/44/decline")[0].acting_user == "8"
    # Reading happens with the key alone: the owner sees every request.
    assert [call.acting_user for call in seerr.called("GET", "/request/44")] == [None, None]


async def test_retrying_a_failed_request(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/42", fixture("request_failed_4k"))
    seerr.on("POST", "/request/42/retry", fixture("request_failed_4k"))

    async with seerr.portal() as portal:
        await portal.retry_request(42)

    assert seerr.asked == ["GET /request/42", "POST /request/42/retry", "GET /request/42"]


@pytest.mark.parametrize(
    ("action", "status", "words"),
    [
        ("approve", 2, "request 44 is approved, only a pending one"),
        ("decline", 5, "request 44 is completed, only a pending one"),
        ("retry", 1, "request 44 is pending, only a failed one"),
    ],
)
async def test_only_waiting_requests_are_decided_and_only_failed_ones_retried(
    seerr: FakeSeerr, action: str, status: int, words: str
) -> None:
    """Seerr before 3.5 would change any request. The adapter holds every version to the
    rule of 3.5."""
    seerr.on("GET", "/request/44", movie_request(status))

    async with seerr.portal() as portal:
        with pytest.raises(PortalRefusedError) as error:
            await getattr(portal, f"{action}_request")(44)

    assert error.value.reason is RefusalReason.WRONG_STATE
    assert words in str(error.value)
    assert seerr.asked == ["GET /request/44"]


async def test_somebody_else_decided_in_the_same_moment(seerr: FakeSeerr) -> None:
    seerr.on(
        "POST",
        "/request/44/approve",
        refused(409, "Only pending requests can be approved or declined."),
    )

    async with seerr.portal() as portal:
        with pytest.raises(PortalRefusedError) as error:
            await portal.approve_request(44)

    assert error.value.reason is RefusalReason.WRONG_STATE
    assert error.value.detail == "Only pending requests can be approved or declined."


async def test_deciding_a_request_that_does_not_exist(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/45", refused(404, "Request not found."))

    async with seerr.portal() as portal:
        with pytest.raises(PortalNotFoundError, match="Seerr: request 45 does not exist"):
            await portal.approve_request(45)


async def test_a_person_without_the_right_cannot_decide(seerr: FakeSeerr) -> None:
    """The guard answers a bare 403. Looking the person up tells it apart from a wrong key."""
    seerr.on("POST", "/request/44/approve", denied())

    async with seerr.portal() as portal:
        with pytest.raises(PortalRefusedError) as error:
            await portal.approve_request(44, acting_user_id=MARA)

    assert error.value.reason is RefusalReason.NO_PERMISSION
    assert str(error.value) == "Seerr: the person is not allowed to do this in Seerr"
    assert seerr.asked == ["GET /request/44", "POST /request/44/approve", "GET /user/7"]


# ----------------------------------------------------------------------------- deleting


async def test_deleting_a_request(seerr: FakeSeerr) -> None:
    seerr.on("DELETE", "/request/44", status=204)

    async with seerr.portal() as portal:
        await portal.delete_request(44, acting_user_id=JONAS)

    assert seerr.asked == ["DELETE /request/44"]
    assert seerr.calls[0].acting_user == "8"
    assert seerr.calls[0].body is None


async def test_deleting_what_is_not_there_or_not_yours(seerr: FakeSeerr) -> None:
    seerr.on("DELETE", "/request/45", refused(404, "Request not found."))
    seerr.on(
        "DELETE", "/request/44", refused(401, "You do not have permission to delete this request.")
    )

    async with seerr.portal() as portal:
        with pytest.raises(PortalNotFoundError, match="request 45 does not exist"):
            await portal.delete_request(45)
        with pytest.raises(PortalRefusedError) as error:
            await portal.delete_request(44, acting_user_id=MARA)

    assert error.value.reason is RefusalReason.NO_PERMISSION
    assert error.value.status_code == 401


async def test_seerrs_csrf_protection_blocks_every_change(seerr: FakeSeerr) -> None:
    """With "CSRF Protection" switched on Seerr wants a cookie no API client has."""
    seerr.on("POST", "/request", refused(403, "invalid csrf token"))

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationAuthError) as error:
            await portal.create_request(NewRequest(kind=TitleKind.MOVIE, tmdb_id=693134))

    assert str(error.value) == (
        "Seerr: refuses every change from outside while its CSRF protection is on "
        "(Settings, Network)"
    )
