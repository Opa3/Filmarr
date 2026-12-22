"""``POST /api/hooks/<kind>``: webhooks of the services, without a login but with a secret."""

import base64
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.connections import get_connections
from filmarr.core.connections.hooks import IncomingWebhook
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import WebhookEvent, WebhookEventKind
from filmarr.integrations.mediaserver.base import MediaEventKind, MediaServerEvent
from tests.connections.support import RADARR_KEY, FakeRadarr

FIXTURES = Path(__file__).parent / "integrations"
RADARR_WEBHOOKS: dict[str, Any] = json.loads(
    (FIXTURES / "managers" / "fixtures" / "radarr" / "webhooks.json").read_text()
)
JELLYFIN_ADDED: dict[str, Any] = json.loads(
    (FIXTURES / "mediaserver" / "fixtures" / "webhook_item_added_movie.json").read_text()
)
REFUSED = {"detail": "not allowed"}


@pytest.fixture
def heard(app: FastAPI) -> list[IncomingWebhook]:
    messages: list[IncomingWebhook] = []

    async def receiver(message: IncomingWebhook) -> None:
        messages.append(message)

    connections = get_connections(app.state.context)
    connections.use_transport(ServiceKind.RADARR, FakeRadarr().transport)
    connections.webhooks.subscribe(receiver)
    return messages


async def _connect(client: httpx.AsyncClient, kind: str, **extra: Any) -> tuple[int, str]:
    """Create a connection, return its ID and its webhook secret."""
    created = await client.post(
        "/api/v1/connections",
        json={"kind": kind, "base_url": f"http://{kind}", "api_key": RADARR_KEY, **extra},
    )
    assert created.status_code == 201, created.text
    connection_id: int = created.json()["id"]
    webhook = (await client.get(f"/api/v1/connections/{connection_id}/webhook")).json()
    secret: str = webhook["password"]
    return connection_id, secret


def _bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


async def test_radarr_tells_filmarr_about_a_grab(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, heard: list[IncomingWebhook]
) -> None:
    connection_id, secret = await _connect(client, "radarr")

    response = await anonymous_client.post(
        "/api/hooks/radarr", json=RADARR_WEBHOOKS["grab"], headers=_bearer(secret)
    )

    assert response.status_code == 204
    assert len(heard) == 1
    assert heard[0].connection_id == connection_id
    assert heard[0].kind is ServiceKind.RADARR
    assert isinstance(heard[0].event, WebhookEvent)
    assert heard[0].event.kind is WebhookEventKind.GRAB
    listed = (await client.get(f"/api/v1/connections/{connection_id}")).json()
    assert listed["last_webhook_at"] is not None


async def test_radarr_may_send_the_secret_as_basic_password(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, heard: list[IncomingWebhook]
) -> None:
    _id, secret = await _connect(client, "radarr")
    basic = base64.b64encode(f"filmarr:{secret}".encode()).decode()

    response = await anonymous_client.post(
        "/api/hooks/radarr",
        json=RADARR_WEBHOOKS["test"],
        headers={"Authorization": f"Basic {basic}"},
    )

    assert response.status_code == 204
    assert [message.event.kind for message in heard] == [WebhookEventKind.TEST]


async def test_jellyfin_tells_filmarr_about_a_new_film(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, heard: list[IncomingWebhook]
) -> None:
    _id, secret = await _connect(client, "jellyfin")

    response = await anonymous_client.post(
        "/api/hooks/jellyfin", content=json.dumps(JELLYFIN_ADDED), headers=_bearer(secret)
    )
    ignored = await anonymous_client.post(
        "/api/hooks/jellyfin",
        json={"NotificationType": "SomethingElse", "ItemType": "Movie"},
        headers=_bearer(secret),
    )

    assert (response.status_code, ignored.status_code) == (204, 204)
    assert len(heard) == 1
    assert isinstance(heard[0].event, MediaServerEvent)
    assert heard[0].event.kind is MediaEventKind.ITEM_ADDED


@pytest.mark.usefixtures("heard")
async def test_every_refusal_looks_the_same(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    _id, secret = await _connect(client, "radarr")
    prowlarr = await client.post(
        "/api/v1/connections",
        json={"kind": "prowlarr", "base_url": "http://prowlarr", "api_key": "p"},
    )
    assert prowlarr.status_code == 201

    calls = {
        "no secret": ("radarr", {}),
        "wrong secret": ("radarr", _bearer("wrong")),
        "secret in a header of its own": ("radarr", {"X-Api-Key": secret}),
        "secret of another kind": ("sonarr", _bearer(secret)),
        "kind without connection": ("seerr", _bearer(secret)),
        "kind without webhooks": ("prowlarr", _bearer(secret)),
        "unknown kind": ("lidarr", _bearer(secret)),
    }
    answers = {
        name: await anonymous_client.post(f"/api/hooks/{kind}", json={}, headers=headers)
        for name, (kind, headers) in calls.items()
    }

    assert {name: answer.status_code for name, answer in answers.items()} == dict.fromkeys(
        calls, 401
    )
    assert all(answer.json() == REFUSED for answer in answers.values())


async def test_the_secret_in_the_address_does_not_count(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    _id, secret = await _connect(client, "radarr")

    response = await anonymous_client.post(f"/api/hooks/radarr?secret={secret}", json={})

    assert response.status_code == 401


@pytest.mark.usefixtures("heard")
async def test_messages_that_are_too_large_or_unreadable_are_refused(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    _id, secret = await _connect(client, "radarr")
    headers = _bearer(secret)

    too_large = await anonymous_client.post(
        "/api/hooks/radarr", content=b"x" * (1024 * 1024 + 1), headers=headers
    )
    not_json = await anonymous_client.post("/api/hooks/radarr", content=b"{", headers=headers)
    not_an_object = await anonymous_client.post("/api/hooks/radarr", json=[1], headers=headers)

    assert too_large.status_code == 413
    assert (not_json.status_code, not_json.json()) == (400, {"detail": "the message is not JSON"})
    assert not_an_object.status_code == 400


async def test_a_message_seerr_did_not_make_with_filmarrs_template_is_refused(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, heard: list[IncomingWebhook]
) -> None:
    _id, secret = await _connect(client, "seerr")

    response = await anonymous_client.post(
        "/api/hooks/seerr", json={"notification_type": "MEDIA_PENDING"}, headers=_bearer(secret)
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "the message cannot be read"}
    assert heard == []


async def test_a_renewed_secret_replaces_the_old_one_at_once(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, heard: list[IncomingWebhook]
) -> None:
    connection_id, old = await _connect(client, "radarr")
    new = (await client.post(f"/api/v1/connections/{connection_id}/webhook/renew")).json()

    refused = await anonymous_client.post(
        "/api/hooks/radarr", json=RADARR_WEBHOOKS["test"], headers=_bearer(old)
    )
    taken = await anonymous_client.post(
        "/api/hooks/radarr", json=RADARR_WEBHOOKS["test"], headers=_bearer(new["password"])
    )

    assert (refused.status_code, taken.status_code) == (401, 204)
    assert len(heard) == 1
