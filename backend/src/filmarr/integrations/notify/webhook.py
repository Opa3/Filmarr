"""Webhook: the message as JSON to an address, in Filmarr's own shape or for Discord.

The address is treated as a secret: Discord puts the token of a webhook into its path.
"""

from types import TracebackType
from typing import Any, Self

import httpx

from filmarr.integrations.http import build_client, request
from filmarr.integrations.notify.base import Notification
from filmarr.logging import register_secret

SYSTEM = "Webhook"
SOURCE = "filmarr"
DISCORD_LIMIT = 2000
"""Characters Discord accepts in ``content``."""
_NO_MASKED_LINKS = str.maketrans({"\\": "\\\\", "[": "\\[", "]": "\\]"})
"""Titles, report texts and release names are other people's words: without this,
``[words](address)`` in one would show as a link that hides where it goes. The backslash too,
or one in front would undo the escape."""


def payload(notification: Notification, *, discord: bool) -> dict[str, Any]:
    """The JSON body for one message."""
    if discord:
        text = f"**{notification.title.translate(_NO_MASKED_LINKS)}**"
        if notification.message:
            text += f"\n{notification.message.translate(_NO_MASKED_LINKS)}"
        if notification.link:
            text += f"\n{notification.link}"
        if len(text) > DISCORD_LIMIT:
            text = text[: DISCORD_LIMIT - 1] + "…"
        # No mention pings anyone, whatever a title or a report says.
        return {"content": text, "username": "Filmarr", "allowed_mentions": {"parse": []}}
    return {
        "source": SOURCE,
        "event": notification.event_type,
        "group": notification.group.value,
        "title": notification.title,
        "message": notification.message,
        "link": notification.link,
    }


class WebhookNotifier:
    name = SYSTEM

    def __init__(
        self, url: str, *, discord: bool = False, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        register_secret(url)
        self._url = url
        self._discord = discord
        self._client = build_client("", transport=transport)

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
        await request(
            self._client,
            "POST",
            self._url,
            system=SYSTEM,
            json=payload(notification, discord=self._discord),
        )
