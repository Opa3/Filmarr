"""A Radarr or Sonarr for the tests: answers from the fixtures and remembers every call."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

import httpx
from pydantic import SecretStr

from filmarr.integrations.base import ConnectionConfig, ServiceKind

FIXTURES = Path(__file__).parent / "fixtures"
API_KEYS = {
    ServiceKind.RADARR: "radarr-api-key-0123456789",
    ServiceKind.SONARR: "sonarr-api-key-0123456789",
}
# Radarr sits behind a URL base, Sonarr at the root: both ways of installing them.
ADDRESSES = {
    ServiceKind.RADARR: "http://radarr:7878/radarr/",
    ServiceKind.SONARR: "http://sonarr:8989",
}
NAMES = {ServiceKind.RADARR: "Radarr 4K", ServiceKind.SONARR: "Sonarr"}

# Download ids of the fixtures: info hashes of qBittorrent and nzo ids of SABnzbd.
HASH_A = "A1B2C3D4E5F60718293A4B5C6D7E8F9012345678"
HASH_B = "B2C3D4E5F60718293A4B5C6D7E8F901234567890"
HASH_UNKNOWN = "0F1E2D3C4B5A69788796A5B4C3D2E1F001234567"
NZO_A = "SABnzbd_nzo_x7k2m9qa"
NZO_B = "SABnzbd_nzo_p3r8t1wz"

type Handler = Callable[[httpx.Request], httpx.Response]


def utc(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
    second: int = 0,
    microsecond: int = 0,
) -> datetime:
    return datetime(year, month, day, hour, minute, second, microsecond, tzinfo=UTC)


def fixture(kind: ServiceKind, name: str) -> Any:
    """An answer of the service, stored as ``fixtures/<kind>/<name>.json``."""
    return json.loads((FIXTURES / kind.value / f"{name}.json").read_text(encoding="utf-8"))


def connection(kind: ServiceKind, **values: object) -> ConnectionConfig:
    defaults: dict[str, object] = {
        "id": 1,
        "kind": kind,
        "name": NAMES[kind],
        "base_url": ADDRESSES[kind],
        "api_key": SecretStr(API_KEYS[kind]),
    }
    return ConnectionConfig(**{**defaults, **values})  # type: ignore[arg-type]


class FakeArr:
    """Plays the API of one instance behind ``httpx.MockTransport``.

    Like the real services it wants the key in ``X-Api-Key`` and answers what it does not
    know with 404 and ``{"message": "NotFound"}``.
    """

    def __init__(self, kind: ServiceKind) -> None:
        self.kind = kind
        self.api_key = API_KEYS[kind]
        self.root = httpx.URL(ADDRESSES[kind]).path.rstrip("/") + "/api/v3"
        self.requests: list[httpx.Request] = []
        self._handlers: dict[tuple[str, str], Handler] = {}

    def on(self, method: str, path: str, answer: object = None, *, status: int = 200) -> Self:
        """Answers ``method path`` with ``answer`` as JSON, with nothing but the status, or
        with what the function ``answer`` returns."""
        if callable(answer):
            self._handlers[(method, path)] = answer
        else:

            def reply(request: httpx.Request) -> httpx.Response:
                if answer is None:
                    return httpx.Response(status)
                return httpx.Response(status, json=answer)

            self._handlers[(method, path)] = reply
        return self

    def serve(self, method: str, path: str, name: str) -> Self:
        """Answers ``method path`` with a fixture of this service."""
        return self.on(method, path, fixture(self.kind, name))

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("x-api-key") != self.api_key:
            return httpx.Response(401)
        path = request.url.path
        handler = None
        if path.startswith(f"{self.root}/"):
            handler = self._handlers.get((request.method, path.removeprefix(self.root)))
        if handler is None:
            return httpx.Response(404, json={"message": "NotFound"})
        return handler(request)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]

    def query(self) -> dict[str, str | list[str]]:
        """The query of the last call. A name that is given more than once holds a list."""
        params = self.last.url.params
        return {
            key: values[0] if len(values := params.get_list(key)) == 1 else values for key in params
        }

    def body(self) -> Any:
        """The JSON body of the last call."""
        return json.loads(self.last.content)

    def read_timeout(self) -> float:
        """How long the adapter was ready to wait for the answer to the last call."""
        return float(self.last.extensions["timeout"]["read"])
