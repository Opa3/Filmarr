"""A small stand-in for SABnzbd's API, to be used with ``httpx.MockTransport``.

It answers like SABnzbd 4.5: ``version`` without a key, HTTP 403 and plain text for a wrong
key, lists that filter by ``cat``/``category`` and ``nzo_ids``, changing calls that take one
id, a list of ids or a word like ``all``, and ``status: false`` for what it does not know.
``old_refusal`` answers a wrong key like old versions: HTTP 200 and plain text.

The jobs come from ``fixtures/sabnzbd``: answers in the shape of the API documentation, with
invented names.
"""

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

SABNZBD_URL = "http://sabnzbd.test:8080"
API_KEY = "sab-api-key-0123456789abcdef"
NZB_KEY = "sab-nzb-key-0123456789abcdef"

FIXTURES = Path(__file__).parent / "fixtures" / "sabnzbd"

CHANGING_NAMES = {"pause", "resume", "delete"}
CHANGING_MODES = {"pause", "resume", "retry", "retry_all"}


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def queue_slot(nzo_id: str, filename: str, **values: Any) -> dict[str, Any]:
    slot = {
        "status": "Downloading",
        "time_added": 1796850000,
        "mb": "400.00",
        "mbleft": "100.00",
        "filename": filename,
        "labels": [],
        "cat": "movies",
        "timeleft": "0:01:40",
        "percentage": "75",
        "nzo_id": nzo_id,
    }
    return slot | values


def history_slot(nzo_id: str, name: str, **values: Any) -> dict[str, Any]:
    slot = {
        "action_line": "",
        "fail_message": "",
        "category": "movies",
        "retry": 0,
        "status": "Completed",
        "completed": 1796846400,
        "time_added": 1796844000,
        "nzo_id": nzo_id,
        "name": name,
        "bytes": 419430400,
    }
    return slot | values


@dataclass
class FakeSabnzbd:
    api_key: str = API_KEY
    nzb_key: str = NZB_KEY
    version: str = "4.5.1"
    old_refusal: bool = False
    filters: bool = True
    """``False``: a version that knows neither ``cat`` nor ``nzo_ids`` and lists everything."""
    header: dict[str, Any] = field(default_factory=dict)
    """Everything of the queue answer but the jobs."""
    queue: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    servers: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, str]] = field(default_factory=list)
    """The parameters of every call, without the key."""
    paths: list[str] = field(default_factory=list)
    retried: int = 0

    def __post_init__(self) -> None:
        answer = fixture("queue")["queue"]
        self.queue = self.queue or answer.pop("slots")
        answer.pop("slots", None)
        self.header = answer | self.header
        self.history = self.history or fixture("history")["history"]["slots"]
        self.servers = self.servers or fixture("fullstatus")["status"]["servers"]

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    @property
    def changes(self) -> list[dict[str, str]]:
        """Every call that changes something in SABnzbd."""
        return [
            call
            for call in self.calls
            if call["mode"] in CHANGING_MODES or call.get("name") in CHANGING_NAMES
        ]

    def has(self, nzo_id: str) -> bool:
        return any(slot.get("nzo_id") == nzo_id for slot in [*self.queue, *self.history])

    def job(self, nzo_id: str) -> dict[str, Any]:
        return next(slot for slot in [*self.queue, *self.history] if slot.get("nzo_id") == nzo_id)

    def word(self, nzo_id: str) -> str:
        """The status of a job in SABnzbd's own word."""
        return str(self.job(nzo_id)["status"])

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        if not request.url.path.endswith("/api"):
            return httpx.Response(404)
        params = dict(request.url.params)
        key = params.pop("apikey", None)
        self.calls.append(params)
        mode = params.get("mode", "")
        if mode == "version":
            return _json({"version": self.version})
        if key != self.api_key:
            words = "API Key Incorrect" if key else "API Key Required"
            return httpx.Response(200 if self.old_refusal else 403, text=words)
        handler = getattr(self, f"_{mode}", None)
        if handler is None:
            return _json({"status": False, "error": "not implemented"})
        answer: httpx.Response = handler(params)
        return answer

    # --- API modes ---------------------------------------------------------------------------

    def _queue(self, params: dict[str, str]) -> httpx.Response:
        name = params.get("name")
        if name in ("pause", "resume"):
            wanted = self._named(self.queue, params.get("value", ""))
            for slot in wanted:
                slot["status"] = "Paused" if name == "pause" else "Queued"
            ids = [slot["nzo_id"] for slot in wanted]
            return _json({"status": bool(ids), "nzo_ids": ids})
        if name == "delete":
            ids = [slot["nzo_id"] for slot in self._named(self.queue, params.get("value", ""))]
            self.queue = [slot for slot in self.queue if slot["nzo_id"] not in ids]
            return _json({"status": bool(ids), "nzo_ids": ids})
        slots = self._listed(self.queue, "cat", params)
        return _json({"queue": self.header | {"slots": slots, "noofslots": len(slots)}})

    def _history(self, params: dict[str, str]) -> httpx.Response:
        if params.get("name") == "delete":
            ids = [slot["nzo_id"] for slot in self._named(self.history, params.get("value", ""))]
            self.history = [slot for slot in self.history if slot["nzo_id"] not in ids]
            return _json({"status": True})
        slots = self._listed(self.history, "category", params)
        return _json({"history": {"slots": slots, "noofslots": len(slots), "ppslots": 0}})

    def _retry(self, params: dict[str, str]) -> httpx.Response:
        failed = [slot for slot in self.history if slot["nzo_id"] == params.get("value")]
        if not failed or not failed[0].get("retry"):
            return _json({"status": False, "error": "item does not exist"})
        job = failed[0]
        self.retried += 1
        new_id = f"SABnzbd_nzo_retry{self.retried}"
        self.history.remove(job)
        self.queue.append(queue_slot(new_id, job["name"], cat=job["category"], status="Queued"))
        return _json({"status": True, "nzo_id": new_id})

    def _pause(self, _: dict[str, str]) -> httpx.Response:
        self.header["paused"] = True
        return _json({"status": True})

    def _resume(self, _: dict[str, str]) -> httpx.Response:
        self.header["paused"] = False
        return _json({"status": True})

    def _fullstatus(self, _: dict[str, str]) -> httpx.Response:
        return _json({"status": {"version": self.version, "servers": self.servers}})

    def _listed(
        self, slots: list[dict[str, Any]], key: str, params: dict[str, str]
    ) -> list[dict[str, Any]]:
        found = copy.deepcopy(slots)
        wanted = params.get("cat") or params.get("category")
        if wanted and self.filters:
            names = wanted.split(",")
            found = [slot for slot in found if slot[key] in names]
        if params.get("nzo_ids") and self.filters:
            ids = params["nzo_ids"].split(",")
            found = [slot for slot in found if slot["nzo_id"] in ids]
        limit = int(params.get("limit", "0"))
        return found[:limit] if limit else found

    def _named(self, slots: list[dict[str, Any]], value: str) -> list[dict[str, Any]]:
        """The jobs a changing call names: ids, or one of the words that mean many."""
        if value.lower() == "all":
            return list(slots)
        if value.lower() in ("failed", "completed"):
            return [slot for slot in slots if slot.get("status", "").lower() == value.lower()]
        ids = value.split(",")
        return [slot for slot in slots if slot["nzo_id"] in ids]


def _json(payload: Any) -> httpx.Response:
    return httpx.Response(
        200, content=json.dumps(payload), headers={"content-type": "application/json"}
    )
