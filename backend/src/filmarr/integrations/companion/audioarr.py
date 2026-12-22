"""AudioARR, the sister app for audiobooks. Filmarr only reads from it, with AudioARR's API key.

- Every request carries the key in ``X-Api-Key``. AudioARR answers 401 without a valid key.
- ``GET /api/v1/system/status`` answers ``{"version", "db_revision", "uptime_seconds", ...}`` to
  an admin or the API key: the connection test.
- Redirects are not followed (``integrations/http.request``): a 3xx means the address leads to
  a login page or a proxy in front of AudioARR, not to its API.

Errors are ``IntegrationError`` subclasses: ``IntegrationUnavailableError`` (not reachable,
timeout, 5xx), ``IntegrationAuthError`` (401/403) and ``IntegrationResponseError`` (anything
else). A part of Filmarr that only adds something to a page lets them pass and shows nothing.
"""

from collections.abc import Mapping
from types import TracebackType
from typing import Any, Self

import httpx
from pydantic import BaseModel

from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
)
from filmarr.integrations.http import DEFAULT_TIMEOUT, build_client, request
from filmarr.logging import register_secret

SYSTEM = "AudioARR"
API_KEY_HEADER = "X-Api-Key"
STATUS_PATH = "/api/v1/system/status"
SETTINGS_PATH = "/api/v1/companion/settings"
TASTE_PATH = "/api/v1/companion/taste"


class AudioarrStatus(BaseModel):
    """Answer of the connection test, in the words of a person."""

    ok: bool
    message: str
    version: str | None = None
    auth_failed: bool = False
    """AudioARR refused the key (or the address leads to something that does), as opposed to
    "not reachable"."""


class AudioarrClient:
    """One AudioARR instance. Close it after use (``async with``)."""

    name = SYSTEM

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        link_url: str | None = None,
        timeout: httpx.Timeout | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        register_secret(api_key)
        self.link_url = (link_url or base_url).rstrip("/")
        """Base of links into AudioARR that a person clicks: the public address if there is
        one."""
        self._client = build_client(
            base_url,
            headers={"Accept": "application/json", API_KEY_HEADER: api_key},
            timeout=timeout or DEFAULT_TIMEOUT,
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

    def link(self, path: str) -> str:
        """A link into AudioARR for the browser, ``path`` like ``/app/books/B0ABC``."""
        return f"{self.link_url}/{path.lstrip('/')}"

    async def status(self) -> AudioarrStatus:
        """Address and API key: AudioARR's status answers only to a valid key. Never raises."""
        try:
            answer = await self.get_json(STATUS_PATH)
        except IntegrationError as exc:
            return AudioarrStatus(
                ok=False, message=str(exc), auth_failed=isinstance(exc, IntegrationAuthError)
            )
        version = answer.get("version") if isinstance(answer, dict) else None
        if not isinstance(version, str):
            return AudioarrStatus(
                ok=False, message=f"{SYSTEM}: the address answers, but not like AudioARR"
            )
        return AudioarrStatus(ok=True, message=f"AudioARR {version}", version=version)

    async def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        """``GET`` a path of AudioARR's API (``/api/v1/...``) and return the JSON answer."""
        response = await self._get(path, params)
        try:
            return response.json()
        except ValueError as exc:
            raise IntegrationResponseError(f"{SYSTEM}: response is not valid JSON") from exc

    async def shared_settings(self, group: str) -> Any:
        """What AudioARR hands out for ``group`` (``docs/einstellungen-teilen.md``). AudioARR
        answers 409 while its switch for sharing is off and 403 to anything but the API key."""
        return await self.get_json(f"{SETTINGS_PATH}/{group}")

    async def taste(self, login: str, *, limit: int = 40) -> Any:
        """The audiobooks the person with this login listened to, as AudioARR hands them out
        (``docs/vorschlaege-gemeinsam.md``). A login AudioARR does not know is no error: the
        answer says ``person: "unknown"``."""
        return await self.get_json(TASTE_PATH, {"login": login, "limit": limit})

    async def get_bytes(
        self, path: str, params: Mapping[str, Any] | None = None
    ) -> tuple[bytes, str]:
        """``GET`` a path that answers with a file (a cover): the bytes and their type."""
        response = await self._get(path, params)
        return response.content, response.headers.get("content-type", "application/octet-stream")

    async def _get(self, path: str, params: Mapping[str, Any] | None) -> httpx.Response:
        if not path.startswith("/api/"):
            raise ValueError(f"not a path of AudioARR's API: {path!r}")
        return await request(self._client, "GET", path, system=SYSTEM, params=dict(params or {}))
