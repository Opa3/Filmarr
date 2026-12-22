"""The AudioARR client, its settings section and the connection test (``docs/audioarr.md``)."""

import httpx
import pytest
from fastapi import FastAPI

from filmarr.connections import build_audioarr, get_companions
from filmarr.core.settings.sections.audioarr import AudioarrSettings
from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationResponseError,
    IntegrationUnavailableError,
)
from filmarr.integrations.companion.audioarr import AudioarrClient
from filmarr.logging import redact

from .fake_audioarr import AUDIOARR_KEY, AUDIOARR_PUBLIC_URL, AUDIOARR_URL, FakeAudioarr


def _client(
    audioarr: FakeAudioarr, key: str = AUDIOARR_KEY, public_url: str = ""
) -> AudioarrClient:
    settings = AudioarrSettings(url=AUDIOARR_URL, api_key=key, public_url=public_url)
    return build_audioarr(settings, transport=audioarr.transport)


# ------------------------------------------------------------------------------- client


async def test_the_status_names_the_version() -> None:
    audioarr = FakeAudioarr(version="0.11.0")

    async with _client(audioarr) as client:
        status = await client.status()

    assert status.ok
    assert status.version == "0.11.0"
    assert status.message == "AudioARR 0.11.0"
    assert audioarr.requests[0].url.path == "/api/v1/system/status"
    assert audioarr.requests[0].headers["x-api-key"] == AUDIOARR_KEY


async def test_a_wrong_key_and_a_stopped_audioarr_are_told_apart() -> None:
    audioarr = FakeAudioarr()

    async with _client(audioarr, key="wrong-key-0123456789abcdef") as client:
        wrong = await client.status()
        with pytest.raises(IntegrationAuthError):
            await client.get_json("/api/v1/overview")
    audioarr.down = True
    async with _client(audioarr) as client:
        down = await client.status()
        with pytest.raises(IntegrationUnavailableError):
            await client.get_json("/api/v1/overview")

    assert (wrong.ok, wrong.auth_failed) == (False, True)
    assert wrong.message == "AudioARR: access denied (HTTP 401)"
    assert (down.ok, down.auth_failed) == (False, False)
    assert down.message == "AudioARR: not reachable"


async def test_an_address_that_is_not_audioarr() -> None:
    def other_app(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok"})

    settings = AudioarrSettings(url=AUDIOARR_URL, api_key=AUDIOARR_KEY)
    async with build_audioarr(settings, transport=httpx.MockTransport(other_app)) as client:
        status = await client.status()

    assert not status.ok
    assert status.message == "AudioARR: the address answers, but not like AudioARR"


async def test_a_redirect_is_an_error_and_not_followed() -> None:
    def login_page(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://sso.test/login"})

    settings = AudioarrSettings(url=AUDIOARR_URL, api_key=AUDIOARR_KEY)
    async with build_audioarr(settings, transport=httpx.MockTransport(login_page)) as client:
        with pytest.raises(IntegrationResponseError, match="redirects"):
            await client.get_json("/api/v1/system/status")


async def test_json_and_bytes_come_from_audioarr_s_api_only() -> None:
    audioarr = FakeAudioarr(
        routes={
            "/api/v1/overview": {"waiting": {}},
            "/api/v1/covers/1": httpx.Response(
                200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpeg"}
            ),
        }
    )

    async with _client(audioarr) as client:
        overview = await client.get_json("/api/v1/overview", {"q": "Dune"})
        cover = await client.get_bytes("/api/v1/covers/1")
        with pytest.raises(ValueError, match="not a path"):
            await client.get_json("https://elsewhere.test/api/v1/overview")

    assert overview == {"waiting": {}}
    assert cover == (b"\xff\xd8jpeg", "image/jpeg")
    assert audioarr.requests[0].url.params["q"] == "Dune"


async def test_links_use_the_public_address() -> None:
    audioarr = FakeAudioarr()

    async with _client(audioarr, public_url=AUDIOARR_PUBLIC_URL) as client:
        assert client.link("/app/books/B0ABC") == f"{AUDIOARR_PUBLIC_URL}/app/books/B0ABC"
    async with _client(audioarr) as client:
        assert client.link("app/books/B0ABC") == f"{AUDIOARR_URL}/app/books/B0ABC"


async def test_the_key_never_reaches_a_log_line() -> None:
    async with _client(FakeAudioarr()):
        pass

    assert AUDIOARR_KEY not in redact(f"key {AUDIOARR_KEY}")


# ----------------------------------------------------------------------------- helper


async def test_companions_hand_out_a_client_only_while_it_is_set_up(app: FastAPI) -> None:
    companions = get_companions(app.state.context)
    companions.use_audioarr_transport(FakeAudioarr().transport)

    assert companions.audioarr() is None
    assert not companions.audioarr_settings().configured()

    await app.state.settings_store.update(
        "audioarr", {"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY}
    )
    client = companions.audioarr()

    assert client is not None
    async with client:
        assert (await client.status()).ok


def test_the_settings_name_what_is_missing() -> None:
    assert AudioarrSettings().missing() == ["url", "api_key"]
    assert AudioarrSettings(url=AUDIOARR_URL).missing() == ["api_key"]
    with pytest.raises(ValueError, match="url, api_key"):
        build_audioarr(AudioarrSettings())


# ------------------------------------------------------------------------------ API


async def test_the_key_is_never_shown_by_the_settings_api(client: httpx.AsyncClient) -> None:
    saved = await client.patch(
        "/api/v1/settings/audioarr",
        json={"url": AUDIOARR_URL + "/", "api_key": AUDIOARR_KEY, "public_url": "https://a.test/"},
    )
    everything = await client.get("/api/v1/settings")

    assert saved.status_code == 200, saved.text
    assert saved.json() == {
        "url": AUDIOARR_URL,
        "public_url": "https://a.test",
        "share_settings": False,
        "audiobooks_in_suggestions": False,
        "api_key_set": True,
    }
    assert everything.json()["audioarr"] == saved.json()
    assert AUDIOARR_KEY not in saved.text + everything.text


async def test_the_connection_test_uses_the_form_and_saves_nothing(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    companions = get_companions(app.state.context)
    companions.use_audioarr_transport(FakeAudioarr(version="0.11.0").transport)

    empty = await client.post("/api/v1/companions/audioarr/test")
    wrong = await client.post(
        "/api/v1/companions/audioarr/test",
        json={"url": AUDIOARR_URL, "api_key": "wrong-key-0123456789abcdef"},
    )
    right = await client.post(
        "/api/v1/companions/audioarr/test", json={"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY}
    )
    invalid = await client.post("/api/v1/companions/audioarr/test", json={"url": "ftp://x"})

    assert empty.json()["ok"] is False
    assert "url, api_key" in empty.json()["message"]
    assert wrong.json()["ok"] is False
    assert wrong.json()["auth_failed"] is True
    assert right.json()["ok"] is True
    assert right.json()["version"] == "0.11.0"
    assert invalid.status_code == 422
    assert not app.state.settings_store.get(AudioarrSettings).configured()


async def test_the_connection_test_needs_a_login(anonymous_client: httpx.AsyncClient) -> None:
    response = await anonymous_client.post("/api/v1/companions/audioarr/test")

    assert response.status_code == 401
