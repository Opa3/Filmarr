"""A ceiling for the size of request bodies.

A JSON body is read into memory as a whole before anything looks at it, so without a ceiling
anyone who reaches the login page could fill the memory of the server with one request. The
upload of a backup writes to disk and checks its own, far higher limit
(``api/backup_upload.py``).
"""

from fastapi import HTTPException, status
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY_BYTES = 1024 * 1024
"""What every other request may bring: far above anything the web UI or a service sends."""

OWN_LIMIT_PATHS = frozenset({"/api/v1/system/backups/upload"})
"""Behind the login, and checked while they are written to disk."""

_TOO_LARGE = "Die Anfrage ist größer als 1 MB"


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in OWN_LIMIT_PATHS:
            await self.app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > self._max_bytes:
            response = JSONResponse(
                {"detail": _TOO_LARGE}, status_code=status.HTTP_413_CONTENT_TOO_LARGE
            )
            await response(scope, receive, send)
            return
        received = 0

        async def limited() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self._max_bytes:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, _TOO_LARGE)
            return message

        await self.app(scope, limited, send)
