"""Headers that tell the browser what a page of Filmarr may do.

A second hurdle: scripts run only from Filmarr itself, no other site shows Filmarr inside a
frame, nothing from the API stays in a cache, and other sites do not learn the address of a page.
"""

import base64
import hashlib
import re
from collections.abc import Iterable
from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from filmarr.api.security import is_api_path

NO_FRAMES = "frame-ancestors 'none'"
SECURITY_HEADERS = {
    # Never guess a content type: a file is what the server says it is.
    "X-Content-Type-Options": "nosniff",
    # Filmarr is not meant to be embedded in another site (clickjacking).
    "X-Frame-Options": "DENY",
    # Addresses of Filmarr's pages stay with Filmarr.
    "Referrer-Policy": "same-origin",
}
"""Sent with every answer, unless the route set the header itself."""

_INLINE_SCRIPT = re.compile(
    rb"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE
)


def inline_script_hashes(page: Path) -> list[str]:
    """``'sha256-…'`` for every script written into ``page``, as the policy names them."""
    try:
        html = page.read_bytes()
    except OSError:
        return []
    return [
        f"'sha256-{base64.b64encode(hashlib.sha256(script).digest()).decode()}'"
        for script in _INLINE_SCRIPT.findall(html)
    ]


def content_policy(script_hashes: Iterable[str]) -> str:
    """What the web UI needs: posters may come from other servers, inline styles from Svelte;
    everything else is Filmarr's own."""
    return "; ".join(
        (
            "default-src 'self'",
            " ".join(("script-src 'self'", *script_hashes)),
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob: https: http:",
            "font-src 'self' data:",  # the build writes small fonts into the style sheet
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            NO_FRAMES,
        )
    )


class SecurityHeadersMiddleware:
    """Adds the headers to every answer, and keeps answers of the API out of caches."""

    def __init__(self, app: ASGIApp, *, page: Path) -> None:
        self.app = app
        self._policy = content_policy(inline_script_hashes(page))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        api = is_api_path(scope["path"])

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                # The page with the API documentation loads its scripts from a CDN, each with
                # a fixed hash (api/docs.py).
                headers.setdefault("Content-Security-Policy", NO_FRAMES if api else self._policy)
                if api:
                    # Answers of the API depend on who asks and change all the time.
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)
