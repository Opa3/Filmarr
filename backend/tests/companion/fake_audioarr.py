"""A small stand-in for AudioARR's API, to be used with ``httpx.MockTransport``.

It answers like AudioARR 0.11: 401 without the right ``X-Api-Key``, ``/api/v1/system/status``
with the version, and whatever a test puts into ``routes`` (path → JSON or ``httpx.Response``).
"""

from dataclasses import dataclass, field
from typing import Any

import httpx

AUDIOARR_URL = "http://audioarr.test:8585"
AUDIOARR_PUBLIC_URL = "https://audiobooks.example.test"
AUDIOARR_KEY = "audioarr-key-0123456789abcdef"


@dataclass
class FakeAudioarr:
    version: str = "0.11.0"
    routes: dict[str, Any] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)
    down: bool = False
    """Raise a connection error for every request, like a stopped container."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        if request.headers.get("x-api-key") != AUDIOARR_KEY:
            return httpx.Response(401, json={"detail": "Not authenticated"})
        path = request.url.path
        if path == "/api/v1/system/status":
            return httpx.Response(
                200,
                json={
                    "version": self.version,
                    "db_revision": "0040",
                    "uptime_seconds": 60,
                    "ffmpeg_available": True,
                    "ffprobe_available": True,
                    "pending_restore": None,
                },
            )
        answer = self.routes.get(path)
        if answer is None:
            return httpx.Response(404, json={"detail": "Not Found"})
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json=answer)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)
