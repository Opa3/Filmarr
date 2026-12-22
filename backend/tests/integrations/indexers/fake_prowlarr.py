"""A small stand-in for Prowlarr's API, to be used with ``httpx.MockTransport``.

It answers like Prowlarr 2.x: the key in the header ``X-Api-Key``, HTTP 401 without it, the
answers of ``fixtures/prowlarr`` (invented indexers, masked secrets), and tests that answer
HTTP 400 with what they found. ``failures`` says what a test of an indexer finds.
"""

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

PROWLARR_URL = "http://prowlarr.test:9696"
API_KEY = "prowlarr-api-key-0123456789abcdef"

FIXTURES = Path(__file__).parent / "fixtures" / "prowlarr"


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def failure(message: str, *, warning: bool = False, prop: str = "") -> dict[str, Any]:
    """A validation failure as Prowlarr writes it."""
    return {
        "propertyName": prop,
        "errorMessage": message,
        "attemptedValue": None,
        "severity": "warning" if warning else "error",
        "isWarning": warning,
        "infoLink": None,
        "detailedDescription": None,
    }


@dataclass
class Call:
    method: str
    path: str
    params: dict[str, str]
    body: Any
    request: httpx.Request


@dataclass
class FakeProwlarr:
    api_key: str = API_KEY
    answers: dict[str, Any] = field(
        default_factory=lambda: {
            "system/status": fixture("system_status"),
            "health": fixture("health"),
            "indexer": fixture("indexer"),
            "indexerstatus": fixture("indexerstatus"),
            "indexerstats": fixture("indexerstats"),
            "log": fixture("log"),
            "applications": fixture("applications"),
        }
    )
    """What a GET of each path answers. A ``httpx.Response`` is sent as it is."""
    failures: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    """What a test of the indexer with this id finds. Nothing: the test passes."""
    calls: list[Call] = field(default_factory=list)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def paths(self) -> list[str]:
        return [call.path for call in self.calls]

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.partition("/api/v1/")[2]
        body = json.loads(request.content) if request.content else None
        self.calls.append(Call(request.method, path, dict(request.url.params), body, request))
        if request.headers.get("x-api-key") != self.api_key:
            return httpx.Response(401)
        if request.method == "POST" and path == "indexer/test":
            return self._test(body)
        if request.method == "POST" and path == "indexer/testall":
            return self._test_all()
        if request.method != "GET":
            return httpx.Response(405)
        if path.startswith("indexer/") and path.removeprefix("indexer/").isdigit():
            return self._indexer(int(path.removeprefix("indexer/")))
        answer = self.answers.get(path)
        if answer is None:
            return httpx.Response(404)
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json=copy.deepcopy(answer))

    def _indexer(self, indexer_id: int) -> httpx.Response:
        for entry in self.answers["indexer"]:
            if entry["id"] == indexer_id:
                return httpx.Response(200, json=copy.deepcopy(entry))
        return httpx.Response(404, json={"message": "NotFound"})

    def _test(self, body: Any) -> httpx.Response:
        found = self.failures.get(body["id"]) if isinstance(body, dict) else None
        if found:
            return httpx.Response(400, json=found)
        return httpx.Response(200, text="{}")

    def _test_all(self) -> httpx.Response:
        results = [
            {
                "id": entry["id"],
                "isValid": not self._errors(entry["id"]),
                "validationFailures": self._errors(entry["id"]),
            }
            for entry in self.answers["indexer"]
            if entry["enable"]
        ]
        failed = any(not result["isValid"] for result in results)
        return httpx.Response(400 if failed else 200, json=results)

    def _errors(self, indexer_id: int) -> list[dict[str, Any]]:
        # Testing all of them, Prowlarr passes on errors only.
        return [item for item in self.failures.get(indexer_id, []) if not item["isWarning"]]
