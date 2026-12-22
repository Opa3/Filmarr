"""Matrix: a message in one room, sent with the access token of an account in that room.

Client-Server API (https://spec.matrix.org/latest/client-server-api/):

- ``PUT /_matrix/client/v3/rooms/{roomId}/send/m.room.message/{txnId}`` sends. The server
  drops a repeated transaction ID, so a retry of the same message does not post it twice.
- ``GET /_matrix/client/v3/directory/room/{alias}`` turns ``#alias:server`` into a room ID.
"""

import html
import uuid
from types import TracebackType
from typing import Self
from urllib.parse import quote

import httpx

from filmarr.integrations.base import IntegrationResponseError
from filmarr.integrations.http import build_client, request, request_json
from filmarr.integrations.notify.base import Notification
from filmarr.logging import register_secret

SYSTEM = "Matrix"
_API = "/_matrix/client/v3"


class MatrixNotifier:
    name = SYSTEM

    def __init__(
        self,
        homeserver_url: str,
        room: str,
        access_token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        register_secret(access_token)
        self._room = room
        self._room_id: str | None = room if room.startswith("!") else None
        self._client = build_client(
            homeserver_url,
            headers={"Authorization": f"Bearer {access_token}"},
            transport=transport,
        )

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
        room_id = await self._resolve_room()
        formatted = f"<b>{html.escape(notification.title)}</b>"
        if notification.message:
            formatted += "<br>" + html.escape(notification.message).replace("\n", "<br>")
        if notification.link:
            link = html.escape(notification.link, quote=True)
            formatted += f'<br><a href="{link}">{link}</a>'
        txn = notification.key or uuid.uuid4().hex
        await request(
            self._client,
            "PUT",
            f"{_API}/rooms/{quote(room_id, safe='')}/send/m.room.message/{quote(txn, safe='')}",
            system=SYSTEM,
            json={
                "msgtype": "m.text",
                "body": notification.plain_text(),
                "format": "org.matrix.custom.html",
                "formatted_body": formatted,
            },
        )

    async def _resolve_room(self) -> str:
        if self._room_id is not None:
            return self._room_id
        if not self._room.startswith("#"):
            raise IntegrationResponseError(
                f"{SYSTEM}: the room must be a room ID (!…) or an alias (#…)"
            )
        answer = await request_json(
            self._client,
            "GET",
            f"{_API}/directory/room/{quote(self._room, safe='')}",
            system=SYSTEM,
        )
        room_id = answer.get("room_id") if isinstance(answer, dict) else None
        if not isinstance(room_id, str) or not room_id:
            raise IntegrationResponseError(f"{SYSTEM}: the room alias is unknown")
        self._room_id = room_id
        return room_id
