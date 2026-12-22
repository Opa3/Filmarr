"""Incoming webhooks: ``POST /api/hooks/<kind>``, the one place below ``/api`` that answers
without a login (``api.security.PUBLIC_API_PREFIXES``).

The sender proves itself with the secret of its connection in the header ``Authorization``
(``Bearer <secret>``, or HTTP Basic with the secret as password). Everything that is not
proven gets the same short refusal, so a caller learns nothing about which kinds are connected.
What a message says is read by the adapter and handed to the receivers
(``core/connections/hooks.py``).
"""

import json
import logging
from typing import Any

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse

from filmarr.api.deps import ContextDep
from filmarr.connections import get_connections
from filmarr.integrations.base import IntegrationError, ServiceKind

logger = logging.getLogger(__name__)

router = APIRouter(tags=["webhooks"])

MAX_BODY_BYTES = 1024 * 1024
"""A message of Sonarr about a whole season is a few kilobytes."""


class _TooLargeError(Exception):
    pass


def _refused() -> Response:
    return JSONResponse({"detail": "not allowed"}, status_code=status.HTTP_401_UNAUTHORIZED)


def _bad(detail: str, code: int = status.HTTP_400_BAD_REQUEST) -> Response:
    return JSONResponse({"detail": detail}, status_code=code)


async def _body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise _TooLargeError
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise _TooLargeError
    return bytes(body)


@router.post(
    "/{kind}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"description": "No such connection, or no or a wrong secret"},
        400: {"description": "The message is not JSON, or the adapter cannot read it"},
        413: {"description": "The message is larger than 1 MiB"},
    },
)
async def receive(kind: str, request: Request, context: ContextDep) -> Response:
    """A service tells Filmarr about a change (Radarr, Sonarr, Seerr, Jellyfin)."""
    try:
        service = ServiceKind(kind)
    except ValueError:
        return _refused()
    connections = get_connections(context)
    target = await connections.webhook_sender(service, request.headers.get("authorization"))
    if target is None:
        return _refused()
    try:
        body = await _body(request)
    except _TooLargeError:
        return _bad("message too large", status.HTTP_413_CONTENT_TOO_LARGE)
    try:
        payload: Any = json.loads(body)
    except ValueError:
        return _bad("the message is not JSON")
    if not isinstance(payload, dict):
        return _bad("the message is not a JSON object")
    try:
        await connections.receive_webhook(target, payload)
    except (ValueError, IntegrationError) as error:
        logger.warning("Could not read a webhook of %s: %s", target.config.name, error)
        return _bad("the message cannot be read")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
