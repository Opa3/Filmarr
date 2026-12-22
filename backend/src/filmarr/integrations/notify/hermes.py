"""Webhook of a chat agent (Hermes Agent): Filmarr reports what became of a title.

The agent's webhook platform accepts a route only with a signature. Filmarr signs the way
Hermes calls "generic V2": the header ``X-Webhook-Timestamp`` carries the Unix time in seconds,
``X-Webhook-Signature-V2`` the HMAC-SHA256 (hex) of ``<timestamp>.<body>`` under the secret of
the route. Hermes accepts a timestamp within five minutes of its own clock. ``X-Request-ID``
stays the same when a report is sent again, so the agent drops the repeat.
"""

import hashlib
import hmac
import json
import time
from collections.abc import Callable, Mapping
from types import TracebackType
from typing import Any, Self

import httpx

from filmarr.integrations.http import build_client, request
from filmarr.logging import register_secret

SYSTEM = "Hermes"
TIMESTAMP_HEADER = "X-Webhook-Timestamp"
SIGNATURE_HEADER = "X-Webhook-Signature-V2"
DELIVERY_HEADER = "X-Request-ID"


def sign(secret: str, timestamp: str, body: bytes) -> str:
    """Hex HMAC-SHA256 of ``<timestamp>.<body>``."""
    message = timestamp.encode("ascii") + b"." + body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


class HermesWebhook:
    name = SYSTEM

    def __init__(
        self,
        url: str,
        secret: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        register_secret(secret)
        self._url = url
        self._secret = secret
        self._clock = clock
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

    async def post(self, payload: Mapping[str, Any], *, delivery_id: str | None = None) -> None:
        """Send ``payload`` signed. Raises ``IntegrationError`` when the agent refuses it (an
        unknown route or a wrong signature answers 404, as Hermes does)."""
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        timestamp = str(int(self._clock()))
        headers = {
            "Content-Type": "application/json",
            TIMESTAMP_HEADER: timestamp,
            SIGNATURE_HEADER: sign(self._secret, timestamp, body),
        }
        if delivery_id:
            headers[DELIVERY_HEADER] = delivery_id
        await request(self._client, "POST", self._url, system=SYSTEM, content=body, headers=headers)
