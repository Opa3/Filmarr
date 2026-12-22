"""A Radarr that answers the status check and keeps webhooks, and the pieces the tests of
connections share."""

import json
from typing import Any

import httpx
from cryptography.fernet import Fernet
from pydantic import SecretStr

from filmarr.core.connections.store import ConnectionDraft
from filmarr.core.crypto import SecretCipher
from filmarr.integrations.base import ServiceKind

RADARR_KEY = "radarr-key-of-the-connection-tests"


def cipher() -> SecretCipher:
    return SecretCipher(Fernet.generate_key())


def radarr_draft(**changes: Any) -> ConnectionDraft:
    values: dict[str, Any] = {
        "kind": ServiceKind.RADARR,
        "base_url": "http://radarr:7878/",
        "api_key": SecretStr(RADARR_KEY),
    }
    values.update(changes)
    return ConnectionDraft(**values)


class FakeRadarr:
    """Answers ``/api/v3/system/status`` like Radarr and keeps its notifications (webhooks).
    ``up``, ``key`` and ``refuse_webhooks`` change its mood."""

    def __init__(self, *, version: str = "6.0.4.10291", key: str = RADARR_KEY) -> None:
        self.version = version
        self.key = key
        self.up = True
        self.calls = 0
        self.notifications: list[dict[str, Any]] = []
        self.saved_unseen: list[bool] = []
        """Per new notification: whether Radarr was told to skip its test call."""
        self.refuse_webhooks: str | None = None
        """What Radarr says when its test call to a new webhook fails."""
        self._next_id = 1

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if not self.up:
            raise httpx.ConnectError("refused", request=request)
        if request.headers.get("X-Api-Key") != self.key:
            return httpx.Response(401, json={"error": "Unauthorized"})
        if request.url.path == "/api/v3/system/status":
            return httpx.Response(
                200,
                content=json.dumps(
                    {"appName": "Radarr", "instanceName": "Radarr", "version": self.version}
                ),
            )
        if request.url.path.startswith("/api/v3/notification"):
            return self._notification(request)
        return httpx.Response(404)

    def webhook(self, name: str, url: str) -> dict[str, Any]:
        """Enter a webhook as if someone did it in Radarr."""
        entry = {
            "id": self._next_id,
            "name": name,
            "implementation": "Webhook",
            "fields": [{"name": "url", "value": url}, {"name": "method", "value": 1}],
        }
        self._next_id += 1
        self.notifications.append(entry)
        return entry

    def field(self, entry: dict[str, Any], name: str) -> Any:
        return next(field["value"] for field in entry["fields"] if field["name"] == name)

    def _notification(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=self.notifications)
        if request.method == "DELETE":
            entry_id = int(request.url.path.rsplit("/", 1)[1])
            self.notifications = [item for item in self.notifications if item["id"] != entry_id]
            return httpx.Response(200)
        body = json.loads(request.content)
        unseen = request.url.params.get("forceSave") == "true"
        self.saved_unseen.append(unseen)
        if self.refuse_webhooks and not unseen:
            return httpx.Response(
                400, json=[{"propertyName": "Url", "errorMessage": self.refuse_webhooks}]
            )
        if any(item["name"].casefold() == body["name"].casefold() for item in self.notifications):
            return httpx.Response(
                400, json=[{"propertyName": "Name", "errorMessage": "Should be unique"}]
            )
        entry = {**body, "id": self._next_id}
        self._next_id += 1
        self.notifications.append(entry)
        return httpx.Response(201, json=entry)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)
