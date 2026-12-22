from datetime import UTC, datetime, timedelta

import httpx
import pytest

from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationRateLimitError,
    IntegrationResponseError,
    IntegrationUnavailableError,
)
from filmarr.integrations.http import build_client, request, request_json, retry_after_header
from filmarr.logging import register_secret


def _client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return build_client("http://radarr:7878/", transport=handler)


async def test_request_json_returns_parsed_body() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"version": "1.2"}))

    async with _client(transport) as client:
        assert await request_json(client, "GET", "/api/v3/system/status", system="Radarr") == {
            "version": "1.2"
        }


async def test_user_agent_identifies_filmarr() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["user-agent"])
        return httpx.Response(200, json={})

    async with _client(httpx.MockTransport(handler)) as client:
        await request_json(client, "GET", "/", system="Radarr")

    assert seen[0].startswith("Filmarr/")


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, IntegrationAuthError),
        (403, IntegrationAuthError),
        (404, IntegrationResponseError),
        (429, IntegrationRateLimitError),
        (502, IntegrationUnavailableError),
    ],
)
async def test_http_errors_are_translated(status: int, expected: type[IntegrationError]) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(status))

    async with _client(transport) as client:
        with pytest.raises(expected) as error:
            await request_json(client, "GET", "/x", system="Radarr")

    assert error.value.status_code == status


async def test_network_error_is_unavailable_and_hides_the_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with _client(httpx.MockTransport(handler)) as client:
        with pytest.raises(IntegrationUnavailableError) as error:
            await request_json(client, "GET", "/search?apikey=topsecret", system="Radarr")

    assert "topsecret" not in str(error.value)
    assert error.value.status_code is None


async def test_a_timeout_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    async with _client(httpx.MockTransport(handler)) as client:
        with pytest.raises(IntegrationUnavailableError, match="Radarr: request timed out"):
            await request_json(client, "GET", "/x", system="Radarr")


async def test_the_address_is_used_without_a_trailing_slash_and_redirects_are_not_followed() -> (
    None
):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://elsewhere.test/login?apikey=k"})

    async with _client(httpx.MockTransport(handler)) as client:
        with pytest.raises(IntegrationResponseError) as error:
            await request(client, "POST", "/api/v3/command", system="Radarr", json={})

    # A login page behind a redirect is not the API, and a POST must not look delivered.
    assert seen == ["http://radarr:7878/api/v3/command"]
    assert error.value.status_code == 302
    assert str(error.value) == (
        "Radarr: the address redirects (HTTP 302), check the address and the URL base"
    )


@pytest.mark.parametrize("status", [301, 303, 307, 308])
async def test_every_redirect_is_an_error(status: int) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(status))

    async with _client(transport) as client:
        with pytest.raises(
            IntegrationResponseError, match=rf"^SABnzbd: the address redirects \(HTTP {status}\)"
        ):
            await request_json(client, "GET", "/api", system="SABnzbd")


async def test_invalid_json_is_a_response_error() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="<html>"))

    async with _client(transport) as client:
        with pytest.raises(IntegrationResponseError):
            await request_json(client, "GET", "/x", system="Radarr")


async def test_too_many_requests_is_worth_retrying_and_says_when() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(429, headers={"Retry-After": "90"})
    )

    async with _client(transport) as client:
        with pytest.raises(IntegrationUnavailableError) as error:
            await request_json(client, "GET", "/x", system="Radarr")

    assert isinstance(error.value, IntegrationRateLimitError)
    assert error.value.retry_after == timedelta(seconds=90)
    assert str(error.value) == (
        "Radarr: too many requests or temporarily blocked (HTTP 429, retry in 2 min)"
    )


async def test_an_adapter_can_word_the_refusal_itself() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(429, text="busy", headers={"Retry-After": "90"})
    )
    seen: list[tuple[str, timedelta | None]] = []

    def word(response: httpx.Response, retry_after: timedelta | None) -> str:
        seen.append((response.text, retry_after))
        return "Gerade gesperrt"

    async with _client(transport) as client:
        with pytest.raises(IntegrationRateLimitError) as error:
            await request_json(client, "GET", "/x", system="Radarr", rate_limit_message=word)

    assert str(error.value) == "Gerade gesperrt"
    assert error.value.retry_after == timedelta(seconds=90)
    assert seen == [("busy", timedelta(seconds=90))]


def _refused(request: httpx.Request) -> httpx.Response:
    return httpx.Response(400, json={"message": "This movie has already been added"})


def _words(response: httpx.Response) -> str | None:
    message = response.json().get("message")
    return message if isinstance(message, str) else None


async def test_an_adapter_can_pass_on_why_the_service_refuses() -> None:
    async with _client(httpx.MockTransport(_refused)) as client:
        with pytest.raises(IntegrationResponseError) as error:
            await request(client, "POST", "/x", system="Radarr 4K", refusal_message=_words)

    assert str(error.value) == "Radarr 4K: This movie has already been added (HTTP 400)"
    assert error.value.status_code == 400


async def test_without_words_the_refusal_keeps_the_plain_message() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(404, json={"message": ""}))

    async with _client(transport) as client:
        with pytest.raises(IntegrationResponseError) as error:
            await request(client, "GET", "/x", system="Radarr", refusal_message=_words)

    assert str(error.value) == "Radarr: unexpected HTTP 404"


@pytest.mark.parametrize(
    ("status", "expected"), [(401, IntegrationAuthError), (502, IntegrationUnavailableError)]
)
async def test_only_refusals_are_worded_by_the_adapter(
    status: int, expected: type[IntegrationError]
) -> None:
    asked: list[int] = []

    def words(response: httpx.Response) -> str:
        asked.append(response.status_code)
        return "said something"

    transport = httpx.MockTransport(lambda request: httpx.Response(status, json={}))
    async with _client(transport) as client:
        with pytest.raises(expected) as error:
            await request(client, "GET", "/x", system="Radarr", refusal_message=words)

    assert "said something" not in str(error.value)
    assert asked == []


async def test_a_refusal_is_cut_and_never_shows_a_secret() -> None:
    register_secret("indexer-key-0123456789")
    said = iter(["x" * 500, "Invalid request to\n  /api?apikey=indexer-key-0123456789"])

    async with _client(httpx.MockTransport(_refused)) as client:
        with pytest.raises(IntegrationResponseError) as long:
            await request(
                client, "GET", "/x", system="Radarr", refusal_message=lambda _: next(said)
            )
        with pytest.raises(IntegrationResponseError) as masked:
            await request(
                client, "GET", "/x", system="Radarr", refusal_message=lambda _: next(said)
            )

    words = str(long.value).removeprefix("Radarr: ").removesuffix(" (HTTP 400)")
    assert len(words) == 300
    assert words.endswith("…")
    assert "indexer-key-0123456789" not in str(masked.value)
    assert str(masked.value).startswith("Radarr: Invalid request to /api?apikey=")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("120", timedelta(minutes=2)),
        ("Wed, 18 Nov 2026 14:15:00 GMT", timedelta(minutes=15)),
        ("Wed, 18 Nov 2026 13:00:00 GMT", timedelta(0)),
        ("soon", None),
    ],
)
def test_retry_after_header(value: str | None, expected: timedelta | None) -> None:
    now = datetime(2026, 11, 18, 14, 0, tzinfo=UTC)
    assert retry_after_header(value, now=now) == expected
