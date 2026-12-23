"""The tools for a chat agent at ``/mcp`` (api/mcp.py), spoken to with the official client."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import httpx2
import pytest
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from filmarr.connections import get_connections
from filmarr.core.hermes.access import create_token
from filmarr.db.models.events import Event
from filmarr.integrations.base import ServiceKind
from tests.hermes.support import ACCOUNT, created, request, store_connection
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture

URL = "http://filmarr.test/mcp"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
ACCEPT = {"Accept": "application/json, text/event-stream"}


@pytest.fixture
async def seerr(app: FastAPI) -> FakeSeerr:
    """Seerr connected the way Filmarr really reaches it: a stored connection."""
    fake = FakeSeerr()
    context = app.state.context
    await store_connection(context.session_factory, context.cipher, ServiceKind.SEERR)
    get_connections(context).use_transport(ServiceKind.SEERR, fake.transport())
    return fake


@pytest.fixture
async def token(app: FastAPI) -> str:
    await app.state.settings_store.update("hermes", {"enabled": True, "seerr_user_id": ACCOUNT})
    return await create_token(app.state.settings_store)


@pytest.fixture
async def agent(app: FastAPI, token: str) -> AsyncIterator[httpx2.AsyncClient]:
    """HTTP as the agent speaks it: with its token."""
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app),
        base_url="http://filmarr.test",
        headers={"Authorization": f"Bearer {token}"},
    ) as http:
        yield http


def _client(http: httpx2.AsyncClient, mode: Any) -> Client:
    return Client(
        streamable_http_client(URL, http_client=http, terminate_on_close=False), mode=mode
    )


async def test_the_address_does_not_exist_while_switched_off(
    app: FastAPI, anonymous_client: httpx.AsyncClient
) -> None:
    token = await create_token(app.state.settings_store)

    response = await anonymous_client.post(
        "/mcp", json=INITIALIZE, headers={**ACCEPT, "Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic abc"}, {"X-Api-Key": "x"}],
)
async def test_without_the_token_nothing_is_served(
    token: str, anonymous_client: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    response = await anonymous_client.post("/mcp", json=INITIALIZE, headers={**ACCEPT, **headers})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_the_api_key_of_the_admins_is_no_token(token: str, client: httpx.AsyncClient) -> None:
    key = client.headers["X-Api-Key"]

    response = await client.post(
        "/mcp", json=INITIALIZE, headers={**ACCEPT, "Authorization": f"Bearer {key}"}
    )

    assert response.status_code == 401


async def test_the_token_opens_nothing_below_api(
    token: str, anonymous_client: httpx.AsyncClient
) -> None:
    response = await anonymous_client.get(
        "/api/v1/settings", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


async def test_a_new_token_replaces_the_old_one(
    app: FastAPI, token: str, anonymous_client: httpx.AsyncClient
) -> None:
    fresh = await create_token(app.state.settings_store)

    old = await anonymous_client.post(
        "/mcp", json=INITIALIZE, headers={**ACCEPT, "Authorization": f"Bearer {token}"}
    )
    new = await anonymous_client.post(
        "/mcp", json=INITIALIZE, headers={**ACCEPT, "Authorization": f"Bearer {fresh}"}
    )

    assert (old.status_code, new.status_code) == (401, 200)


@pytest.mark.parametrize("method", ["GET", "DELETE"])
async def test_only_post_is_served(agent: httpx2.AsyncClient, method: str) -> None:
    # No stream that stays open: a GET would otherwise wait for messages that never come.
    response = await agent.request(method, "/mcp", headers=ACCEPT)

    assert response.status_code == 405
    assert response.headers["Allow"] == "POST"


async def test_initialize_answers_as_json_and_names_the_server(agent: httpx2.AsyncClient) -> None:
    response = await agent.post("/mcp", json=INITIALIZE, headers=ACCEPT)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    result = response.json()["result"]
    assert result["serverInfo"]["name"] == "Filmarr"
    assert "search_media" in result["instructions"]
    assert "AudioARR" in result["instructions"]
    assert "tools" in result["capabilities"]


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_an_agent_lists_the_tools_searches_and_requests_a_film(
    app: FastAPI, agent: httpx2.AsyncClient, seerr: FakeSeerr, mode: str
) -> None:
    seerr.on("GET", "/search", fixture("search"))
    seerr.on("GET", "/movie/841", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    seerr.on("GET", "/request/45", request("request_movie", 45, by=ACCOUNT, status=2))

    async with _client(agent, mode) as client:
        listed = await client.list_tools()
        tools = {tool.name: tool for tool in listed.tools}
        assert list(tools) == [
            "search_media",
            "request_media",
            "cancel_request",
            "service_status",
            "list_requests",
            "get_status",
            "queue",
            "whats_new",
            "whats_coming",
            "search_subtitles",
        ]
        assert tools["request_media"].input_schema["properties"]["tmdb_id"]
        search = tools["search_media"].annotations
        assert search is not None and search.read_only_hint is True
        asking = tools["request_media"].annotations
        assert asking is not None and asking.read_only_hint is False

        found = await client.call_tool("search_media", {"query": "Wüstenplanet"})
        assert found.is_error is not True
        assert found.structured_content is not None
        hit = found.structured_content["results"][2]
        assert (hit["tmdb_id"], hit["state"]) == (841, "not_requested")

        asked = await client.call_tool(
            "request_media", {"kind": hit["kind"], "tmdb_id": hit["tmdb_id"]}
        )
        assert asked.is_error is not True
        assert asked.structured_content is not None
        assert asked.structured_content["result"] == "requested"
        assert asked.structured_content["request"]["request_id"] == 45

    assert seerr.called("POST", "/request")[0].body["userId"] == ACCOUNT
    async with app.state.session_factory() as session:
        actors = list(
            await session.scalars(select(Event.actor).where(Event.event_type.startswith("action.")))
        )
    assert actors == ["hermes"]


async def test_what_a_tool_cannot_do_comes_back_as_an_error_to_pass_on(
    agent: httpx2.AsyncClient,
) -> None:
    async with _client(agent, "auto") as client:
        no_seerr = await client.call_tool("search_media", {"query": "Dune"})
        wrong = await client.call_tool("request_media", {})

    assert no_seerr.is_error is True
    assert "Seerr ist in Filmarr nicht verbunden" in no_seerr.content[0].text  # type: ignore[union-attr]
    assert wrong.is_error is True
    assert "Invalid arguments" in wrong.content[0].text  # type: ignore[union-attr]


async def test_a_tool_that_breaks_says_so_without_details(
    app: FastAPI, agent: httpx2.AsyncClient, seerr: FakeSeerr, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("secret detail")

    seerr.on("GET", "/search", broken)

    async with _client(agent, "auto") as client:
        answer = await client.call_tool("search_media", {"query": "Dune"})

    assert answer.is_error is True
    text = answer.content[0].text  # type: ignore[union-attr]
    assert "Filmarr failed while doing this" in text
    assert "secret detail" not in text


async def test_the_tools_for_interventions_come_only_with_their_switches(
    app: FastAPI, agent: httpx2.AsyncClient
) -> None:
    store = app.state.settings_store
    async with _client(agent, "auto") as client:
        before = [tool.name for tool in (await client.list_tools()).tools]
        await store.update("hermes", {"decisions": True})
        with_decisions = {tool.name: tool for tool in (await client.list_tools()).tools}
        await store.update("hermes", {"deletions": True})
        with_deleting = [tool.name for tool in (await client.list_tools()).tools]
        listed = await client.call_tool("list_decisions", {})
        await store.update("hermes", {"decisions": False, "deletions": False})
        refused = await client.call_tool("list_decisions", {})

    assert "list_decisions" not in before
    assert list(with_decisions)[10:] == [
        "list_decisions",
        "get_decision",
        "decide_request",
        "find_releases",
        "grab_release",
        "manual_import",
        "retry",
        "remove_download",
        "scan_library",
        "answer_report",
        "resolve_report",
        "put_off_decision",
        "pause_downloads",
        "resume_downloads",
    ]
    removing = with_decisions["remove_download"].annotations
    assert removing is not None and removing.destructive_hint is True
    listing = with_decisions["list_decisions"].annotations
    assert listing is not None and listing.destructive_hint is False
    assert with_deleting[-1] == "delete_title"
    assert listed.is_error is not True
    assert listed.structured_content is not None
    assert listed.structured_content["text"] == "Gerade wartet nichts auf eine Entscheidung."
    assert refused.is_error is True


async def test_with_people_told_apart_every_tool_takes_the_sender(
    app: FastAPI, agent: httpx2.AsyncClient
) -> None:
    await app.state.settings_store.update("hermes", {"people": True})

    async with _client(agent, "auto") as client:
        listed = (await client.list_tools()).tools
        unknown = await client.call_tool("service_status", {"person": "@fremd:example.org"})

    assert all(tool.input_schema["required"][0] == "person" for tool in listed)
    assert unknown.is_error is True
    assert "keiner Person zugeordnet" in unknown.content[0].text  # type: ignore[union-attr]
