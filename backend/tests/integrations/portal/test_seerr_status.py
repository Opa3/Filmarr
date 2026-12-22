"""Seerr: is it there, does the key work, and how failures of every call are worded."""

import logging
from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationRateLimitError,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
)
from filmarr.integrations.portal.base import PortalNotFoundError, RequestPortal
from filmarr.integrations.portal.seerr import Seerr
from filmarr.integrations.registry import adapter_available, build_adapter
from filmarr.logging import redact
from tests.integrations.portal.fake_seerr import (
    API_KEY,
    FakeSeerr,
    config,
    denied,
    fixture,
    refused,
)


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/settings/main", fixture("settings_main"))
    return fake


# ----------------------------------------------------------------------------- the adapter


async def test_the_registry_builds_the_adapter_for_seerr(seerr: FakeSeerr) -> None:
    assert adapter_available(ServiceKind.SEERR)

    async with build_adapter(config(), transport=seerr.transport()) as adapter:
        assert isinstance(adapter, Seerr)
        assert adapter.kind is ServiceKind.SEERR
        # The core only ever sees the interface. mypy checks here that the adapter fits it.
        portal: RequestPortal = adapter
        assert (await portal.status()).ok


async def test_leaving_the_context_closes_the_connection(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.status()

    with pytest.raises(RuntimeError, match="closed"):
        await portal.status()


# ------------------------------------------------------------------------------ status()


async def test_status_reports_version_and_name_and_proves_the_key(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        status = await portal.status()

    assert status.ok
    assert status.version == "3.5.2"
    assert status.instance_name == "Familienkino"
    assert status.message == ""
    # ``/status`` answers anybody: only the settings prove that the key is the right one.
    assert seerr.asked == ["GET /status", "GET /settings/main"]
    assert all(call.headers["x-api-key"] == API_KEY for call in seerr.calls)
    assert all(call.acting_user is None for call in seerr.calls)
    assert seerr.calls[0].headers["user-agent"].startswith("Filmarr/")


async def test_status_works_with_jellyseerr_2() -> None:
    seerr = FakeSeerr()
    seerr.on("GET", "/status", fixture("status_jellyseerr"))
    seerr.on("GET", "/settings/main", {"applicationTitle": "Jellyseerr", "apiKey": API_KEY})

    async with seerr.portal() as portal:
        status = await portal.status()

    assert (status.ok, status.version, status.instance_name) == (True, "2.7.3", "Jellyseerr")


async def test_a_wrong_key_is_not_ok_although_seerr_answers(seerr: FakeSeerr) -> None:
    wrong = "seerr-wrong-key-9876543210"

    async with seerr.portal(api_key=SecretStr(wrong)) as portal:
        status = await portal.status()

    assert not status.ok
    assert status.version == "3.5.2"
    assert status.message == "Seerr: the API key is not accepted (HTTP 403)"
    assert wrong not in status.message


async def test_without_a_key_nothing_is_tried(seerr: FakeSeerr) -> None:
    async with seerr.portal(api_key=None) as portal:
        status = await portal.status()

    assert not status.ok
    assert status.message == "Seerr: no API key is stored"
    assert seerr.asked == ["GET /status"]


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (httpx.ConnectError("no route to host"), "Seerr: not reachable"),
        (httpx.ReadTimeout("too slow"), "Seerr: request timed out"),
    ],
)
async def test_status_does_not_raise_when_seerr_is_gone(failure: Exception, message: str) -> None:
    def gone(request: httpx.Request) -> httpx.Response:
        raise failure

    async with Seerr(config(), transport=httpx.MockTransport(gone)) as portal:
        status = await portal.status()

    assert (status.ok, status.version, status.message) == (False, None, message)


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (httpx.Response(502), "Seerr: server error (HTTP 502)"),
        (httpx.Response(200, json={"name": "something else"}), "not what Seerr usually sends"),
        (httpx.Response(200, json=["a", "list"]), "not what Seerr usually sends"),
        (httpx.Response(200, text="<html>Login</html>"), "Seerr: response is not valid JSON"),
        (
            httpx.Response(302, headers={"location": "https://login.example.test/"}),
            "Seerr: the address redirects (HTTP 302), check the address and the URL base",
        ),
    ],
)
async def test_status_says_what_answered_instead_of_seerr(
    answer: httpx.Response, message: str
) -> None:
    seerr = FakeSeerr()
    seerr.on("GET", "/status", answer)

    async with seerr.portal() as portal:
        status = await portal.status()

    assert not status.ok
    assert message in status.message
    assert "login.example.test" not in status.message


async def test_status_reports_a_failure_behind_the_version(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/settings/main", status=503)

    async with seerr.portal() as portal:
        status = await portal.status()

    assert (status.ok, status.version) == (False, "3.5.2")
    assert status.message == "Seerr: server error (HTTP 503)"


async def test_the_name_of_the_connection_is_used_in_messages(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/settings/main", status=500)

    async with seerr.portal(name="Wunschliste") as portal:
        status = await portal.status()

    assert status.message == "Wunschliste: server error (HTTP 500)"


# ------------------------------------------------------- failures of every other call


async def test_other_calls_raise_when_seerr_is_gone() -> None:
    def gone(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host")

    async with Seerr(config(), transport=httpx.MockTransport(gone)) as portal:
        with pytest.raises(IntegrationUnavailableError, match="Seerr: not reachable"):
            await portal.list_users()


async def test_a_wrong_key_raises_the_auth_error(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/user", fixture("user_list"))

    async with seerr.portal(api_key=SecretStr("seerr-wrong-key-9876543210")) as portal:
        with pytest.raises(IntegrationAuthError) as error:
            await portal.list_users()

    assert str(error.value) == "Seerr: access denied (HTTP 403)"
    assert error.value.status_code == 403


async def test_too_many_requests_keep_the_wait(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/user", httpx.Response(429, headers={"retry-after": "30"}))

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationRateLimitError) as error:
            await portal.list_users()

    assert error.value.retry_after == timedelta(seconds=30)


async def test_what_the_validator_refuses_is_passed_on(seerr: FakeSeerr) -> None:
    seerr.on(
        "GET",
        "/request",
        refused(400, "request/query/filter must be equal to one of the allowed values: all"),
    )

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationResponseError) as error:
            await portal.list_requests()

    assert str(error.value) == (
        "Seerr: unexpected HTTP 400: request/query/filter must be equal to one of the allowed "
        "values: all"
    )
    assert error.value.status_code == 400


async def test_seerrs_own_words_reach_the_error_without_addresses_or_keys(
    seerr: FakeSeerr,
) -> None:
    said = (
        "[Radarr] Failed to add movie:\n  connect ECONNREFUSED "
        f"http://radarr.example.test:7878/api/v3/movie?apikey={API_KEY} (key {API_KEY})"
    )
    seerr.on("GET", "/movie/438631", refused(500, said))

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationUnavailableError) as error:
            await portal.get_movie(438631)

    assert str(error.value) == (
        "Seerr: server error (HTTP 500): [Radarr] Failed to add movie: connect ECONNREFUSED "
        "[address] (key ***)"
    )
    assert error.value.status_code == 500


async def test_a_long_sentence_of_seerr_is_cut(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/movie/438631", refused(500, "Unable to retrieve movie. " * 40))

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationUnavailableError) as error:
            await portal.get_movie(438631)

    assert len(str(error.value)) < 260
    assert str(error.value).endswith("…")


async def test_an_answer_without_json_keeps_the_plain_error(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/movie/438631", httpx.Response(500, text="<html>Bad Gateway</html>"))
    seerr.on("GET", "/tv/95396", httpx.Response(404, text="<html>Not Found</html>"))

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationUnavailableError) as server_error:
            await portal.get_movie(438631)
        # Not Seerr's "not found": something else answers at this address.
        with pytest.raises(IntegrationResponseError) as not_found:
            await portal.get_series(95396)

    assert str(server_error.value) == "Seerr: server error (HTTP 500)"
    assert str(not_found.value) == "Seerr: unexpected HTTP 404"
    assert not isinstance(not_found.value, PortalNotFoundError)


async def test_a_login_page_in_front_of_seerr_is_named(seerr: FakeSeerr) -> None:
    seerr.on(
        "GET", "/user", httpx.Response(302, headers={"location": "https://login.example.test/"})
    )

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationResponseError, match=r"the address redirects \(HTTP 302\)"):
            await portal.list_users()


async def test_an_unreadable_answer_is_reported_without_its_content(
    seerr: FakeSeerr, caplog: pytest.LogCaptureFixture
) -> None:
    broken = fixture("user_list")
    broken["results"][1]["id"] = "not-a-number"
    seerr.on("GET", "/user", broken)

    async with seerr.portal() as portal:
        with (
            caplog.at_level(logging.WARNING, logger="filmarr.integrations.portal.seerr"),
            pytest.raises(IntegrationResponseError) as error,
        ):
            await portal.list_users()

    assert str(error.value) == "Seerr: the answer is not what Seerr usually sends"
    # The log says where the answer broke, and nothing of what it contained.
    assert "results.1.id: int_parsing" in caplog.text
    assert "example.test" not in caplog.text
    assert "not-a-number" not in caplog.text


async def test_the_key_never_reaches_a_log_line(seerr: FakeSeerr) -> None:
    async with seerr.portal():
        pass

    assert redact(f"X-Api-Key: {API_KEY}") == "X-Api-Key: ***"


async def test_every_error_is_an_integration_error(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/request/1", refused(404, "Request not found."))
    seerr.on("DELETE", "/request/1", refused(404, "Request not found."))

    async with seerr.portal() as portal:
        assert await portal.get_request(1) is None
        with pytest.raises(IntegrationError) as error:
            await portal.delete_request(1)

    assert isinstance(error.value, PortalNotFoundError)
    assert str(error.value) == "Seerr: request 1 does not exist"


def test_denied_and_refused_look_like_seerr() -> None:
    assert denied().json() == {
        "status": 403,
        "error": "You do not have permission to access this endpoint",
    }
    assert refused(409, "x").json() == {"message": "x"}
