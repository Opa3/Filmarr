"""A small stand-in for qBittorrent's WebAPI, to be used with ``httpx.MockTransport``.

It behaves like qBittorrent 5.2 (WebAPI 2.14): API keys, a session cookie named after the
port, 401 for a wrong login, 403 without a session, 405 for the wrong method, ``torrents/stop``
and ``torrents/start``. The switches turn single answers back to older versions.

The torrents come from ``fixtures/qbittorrent``: answers in the shape of the API, with invented
names.
"""

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx

QBITTORRENT_URL = "http://qbittorrent.test:8080"
USERNAME = "filmarr"
PASSWORD = "correct-horse-battery"
API_KEY = "qbt_0123456789abcdefghijklmnopqr"
SESSION_COOKIE = "QBT_SID_8080"

FIXTURES = Path(__file__).parent / "fixtures" / "qbittorrent"

POST_ONLY = {"auth/login", "torrents/stop", "torrents/start", "torrents/pause", "torrents/resume"}
POST_ONLY |= {"torrents/delete"}


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def torrent(info_hash: str, name: str = "A.Torrent", **values: Any) -> dict[str, Any]:
    """A torrent like the first one of the fixtures, with other values."""
    entry: dict[str, Any] = copy.deepcopy(fixture("torrents_info")[0])
    return entry | {"hash": info_hash, "infohash_v1": info_hash, "name": name} | values


@dataclass
class Call:
    method: str
    endpoint: str
    params: dict[str, str]
    form: dict[str, str]
    headers: httpx.Headers


@dataclass
class FakeQBittorrent:
    username: str = USERNAME
    password: str = PASSWORD
    api_key: str = API_KEY
    version: str = "v5.2.0"
    knows_api_keys: bool = True
    """``False``: before 5.2, the header with the key is ignored."""
    fails_with_text: bool = False
    """``True``: before 5.2, a wrong login is answered with 200 and "Fails."."""
    old_names: bool = False
    """``True``: before 5.0, ``torrents/pause`` and ``torrents/resume``."""
    no_login_needed: bool = False
    banned: bool = False
    filters: bool = True
    """``False``: lists every torrent, whatever ``category`` and ``hashes`` say."""
    torrents: list[dict[str, Any]] = field(default_factory=lambda: fixture("torrents_info"))
    server_state: dict[str, Any] = field(
        default_factory=lambda: fixture("maindata")["server_state"]
    )
    files: dict[str, list[str]] = field(default_factory=dict)
    """The files of a torrent by its hash. A torrent without an entry has no metadata yet."""
    sessions: set[str] = field(default_factory=set)
    calls: list[Call] = field(default_factory=list)
    deleted_with_files: list[str] = field(default_factory=list)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    @property
    def logins(self) -> list[Call]:
        return self.calls_to("auth/login")

    @property
    def changes(self) -> list[tuple[str, dict[str, str]]]:
        """Every call that changes a torrent: the endpoint and what was sent."""
        return [
            (call.endpoint, call.form)
            for call in self.calls
            if call.endpoint in POST_ONLY - {"auth/login"}
        ]

    def calls_to(self, endpoint: str) -> list[Call]:
        return [call for call in self.calls if call.endpoint == endpoint]

    def has(self, info_hash: str) -> bool:
        return any(entry.get("hash") == info_hash for entry in self.torrents)

    def torrent(self, info_hash: str) -> dict[str, Any]:
        return next(entry for entry in self.torrents if entry.get("hash") == info_hash)

    def word(self, info_hash: str) -> str:
        """The state of a torrent in qBittorrent's own word."""
        return str(self.torrent(info_hash)["state"])

    def expire_sessions(self) -> None:
        self.sessions.clear()

    # --- request handling --------------------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        endpoint = request.url.path.partition("/api/v2/")[2]
        call = Call(
            method=request.method,
            endpoint=endpoint,
            params=dict(request.url.params),
            form=dict(parse_qsl(request.content.decode(), keep_blank_values=True)),
            headers=request.headers,
        )
        self.calls.append(call)
        if not endpoint:
            return httpx.Response(404)
        if not request.headers.get("referer", "").startswith(QBITTORRENT_URL):
            return httpx.Response(401, text="Unauthorized")
        if endpoint in POST_ONLY and request.method != "POST":
            return httpx.Response(405, text="Method Not Allowed")
        if endpoint == "auth/login":
            return self._login(call)
        refusal = self._refusal(request)
        if refusal is not None:
            return refusal

        stop, start = ("pause", "resume") if self.old_names else ("stop", "start")
        if endpoint == "app/version":
            return httpx.Response(200, text=self.version)
        if endpoint == "torrents/info":
            return httpx.Response(200, json=self._listed(call.params))
        if endpoint == "torrents/files":
            return self._files(call)
        if endpoint == "sync/maindata":
            return httpx.Response(200, json=self._maindata())
        if endpoint == f"torrents/{stop}":
            return self._switch(call, running=False)
        if endpoint == f"torrents/{start}":
            return self._switch(call, running=True)
        if endpoint == "torrents/delete":
            return self._delete(call)
        return httpx.Response(404, text="Not Found")

    def _refusal(self, request: httpx.Request) -> httpx.Response | None:
        if self.no_login_needed:
            return None
        authorization = request.headers.get("authorization", "")
        if authorization and self.knows_api_keys:
            if authorization == f"Bearer {self.api_key}":
                return None
            return httpx.Response(401, text="Unauthorized")
        cookies = dict(
            part.strip().split("=", 1)
            for part in request.headers.get("cookie", "").split(";")
            if "=" in part
        )
        if cookies.get(SESSION_COOKIE) in self.sessions:
            return None
        return httpx.Response(403, text="Forbidden")

    def _login(self, call: Call) -> httpx.Response:
        if self.banned:
            return httpx.Response(
                403,
                text="Your IP address has been banned after too many failed authentication "
                "attempts.",
            )
        if (call.form.get("username"), call.form.get("password")) != (
            self.username,
            self.password,
        ):
            if self.fails_with_text:
                return httpx.Response(200, text="Fails.")
            return httpx.Response(401, text="Unauthorized")
        session = f"session-token-{len(self.logins):04d}-of-the-fake"
        self.sessions.add(session)
        cookie = f"{SESSION_COOKIE}={session}; HttpOnly; SameSite=Strict; path=/"
        if self.fails_with_text:
            return httpx.Response(200, text="Ok.", headers={"set-cookie": cookie})
        return httpx.Response(204, headers={"set-cookie": cookie})

    def _listed(self, params: dict[str, str]) -> list[dict[str, Any]]:
        found = copy.deepcopy(self.torrents)
        if not self.filters:
            return found
        if "category" in params:
            found = [entry for entry in found if entry.get("category") == params["category"]]
        if "hashes" in params:
            found = [entry for entry in found if entry.get("hash") in self._named(params["hashes"])]
        return found

    def _files(self, call: Call) -> httpx.Response:
        info_hash = call.params.get("hash", "")
        if not self.has(info_hash):
            return httpx.Response(404, text="Not Found")
        if info_hash not in self.files:
            return httpx.Response(409, text="Conflict")
        return httpx.Response(
            200, json=[{"name": name, "size": 1, "progress": 1.0} for name in self.files[info_hash]]
        )

    def _maindata(self) -> dict[str, Any]:
        answer: dict[str, Any] = fixture("maindata")
        answer["torrents"] = {
            entry["hash"]: {key: value for key, value in entry.items() if key != "hash"}
            for entry in self.torrents
            if "hash" in entry
        }
        answer["server_state"] = self.server_state
        return answer

    def _switch(self, call: Call, *, running: bool) -> httpx.Response:
        stopped = "paused" if self.old_names else "stopped"
        for entry in self.torrents:
            if entry.get("hash") not in self._named(call.form.get("hashes", "")):
                continue
            complete = entry.get("progress", 0) >= 1
            if running:
                entry["state"] = "stalledUP" if complete else "stalledDL"
            else:
                entry["state"] = f"{stopped}UP" if complete else f"{stopped}DL"
        return httpx.Response(200)

    def _delete(self, call: Call) -> httpx.Response:
        named = self._named(call.form.get("hashes", ""))
        if call.form.get("deleteFiles") == "true":
            self.deleted_with_files += [info_hash for info_hash in named if self.has(info_hash)]
        self.torrents = [entry for entry in self.torrents if entry.get("hash") not in named]
        return httpx.Response(200)

    def _named(self, hashes: str) -> list[str]:
        """The torrents a call names: hashes, or the word that means all of them."""
        if hashes == "all":
            return [entry["hash"] for entry in self.torrents if "hash" in entry]
        return hashes.split("|")
