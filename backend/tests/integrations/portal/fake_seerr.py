"""Seerr as the adapter tests see it: a table of routes behind ``httpx.MockTransport``.

The answers are the hand-made JSON files in ``fixtures/``; every name, address, key and id of
an account in them is invented. Besides the routes this plays the parts of Seerr the adapter
depends on most, the way Seerr's source does them:

- the guard in front of the API (key, ``X-API-User``),
- the check of query strings against the OpenAPI description,
- how the webhook settings are stored and shown, which differs between versions,
- how the webhook template is filled when an event happens.
"""

import json
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.portal.seerr import Seerr, build

API_KEY = "seerr-api-key-0123456789"
FIXTURES = Path(__file__).parent / "fixtures"

Responder = Callable[[httpx.Request], httpx.Response]

# Characters Seerr's validator refuses in a query value unless they are percent-encoded.
_RESERVED = set(":/?#[]@!$&'()*+,;=")
_OPEN_PATHS = {"/api/v1/status", "/api/v1/settings/public"}


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def config(**values: object) -> ConnectionConfig:
    defaults: dict[str, object] = {
        "id": 3,
        "kind": ServiceKind.SEERR,
        "name": "Seerr",
        "base_url": "http://seerr:5055",
        "api_key": SecretStr(API_KEY),
    }
    return ConnectionConfig(**{**defaults, **values})  # type: ignore[arg-type]


def refused(status: int, message: str) -> httpx.Response:
    """How Seerr's error handler answers when a rule says no or something fails."""
    return httpx.Response(status, json={"message": message})


def denied() -> httpx.Response:
    """How the guard in front of the API answers (server/middleware/auth.ts)."""
    return httpx.Response(
        403, json={"status": 403, "error": "You do not have permission to access this endpoint"}
    )


@dataclass(frozen=True)
class Call:
    method: str
    path: str
    """Below ``/api/v1``, decoded."""
    target: str
    """Path and query exactly as they went over the wire."""
    query: dict[str, str]
    headers: httpx.Headers
    body: Any

    @property
    def acting_user(self) -> str | None:
        value = self.headers.get("x-api-user")
        return str(value) if value is not None else None


class FakeSeerr:
    """Answers from a table of routes and remembers what it was asked."""

    def __init__(
        self,
        *,
        version: str = "3.5.2",
        api_key: str = API_KEY,
        users: Collection[int] = (1, 7, 8, 9),
    ) -> None:
        self.api_key = api_key
        self.users = set(users)
        self.calls: list[Call] = []
        self._routes: dict[tuple[str, str], list[Responder]] = {}
        self._params: dict[tuple[str, str], frozenset[str]] = {}
        self.on("GET", "/status", {**fixture("status"), "version": version})

    def on(
        self,
        method: str,
        path: str,
        *answers: object,
        status: int = 200,
        params: Collection[str] | None = None,
    ) -> None:
        """Answer ``method path`` (below ``/api/v1``).

        An answer is JSON data, a ready ``httpx.Response`` or a function of the request. With
        several answers they are given one after the other and the last one stays. Without
        any the answer has no body. ``params`` are the query parameters this version of
        Seerr knows; any other is refused the way its validator does.
        """
        self._routes[(method, path)] = [
            _responder(answer, status) for answer in (answers or (None,))
        ]
        if params is not None:
            self._params[(method, path)] = frozenset(params)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        raw_query = request.url.query.decode("ascii")
        pairs = [pair.partition("=") for pair in raw_query.split("&") if pair]
        short = path.removeprefix("/api/v1")
        key = (request.method, short)
        self.calls.append(
            Call(
                method=request.method,
                path=short,
                target=request.url.raw_path.decode("ascii"),
                query=dict(request.url.params),
                headers=request.headers,
                body=json.loads(request.content) if request.content else None,
            )
        )
        if path not in _OPEN_PATHS:
            if request.headers.get("x-api-key") != self.api_key:
                return denied()
            acting = request.headers.get("x-api-user")
            if acting is not None and int(acting) not in self.users:
                return denied()
        for name, _, value in pairs:
            if _RESERVED.intersection(value):
                return refused(
                    400,
                    f"Parameter '{name}' must be url encoded. Its value may not contain "
                    "reserved characters.",
                )
            if key in self._params and name not in self._params[key]:
                return refused(400, f"Unknown query parameter '{name}'")
        if key not in self._routes:
            raise AssertionError(f"the test did not expect {request.method} {short}")
        answers = self._routes[key]
        responder = answers.pop(0) if len(answers) > 1 else answers[0]
        return responder(request)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def portal(self, **config_values: object) -> Seerr:
        return build(config(**config_values), transport=self.transport())

    def called(self, method: str, path: str) -> list[Call]:
        return [call for call in self.calls if (call.method, call.path) == (method, path)]

    @property
    def asked(self) -> list[str]:
        """Every call so far as ``METHOD target``."""
        return [f"{call.method} {call.target.removeprefix('/api/v1')}" for call in self.calls]


def _responder(answer: object, status: int) -> Responder:
    if callable(answer):
        return answer
    if isinstance(answer, httpx.Response):
        # A response can only be read once per request, so each call gets its own.
        frozen_status, frozen_body, headers = answer.status_code, answer.content, answer.headers
        return lambda request: httpx.Response(frozen_status, content=frozen_body, headers=headers)
    if answer is None:
        return lambda request: httpx.Response(status)
    return lambda request: httpx.Response(status, json=answer)


# --------------------------------------------------------------------------- the webhook


class FakeWebhookSettings:
    """Seerr's webhook settings as its routes keep them (routes/settings/notifications.ts).

    Seerr keeps the template as a JSON text of a JSON text. Up to 3.2 the client had to send
    it encoded once already, from 3.3 on the server encodes it itself (``stringifies``).
    Showing the settings decodes once, sending an event decodes twice.
    """

    def __init__(self, fake: FakeSeerr, *, stringifies: bool, initial: Mapping[str, Any]) -> None:
        self.stringifies = stringifies
        options = dict(initial["options"])
        self.stored = json.dumps(options.pop("jsonPayload"))
        self.options = options
        self.top = {name: value for name, value in initial.items() if name != "options"}
        self.posts: list[Any] = []
        fake.on("GET", "/settings/notifications/webhook", self._show)
        fake.on("POST", "/settings/notifications/webhook", self._take)

    @property
    def enabled(self) -> bool:
        return bool(self.top["enabled"])

    @property
    def types(self) -> int:
        return int(self.top["types"])

    def _show(self, request: httpx.Request) -> httpx.Response:
        shown = {**self.top, "options": {**self.options, "jsonPayload": json.loads(self.stored)}}
        return httpx.Response(200, json=shown)

    def _take(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.posts.append(body)
        payload = body["options"]["jsonPayload"]
        try:
            json.loads(payload)  # ``JSON.parse(req.body.options.jsonPayload)``
        except (TypeError, ValueError) as exc:
            return refused(500, str(exc))
        self.stored = json.dumps(payload) if self.stringifies else payload
        kept: tuple[str, ...] = ("webhookUrl", "authHeader")
        if self.stringifies:
            kept = (*kept, "customHeaders", "supportVariables")
        self.options = {name: body["options"].get(name) for name in kept}
        self.top = {name: body.get(name) for name in self.top}
        return httpx.Response(200, json={**self.top, "options": self.options})

    def will_send(self) -> Any:
        """The template Seerr fills for an event: ``JSON.parse(JSON.parse(stored))``.

        Raises ``TypeError`` where Seerr would fail to send, because the settings were
        written in the form another version expects.
        """
        return json.loads(json.loads(self.stored))


VARIABLES_UNTIL_3_1 = frozenset(
    {
        "notification_type",
        "event",
        "subject",
        "message",
        "image",
        "notifyuser_username",
        "notifyuser_email",
        "notifyuser_avatar",
        "media_tmdbid",
        "media_tvdbid",
        "media_type",
        "media_status",
        "media_status4k",
        "request_id",
        "requestedBy_username",
        "requestedBy_email",
        "requestedBy_avatar",
        "issue_id",
        "issue_type",
        "issue_status",
        "reportedBy_username",
        "reportedBy_email",
        "reportedBy_avatar",
        "comment_message",
        "commentedBy_username",
        "commentedBy_email",
        "commentedBy_avatar",
    }
)
"""The variables of Jellyseerr 2 and Seerr 3.0 and 3.1."""
VARIABLES_SINCE_3_2 = VARIABLES_UNTIL_3_1 | {
    "media_imdbid",
    "media_jellyfinMediaId",
    "media_plexRatingKey",
    "media_plexRatingKey4k",
    "requestedBy_jellyfinUserId",
}


def fill_template(
    template: Any,
    values: Mapping[str, str],
    *,
    sections: Collection[str],
    extra: Sequence[Mapping[str, str]] = (),
    known: Collection[str] = VARIABLES_SINCE_3_2,
) -> Any:
    """What Seerr sends for an event: a port of ``WebhookAgent.parseKeys``.

    ``values`` are the variables that have a value for this event; every other variable this
    version knows becomes an empty text, and one it does not know stays as it is written.
    ``sections`` names which of media, request, issue and comment the event has.
    """
    filled: Any = json.loads(json.dumps(template))
    keys: list[Any] = list(filled) if isinstance(filled, dict) else list(range(len(filled)))
    for key in keys:
        if key == "{{extra}}":
            filled["extra"] = [dict(entry) for entry in extra]
            del filled[key]
            key = "extra"
        elif key in ("{{media}}", "{{request}}", "{{issue}}", "{{comment}}"):
            name = key[2:-2]
            filled[name] = filled[key] if name in sections else None
            del filled[key]
            key = name
        value = filled[key]
        if isinstance(value, str):
            for variable in known:
                value = value.replace(f"{{{{{variable}}}}}", values.get(variable, ""), 1)
            filled[key] = value
        elif value and isinstance(value, dict | list):
            filled[key] = fill_template(value, values, sections=sections, extra=extra, known=known)
    return filled
