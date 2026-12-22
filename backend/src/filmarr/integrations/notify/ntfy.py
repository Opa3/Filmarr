"""ntfy (https://docs.ntfy.sh/publish/): the message is published as JSON to the root URL.

JSON instead of headers, because titles with umlauts do not fit into HTTP headers. An access
token for a protected topic goes into ``Authorization: Bearer``.
"""

from types import TracebackType
from typing import Any, Self

import httpx

from filmarr.integrations.http import build_client, request
from filmarr.integrations.notify.base import Group, Notification
from filmarr.logging import register_secret

SYSTEM = "ntfy"
PRIORITY = {
    Group.AVAILABLE: 3,
    Group.APPROVAL: 4,
    Group.ATTENTION: 4,
    Group.SERVICE: 4,
    Group.ERROR: 4,
    Group.ACTIVITY: 2,
    Group.SUMMARY: 3,
    Group.TEST: 3,
}
"""ntfy's 1 (min) to 5 (max); 3 is the default."""
TAGS = {
    Group.AVAILABLE: ["clapper"],
    Group.APPROVAL: ["raising_hand"],
    Group.ATTENTION: ["warning"],
    Group.SERVICE: ["electric_plug"],
    Group.ERROR: ["x"],
    Group.ACTIVITY: ["information_source"],
    Group.SUMMARY: ["calendar"],
    Group.TEST: ["white_check_mark"],
}
"""Shown as emoji in front of the title."""


class NtfyNotifier:
    name = SYSTEM

    def __init__(
        self,
        base_url: str,
        topic: str,
        *,
        token: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._topic = topic
        headers: dict[str, str] = {}
        if token:
            register_secret(token)
            headers["Authorization"] = f"Bearer {token}"
        self._client = build_client(base_url, headers=headers, transport=transport)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def send(self, notification: Notification) -> None:
        body: dict[str, Any] = {
            "topic": self._topic,
            "title": notification.title,
            "message": notification.message or notification.title,
            "priority": PRIORITY[notification.group],
            "tags": TAGS[notification.group],
        }
        if notification.link:
            body["click"] = notification.link
        await request(self._client, "POST", "/", system=SYSTEM, json=body)
