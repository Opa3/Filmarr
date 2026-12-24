"""Settings that are entered once for both apps: what Filmarr hands out to AudioARR, and the
page that takes AudioARR's over (``docs/einstellungen-teilen.md``)."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.connections import get_companions
from filmarr.core.companion import apply, compare, offer
from filmarr.core.companion.transfer import layout
from filmarr.core.connections.store import ConnectionDraft, create_connection
from filmarr.db.models.connections import Connection
from filmarr.integrations.base import ServiceKind

from .fake_audioarr import AUDIOARR_KEY, AUDIOARR_URL, FakeAudioarr

SETTINGS = "/api/v1/companion/settings"
TRANSFER = "/api/v1/companion/transfer"
PATH = "/api/v1/companion/settings/downloads"


@pytest.fixture(autouse=True)
async def _quiet(app: FastAPI) -> None:
    """Jobs stay queued: the checks the API asks for are not what these tests are about."""
    await app.state.job_worker.stop(grace=0)


async def connect(app: FastAPI, audioarr: FakeAudioarr) -> None:
    get_companions(app.state.context).use_audioarr_transport(audioarr.transport)
    await app.state.settings_store.update(
        "audioarr", {"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY}
    )


def handed_out(group: str = "downloads", **sections: dict[str, Any]) -> dict[str, Any]:
    return {"app": "audioarr", "version": "0.14.0", "group": group, "sections": sections}


async def add_connection(app: FastAPI, kind: ServiceKind, **values: Any) -> int:
    context = app.state.context
    async with context.session_factory() as session:
        connection = await create_connection(
            session, context.cipher, ConnectionDraft(kind=kind, **values)
        )
        await session.commit()
        return connection.id


async def connection_of(app: FastAPI, kind: ServiceKind) -> Connection | None:
    from filmarr.core.connections.store import connection_of_kind

    async with app.state.context.session_factory() as session:
        return await connection_of_kind(session, kind)


# ----------------------------------------------------------------------------- offer


async def test_only_what_holds_something_of_its_own_is_offered(app: FastAPI) -> None:
    store = app.state.settings_store
    await store.update(
        "ai",
        {
            "provider": "anthropic",
            "anthropic_api_key": "sk-ant-secret-0123456789",
            "max_tokens_per_day": 5_000,
        },
    )
    await store.update("ntfy", {"enabled": True, "topic": "medien"})

    ai = await offer(app.state.context, "ai")
    channels = await offer(app.state.context, "channels")

    assert ai == {"ai": {"provider": "anthropic", "anthropic_api_key": "sk-ant-secret-0123456789"}}
    # The default address of ntfy is nothing of the person's own, the switch is no access data.
    assert channels == {"ntfy": {"topic": "medien"}}
    assert await offer(app.state.context, "downloads") == {}


async def test_the_connections_are_offered_under_the_names_of_both_apps(app: FastAPI) -> None:
    await add_connection(
        app, ServiceKind.SABNZBD, base_url="http://sab:8080", api_key="sab-key-0123456789"
    )
    await add_connection(
        app,
        ServiceKind.QBITTORRENT,
        base_url="http://gluetun:8081",
        username="alex",
        password="qbit-pw-0123456789",
    )

    offered = await offer(app.state.context, "downloads")

    assert offered == {
        "sabnzbd": {"url": "http://sab:8080", "api_key": "sab-key-0123456789"},
        "qbittorrent": {
            "url": "http://gluetun:8081",
            "username": "alex",
            "password": "qbit-pw-0123456789",
        },
    }


async def test_a_switched_off_connection_is_offered_too(app: FastAPI) -> None:
    await add_connection(
        app,
        ServiceKind.PROWLARR,
        base_url="http://prowlarr:9696",
        api_key="prowlarr-key-0123456789",
        enabled=False,
    )

    assert (await offer(app.state.context, "downloads"))["prowlarr"]["url"] == (
        "http://prowlarr:9696"
    )


async def test_the_groups_name_no_switch_and_no_limit() -> None:
    for group in ("ai", "channels", "downloads"):
        for fields in layout(group).values():
            assert not {"enabled", "groups", "options", "public_url"} & set(fields)
            assert not any(name.startswith("max_") for name in fields)


# --------------------------------------------------------------------------- compare


async def test_every_field_is_new_the_same_or_different(app: FastAPI) -> None:
    await add_connection(
        app, ServiceKind.PROWLARR, base_url="http://prowlarr:9696", api_key="own-key-0123456789"
    )
    offered = {
        "prowlarr": {"url": "http://gluetun:9696", "api_key": "own-key-0123456789"},
        "sabnzbd": {"url": "http://sab:8080", "api_key": "sab-key-0123456789"},
    }

    rows = {(r.section, r.field): r for r in await compare(app.state.context, "downloads", offered)}

    assert rows["prowlarr", "url"].status == "different"
    assert rows["prowlarr", "url"].own == "http://prowlarr:9696"
    assert rows["prowlarr", "api_key"].status == "same"
    # No connection to SABnzbd here yet: everything is new.
    assert rows["sabnzbd", "url"].status == "new"
    secret = rows["sabnzbd", "api_key"]
    assert (secret.secret, secret.own, secret.other) == (True, None, None)


async def test_what_this_version_does_not_know_is_ignored(app: FastAPI) -> None:
    offered = {"ntfy": {"topic": "medien", "from_the_future": "x"}, "pigeon": {"loft": "north"}}

    rows = await compare(app.state.context, "channels", offered)

    assert [(r.section, r.field) for r in rows] == [("ntfy", "topic")]


# ----------------------------------------------------------------------------- apply


async def test_a_connection_is_made_from_the_values_of_the_other_app(app: FastAPI) -> None:
    offered = {"sabnzbd": {"url": "http://sab:8080", "api_key": "sab-key-0123456789"}}

    done = await apply(app.state.context, "downloads", offered, overwrite=False)

    assert done.result.applied == 2
    assert done.result.errors == {}
    connection = await connection_of(app, ServiceKind.SABNZBD)
    assert connection is not None
    assert connection.base_url == "http://sab:8080"
    assert connection.enabled is True
    assert done.check == [connection.id]
    # What was written is what comes back out, secrets decrypted.
    assert await offer(app.state.context, "downloads") == offered


async def test_a_connection_that_exists_gets_only_the_new_fields(app: FastAPI) -> None:
    connection_id = await add_connection(
        app, ServiceKind.PROWLARR, base_url="http://own-prowlarr:9696", api_key="own-key-0123456789"
    )
    offered = {
        "prowlarr": {"url": "http://other:9696", "api_key": "other-key-0123456789"},
        "qbittorrent": {"url": "http://gluetun:8081"},
    }

    done = await apply(app.state.context, "downloads", offered, overwrite=False)

    prowlarr = await connection_of(app, ServiceKind.PROWLARR)
    assert prowlarr is not None
    assert prowlarr.base_url == "http://own-prowlarr:9696"
    assert connection_id not in done.check
    assert done.result.applied == 1
    assert await connection_of(app, ServiceKind.QBITTORRENT) is not None


async def test_overwrite_replaces_what_is_different_and_asks_for_a_check(
    app: FastAPI,
) -> None:
    connection_id = await add_connection(
        app, ServiceKind.PROWLARR, base_url="http://own-prowlarr:9696", api_key="own-key-0123456789"
    )

    done = await apply(
        app.state.context,
        "downloads",
        {"prowlarr": {"url": "http://other:9696", "api_key": "own-key-0123456789"}},
        overwrite=True,
    )

    prowlarr = await connection_of(app, ServiceKind.PROWLARR)
    assert prowlarr is not None
    assert prowlarr.base_url == "http://other:9696"
    assert done.result.applied == 1, "the key is the same in both apps"
    assert done.check == [connection_id]


async def test_an_address_does_not_take_the_own_secret_along(app: FastAPI) -> None:
    await add_connection(
        app, ServiceKind.PROWLARR, base_url="http://own-prowlarr:9696", api_key="own-key-0123456789"
    )
    store = app.state.settings_store
    await store.update("ntfy", {"url": "https://ntfy.example.org", "token": "own-token-012345"})

    downloads = {"prowlarr": {"url": "http://other:9696"}}
    failed = await apply(app.state.context, "downloads", downloads, overwrite=True)
    channels = {"ntfy": {"url": "https://other.example.org"}}
    done = await apply(app.state.context, "channels", channels, overwrite=True)

    # The other app has no key for its Prowlarr: nothing to connect with.
    assert "api_key" in failed.result.errors["prowlarr"]
    prowlarr = await connection_of(app, ServiceKind.PROWLARR)
    assert prowlarr is not None and prowlarr.base_url == "http://own-prowlarr:9696"
    # ntfy works without a token.
    assert done.result.applied == 1
    ntfy = store.section("ntfy")
    assert (ntfy.url, ntfy.token) == ("https://other.example.org", None)


async def test_a_connection_that_cannot_be_made_is_named_without_values(app: FastAPI) -> None:
    # An address without a key is no connection of SABnzbd, and a bad address is none either.
    done = await apply(
        app.state.context,
        "downloads",
        {
            "sabnzbd": {"url": "http://sab:8080"},
            "prowlarr": {"url": "ftp://prowlarr", "api_key": "k-0123456789"},
        },
        overwrite=False,
    )

    assert done.result.applied == 0
    assert set(done.result.errors) == {"sabnzbd", "prowlarr"}
    assert "api_key" in done.result.errors["sabnzbd"]
    assert "k-0123456789" not in str(done.result.errors)
    assert await connection_of(app, ServiceKind.SABNZBD) is None
    assert await connection_of(app, ServiceKind.PROWLARR) is None


async def test_settings_are_written_and_the_rest_of_the_section_is_left_alone(
    app: FastAPI,
) -> None:
    store = app.state.settings_store
    await store.update("ntfy", {"enabled": True, "url": "https://ntfy.example.org"})

    done = await apply(
        app.state.context, "channels", {"ntfy": {"topic": "medien"}}, overwrite=False
    )

    ntfy = store.section("ntfy")
    assert done.result.applied == 1
    assert (ntfy.enabled, ntfy.url, ntfy.topic) == (True, "https://ntfy.example.org", "medien")


async def test_a_section_with_a_value_this_version_refuses_is_left_as_it_is(
    app: FastAPI,
) -> None:
    offered = {
        "ai": {"provider": "a_provider_from_the_future", "anthropic_model": "claude-x"},
        "ntfy": {"topic": "medien"},
    }

    refused = await apply(app.state.context, "ai", offered, overwrite=False)
    other = await apply(app.state.context, "channels", offered, overwrite=False)

    assert refused.result.applied == 0
    assert list(refused.result.errors) == ["ai"]
    assert "a_provider_from_the_future" not in refused.result.errors["ai"]
    assert app.state.settings_store.section("ai").anthropic_model == ""
    assert other.result.applied == 1


# -------------------------------------------------------------- what Filmarr hands out


async def test_nothing_is_handed_out_while_the_switch_is_off(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await app.state.settings_store.update("ntfy", {"token": "ntfy-token-0123456789"})

    answer = await client.get(f"{SETTINGS}/channels")

    assert answer.status_code == 409
    assert "ntfy-token-0123456789" not in answer.text


async def test_with_the_switch_on_the_api_key_gets_the_values_in_plain_text(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await add_connection(
        app, ServiceKind.SABNZBD, base_url="http://sab:8080", api_key="sab-key-0123456789"
    )
    await app.state.settings_store.update("audioarr", {"share_settings": True})

    answer = await client.get(PATH)

    assert answer.status_code == 200
    body = answer.json()
    assert body["app"] == "filmarr"
    assert body["group"] == "downloads"
    assert body["sections"] == {
        "sabnzbd": {"url": "http://sab:8080", "api_key": "sab-key-0123456789"}
    }


async def test_a_group_that_does_not_exist_is_refused(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await app.state.settings_store.update("audioarr", {"share_settings": True})

    assert (await client.get(f"{SETTINGS}/everything")).status_code == 422


async def test_a_browser_never_gets_the_values_not_even_an_admin(
    app: FastAPI, anonymous_client: httpx.AsyncClient
) -> None:
    code = app.state.auth._setup_code
    await app.state.auth.setup(
        code=code, username="admin", password="a-good-password-1", client="t"
    )
    await app.state.settings_store.update("audioarr", {"share_settings": True})
    await app.state.settings_store.update("ntfy", {"token": "ntfy-token-0123456789"})
    login = await anonymous_client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "a-good-password-1"}
    )
    assert login.status_code == 200

    answer = await anonymous_client.get(f"{SETTINGS}/channels")

    assert answer.status_code == 403
    assert "ntfy-token-0123456789" not in answer.text


async def test_without_a_login_there_is_nothing_at_all(
    app: FastAPI, anonymous_client: httpx.AsyncClient
) -> None:
    await app.state.settings_store.update("audioarr", {"share_settings": True})

    assert (await anonymous_client.get(f"{SETTINGS}/ai")).status_code == 401


# ------------------------------------------------------------ what the page asks AudioARR


async def test_without_the_connection_the_page_says_so(client: httpx.AsyncClient) -> None:
    answer = await client.get(f"{TRANSFER}/downloads")

    assert answer.status_code == 200
    assert answer.json() == {"state": "not_set_up", "message": None, "version": None, "rows": []}


@pytest.mark.parametrize(
    ("answer", "state"),
    [
        (httpx.Response(409, json={"detail": "off"}), "off"),
        (httpx.Response(404, json={"detail": "Not Found"}), "outdated"),
        (httpx.Response(500, json={"detail": "boom"}), "unreachable"),
        (httpx.Response(200, text="<html>login</html>"), "invalid"),
        ({"hello": "world"}, "invalid"),
        (handed_out("ai"), "invalid"),
        ({**handed_out(), "app": "filmarr"}, "invalid"),
    ],
)
async def test_every_way_audioarr_can_fail_is_a_state_not_an_error(
    app: FastAPI, client: httpx.AsyncClient, answer: Any, state: str
) -> None:
    await connect(app, FakeAudioarr(routes={PATH: answer}))

    body = (await client.get(f"{TRANSFER}/downloads")).json()

    assert body["state"] == state
    assert body["rows"] == []


async def test_a_wrong_key_and_a_stopped_audioarr_are_told_apart(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    audioarr = FakeAudioarr(routes={PATH: handed_out()})
    await connect(app, audioarr)

    audioarr.down = True
    assert (await client.get(f"{TRANSFER}/downloads")).json()["state"] == "unreachable"

    audioarr.down = False
    await app.state.settings_store.update("audioarr", {"api_key": "wrong-key-0123456789abcdef"})
    assert (await client.get(f"{TRANSFER}/downloads")).json()["state"] == "refused"


async def test_the_page_shows_how_the_values_compare_and_hides_the_secrets(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    audioarr = FakeAudioarr(
        routes={
            PATH: handed_out(
                prowlarr={"url": "http://gluetun:9696", "api_key": "prowlarr-key-0123456789"},
                sabnzbd={"url": "http://sab:8080"},
            )
        }
    )
    await connect(app, audioarr)
    await add_connection(
        app, ServiceKind.SABNZBD, base_url="http://sab:8080", api_key="sab-key-0123456789"
    )

    body = (await client.get(f"{TRANSFER}/downloads")).json()

    assert body["state"] == "ok"
    assert body["version"] == "0.14.0"
    assert [(r["section"], r["field"], r["status"]) for r in body["rows"]] == [
        ("prowlarr", "url", "new"),
        ("prowlarr", "api_key", "new"),
        ("sabnzbd", "url", "same"),
    ]
    assert "prowlarr-key-0123456789" not in str(body)
    assert audioarr.requests[-1].headers["x-api-key"] == AUDIOARR_KEY


async def test_taking_over_makes_the_connections_asks_for_their_check_and_shows_the_result(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    audioarr = FakeAudioarr(
        routes={
            PATH: handed_out(
                prowlarr={"url": "http://gluetun:9696", "api_key": "prowlarr-key-0123456789"}
            )
        }
    )
    await connect(app, audioarr)

    answer = await client.post(f"{TRANSFER}/downloads")

    assert answer.status_code == 200
    body = answer.json()
    assert body["result"] == {"applied": 2, "errors": {}}
    assert {(r["field"], r["status"]) for r in body["preview"]["rows"]} == {
        ("url", "same"),
        ("api_key", "same"),
    }
    prowlarr = await connection_of(app, ServiceKind.PROWLARR)
    assert prowlarr is not None
    queued = [
        job.payload["connection_id"]
        for job in await app.state.jobs.list(kind="connections.check")
        if "connection_id" in job.payload
    ]
    assert queued == [prowlarr.id]


async def test_nothing_is_taken_over_while_audioarr_does_not_hand_out(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await connect(app, FakeAudioarr(routes={PATH: httpx.Response(409, json={"detail": "off"})}))

    assert (await client.post(f"{TRANSFER}/downloads")).status_code == 409
