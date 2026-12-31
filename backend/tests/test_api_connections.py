"""``/api/v1/connections``: one connection per service, credentials never come back."""

import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.connections import get_connections
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.integrations.base import ServiceKind
from filmarr.jobs import JobQueue
from tests.connections.support import RADARR_KEY, FakeRadarr
from tests.support import job_done

NEW_RADARR = {"kind": "radarr", "base_url": "http://radarr:7878/", "api_key": RADARR_KEY}


@pytest.fixture
def fake(app: FastAPI) -> FakeRadarr:
    radarr = FakeRadarr()
    get_connections(app.state.context).use_transport(ServiceKind.RADARR, radarr.transport)
    return radarr


async def _create(client: httpx.AsyncClient, **values: Any) -> dict[str, Any]:
    response = await client.post("/api/v1/connections", json={**NEW_RADARR, **values})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def _checked(app: FastAPI, connection_id: int) -> None:
    """Wait for the check the API asked for after a change of this connection."""
    jobs: JobQueue = app.state.jobs
    queued = [
        job
        for job in await jobs.list(kind="connections.check")
        if job.payload.get("connection_id") == connection_id
    ]
    assert queued, "the API asked for a check"
    await job_done(jobs, queued[0].id)


async def _state(app: FastAPI, connection_id: int) -> ConnectionState:
    session_factory: async_sessionmaker[AsyncSession] = app.state.session_factory
    async with session_factory() as session:
        row = await session.get(Connection, connection_id)
        assert row is not None
        return row.state


# --------------------------------------------------------------------------------- kinds


async def test_the_kinds_say_what_a_connection_needs(client: httpx.AsyncClient) -> None:
    kinds = (await client.get("/api/v1/connections/kinds")).json()

    assert [kind["kind"] for kind in kinds] == [
        "seerr",
        "radarr",
        "sonarr",
        "sabnzbd",
        "qbittorrent",
        "prowlarr",
        "jellyfin",
        "bazarr",
        "tdarr",
    ]
    qbittorrent = kinds[4]
    assert qbittorrent["label"] == "qBittorrent"
    assert qbittorrent["authentication"] == "api_key_or_login"
    assert qbittorrent["default_port"] == 8080
    assert qbittorrent["webhooks"] is False
    assert qbittorrent["adapter_available"] is True
    assert set(qbittorrent["options"]["properties"]) == {"categories"}
    assert kinds[1]["options"]["properties"] == {}


# ------------------------------------------------------------------------ create and read


@pytest.mark.usefixtures("fake")
async def test_a_new_connection_is_checked_at_once_and_its_key_never_comes_back(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    created = await _create(client)

    assert created["kind"] == "radarr"
    assert created["name"] == "Radarr"
    assert created["base_url"] == "http://radarr:7878"
    assert created["link_url"] == "http://radarr:7878"
    assert created["api_key_set"] is True
    assert created["password_set"] is False
    assert created["enabled"] is True
    assert created["state"] == "unknown"
    assert created["webhook_path"] == "/api/hooks/radarr"
    assert RADARR_KEY not in str(created)

    await _checked(app, created["id"])
    listed = (await client.get("/api/v1/connections")).json()
    assert [entry["state"] for entry in listed] == ["ok"]
    assert listed[0]["version"] == "6.0.4.10291"
    assert RADARR_KEY not in str(listed)
    one = (await client.get(f"/api/v1/connections/{created['id']}")).json()
    assert one == listed[0]


@pytest.mark.usefixtures("fake")
async def test_a_second_connection_of_a_kind_is_refused(client: httpx.AsyncClient) -> None:
    await _create(client)

    response = await client.post("/api/v1/connections", json=NEW_RADARR)

    assert response.status_code == 409
    assert response.json() == {"detail": "there is a radarr connection already"}


async def test_values_that_cannot_work_are_refused_without_echoing_them(
    client: httpx.AsyncClient,
) -> None:
    missing = await client.post(
        "/api/v1/connections", json={"kind": "sonarr", "base_url": "http://sonarr:8989"}
    )
    wrong = await client.post(
        "/api/v1/connections",
        json={"kind": "radarr", "base_url": "radarr:7878", "api_key": RADARR_KEY},
    )
    options = await client.post(
        "/api/v1/connections",
        json={"kind": "sabnzbd", "base_url": "http://sab", "api_key": "k", "options": {"x": 1}},
    )

    assert missing.status_code == 422
    assert missing.json()["detail"] == [
        {"type": "value_error", "loc": ["body", "api_key"], "msg": "an API key is needed"}
    ]
    assert wrong.status_code == 422
    assert RADARR_KEY not in wrong.text
    assert options.status_code == 422
    assert options.json()["detail"][0]["loc"] == ["body", "options", "x"]
    assert (await client.get("/api/v1/connections")).json() == []


async def test_an_unknown_connection_is_404(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/connections/7")).status_code == 404
    assert (await client.patch("/api/v1/connections/7", json={})).status_code == 404
    assert (await client.delete("/api/v1/connections/7")).status_code == 404


# -------------------------------------------------------------------- change and delete


@pytest.mark.usefixtures("fake")
async def test_changing_keeps_the_key_and_switching_off_stops_the_checks(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    created = await _create(client)

    renamed = (
        await client.patch(f"/api/v1/connections/{created['id']}", json={"name": "Filme"})
    ).json()
    off = (
        await client.patch(f"/api/v1/connections/{created['id']}", json={"enabled": False})
    ).json()

    assert renamed["name"] == "Filme"
    assert renamed["api_key_set"] is True
    assert off["enabled"] is False
    assert await get_connections(app.state.context).config(ServiceKind.RADARR) is None


async def test_a_change_of_the_key_is_checked_at_once(
    app: FastAPI, client: httpx.AsyncClient, fake: FakeRadarr
) -> None:
    created = await _create(client)
    await _checked(app, created["id"])
    assert await _state(app, created["id"]) is ConnectionState.OK
    fake.key = "the-new-key"

    changed = await client.patch(
        f"/api/v1/connections/{created['id']}", json={"api_key": "the-new-key"}
    )

    assert changed.status_code == 200
    assert "the-new-key" not in changed.text
    await _checked(app, created["id"])
    assert await _state(app, created["id"]) is ConnectionState.OK


@pytest.mark.usefixtures("fake")
async def test_deleting_a_connection(client: httpx.AsyncClient) -> None:
    created = await _create(client)

    response = await client.delete(f"/api/v1/connections/{created['id']}")

    assert response.status_code == 204
    assert (await client.get("/api/v1/connections")).json() == []
    events = (await client.get("/api/v1/events", params={"event_type": "connection."})).json()
    assert [event["event_type"] for event in events][:2] == [
        "connection.deleted",
        "connection.created",
    ]


# ----------------------------------------------------------------------------- testing


async def test_new_values_are_tried_before_saving(
    client: httpx.AsyncClient, fake: FakeRadarr
) -> None:
    good = (await client.post("/api/v1/connections/test", json=NEW_RADARR)).json()
    fake.key = "something else"
    refused = (await client.post("/api/v1/connections/test", json=NEW_RADARR)).json()

    assert good == {
        "ok": True,
        "version": "6.0.4.10291",
        "instance_name": "Radarr",
        "message": "",
        "auth_failed": False,
        "state": "ok",
    }
    assert refused["ok"] is False
    assert refused["state"] == "auth_failed"
    assert refused["message"] == "Radarr: access denied (HTTP 401)"
    assert (await client.get("/api/v1/connections")).json() == []


async def test_a_stored_connection_is_tested_with_its_key_and_changes_are_not_saved(
    app: FastAPI, client: httpx.AsyncClient, fake: FakeRadarr
) -> None:
    created = await _create(client)
    url = f"/api/v1/connections/{created['id']}/test"

    stored = (await client.post(url)).json()
    fake.up = False
    entered = {"base_url": "http://elsewhere:7878", "api_key": "another-key-0123456789"}
    other_address = (await client.post(url, json=entered)).json()

    assert stored["state"] == "ok"
    assert other_address["state"] == "down"
    assert other_address["message"] == "Radarr: not reachable"
    # Testing changes stores nothing: the connection still counts as working.
    assert await _state(app, created["id"]) is ConnectionState.OK
    assert (await client.get(f"/api/v1/connections/{created['id']}")).json()[
        "base_url"
    ] == "http://radarr:7878"


async def test_a_stored_key_does_not_go_to_another_server(
    client: httpx.AsyncClient, fake: FakeRadarr
) -> None:
    created = await _create(client)
    url = f"/api/v1/connections/{created['id']}"
    elsewhere = {"base_url": "http://elsewhere:7878"}

    tested = await client.post(f"{url}/test", json=elsewhere)
    saved = await client.patch(url, json=elsewhere)

    for refused in (tested, saved):
        assert refused.status_code == 422
        assert [error["loc"] for error in refused.json()["detail"]] == [["body", "api_key"]]
    assert (await client.get(url)).json()["base_url"] == "http://radarr:7878"
    # Another path on the same server is no other server.
    same = await client.patch(url, json={"base_url": "http://radarr:7878/radarr"})
    assert same.json()["base_url"] == "http://radarr:7878/radarr"


async def test_a_kind_without_adapter_is_reported_as_such(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from filmarr.integrations.registry import ADAPTER_MODULES

    monkeypatch.setitem(ADAPTER_MODULES, ServiceKind.BAZARR, "filmarr.integrations.not_there")

    kinds = (await client.get("/api/v1/connections/kinds")).json()
    result = (
        await client.post(
            "/api/v1/connections/test",
            json={"kind": "bazarr", "base_url": "http://bazarr:6767", "api_key": "b"},
        )
    ).json()

    assert [kind["adapter_available"] for kind in kinds if kind["kind"] == "bazarr"] == [False]
    assert result["state"] == "no_adapter"


# ------------------------------------------------------------------------------ webhooks


@pytest.mark.usefixtures("fake")
async def test_the_webhook_secret_is_shown_and_can_be_renewed(client: httpx.AsyncClient) -> None:
    created = await _create(client)
    url = f"/api/v1/connections/{created['id']}/webhook"

    shown = (await client.get(url)).json()
    renewed = (await client.post(f"{url}/renew")).json()

    assert shown["path"] == "/api/hooks/radarr"
    assert shown["authorization"] == f"Bearer {shown['password']}"
    assert shown["username"] == "filmarr"
    assert renewed["password"] != shown["password"]
    assert (await client.get(url)).json() == renewed


async def test_kinds_without_webhooks_have_no_webhook_secret(client: httpx.AsyncClient) -> None:
    created = (
        await client.post(
            "/api/v1/connections",
            json={"kind": "prowlarr", "base_url": "http://prowlarr:9696", "api_key": "p"},
        )
    ).json()

    assert created["webhook_path"] is None
    assert (await client.get(f"/api/v1/connections/{created['id']}/webhook")).status_code == 404


async def test_the_webhook_is_entered_in_radarr_at_the_address_of_filmarr(
    client: httpx.AsyncClient, fake: FakeRadarr
) -> None:
    created = await _create(client)
    url = f"/api/v1/connections/{created['id']}/webhook"
    secret = (await client.get(url)).json()["password"]

    by_request = (await client.post(f"{url}/install")).json()
    await client.patch("/api/v1/settings/general", json={"public_url": "https://filmarr.example"})
    by_settings = (await client.post(f"{url}/install", json={})).json()
    chosen = (await client.post(f"{url}/install", json={"address": "http://filmarr:8585/"})).json()

    assert by_request["url"] == "http://test/api/hooks/radarr"
    assert by_settings["url"] == "https://filmarr.example/api/hooks/radarr"
    assert chosen == {
        "ok": True,
        "message": "Radarr sends its webhooks to Filmarr now",
        "in_use": False,
        "url": "http://filmarr:8585/api/hooks/radarr",
    }
    # Each time the earlier entry is replaced.
    (entered,) = fake.notifications
    assert fake.field(entered, "url") == "http://filmarr:8585/api/hooks/radarr"
    assert fake.field(entered, "password") == secret
    events = (await client.get("/api/v1/events", params={"event_type": "action."})).json()
    assert [event["event_type"] for event in events] == ["action.webhook_installed"] * 3
    assert secret not in str(events)


async def test_radarr_may_call_filmarr_while_the_webhook_is_entered(
    app: FastAPI, client: httpx.AsyncClient, fake: FakeRadarr
) -> None:
    """Radarr tries the new webhook before it answers: that call reaches Filmarr while the
    request that enters it still waits, and both write to the database."""
    tried: list[int] = []

    async def radarr(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/v3/notification":
            fields = {
                field["name"]: field["value"] for field in json.loads(request.content)["fields"]
            }
            answer = await client.post(
                "/api/hooks/radarr",
                json={"eventType": "Test", "instanceName": "Radarr"},
                auth=(fields["username"], fields["password"]),
            )
            tried.append(answer.status_code)
        return fake(request)

    get_connections(app.state.context).use_transport(
        ServiceKind.RADARR, httpx.MockTransport(radarr)
    )
    created = await _create(client)

    result = (await client.post(f"/api/v1/connections/{created['id']}/webhook/install")).json()

    assert result["ok"] is True, result["message"]
    assert tried == [204]
    assert (await client.get(f"/api/v1/connections/{created['id']}")).json()["last_webhook_at"]


async def test_a_refused_webhook_is_reported_and_not_recorded(
    client: httpx.AsyncClient, fake: FakeRadarr
) -> None:
    fake.refuse_webhooks = "Unable to post to webhook: Connection refused"
    created = await _create(client)

    result = await client.post(
        f"/api/v1/connections/{created['id']}/webhook/install",
        json={"address": "http://nowhere:8585"},
    )

    assert result.status_code == 200
    assert result.json()["ok"] is False
    assert "Connection refused" in result.json()["message"]
    events = (await client.get("/api/v1/events", params={"event_type": "action."})).json()
    assert events == []


async def test_the_webhook_is_only_entered_where_filmarr_can(client: httpx.AsyncClient) -> None:
    jellyfin = (
        await client.post(
            "/api/v1/connections",
            json={"kind": "jellyfin", "base_url": "http://jellyfin:8096", "api_key": "j"},
        )
    ).json()
    kinds = {kind["kind"]: kind for kind in (await client.get("/api/v1/connections/kinds")).json()}

    response = await client.post(f"/api/v1/connections/{jellyfin['id']}/webhook/install")
    wrong_address = await client.post(
        f"/api/v1/connections/{jellyfin['id']}/webhook/install", json={"address": "filmarr:8585"}
    )

    assert response.status_code == 404
    assert wrong_address.status_code == 422
    assert [name for name, kind in kinds.items() if kind["installs_webhook"]] == [
        "seerr",
        "radarr",
        "sonarr",
    ]
