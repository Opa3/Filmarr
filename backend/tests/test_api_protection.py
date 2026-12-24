"""Nothing below ``/api`` answers without a login, except what is listed here.

The login is enforced in one place (``api.security.AuthMiddleware``) for every path below
``/api``. These tests walk all routes of the application, so a new route is covered without
anyone adding it here. A route that is meant to be public must be listed in
``api.security`` and in ``PUBLIC`` below: two conscious lines, visible in a review.
"""

import re
from collections import Counter
from dataclasses import dataclass

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from starlette.routing import Mount

from filmarr.api.headers import SECURITY_HEADERS
from filmarr.api.security import (
    API_KEY_PATHS,
    OWN_TOKEN_PATHS,
    PUBLIC_API_PATHS,
    PUBLIC_API_PREFIXES,
    is_api_path,
    is_protected,
    needs_sign_in,
    reader_may,
)
from filmarr.core.auth import AuthMethod, AuthService, Principal, Role


@dataclass(frozen=True, slots=True)
class _Guest(Principal):
    """A login that is neither admin nor reader, which no way to log in produces."""

    @property
    def is_admin(self) -> bool:
        return False


PUBLIC = {
    # What the login page needs before anyone is logged in.
    ("GET", "/api/v1/auth/status"),
    ("POST", "/api/v1/auth/setup"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/auth/oidc/login"),
    ("GET", "/api/v1/auth/oidc/callback"),
    # Webhooks of the services. They prove themselves with the secret of their connection
    # (api/hooks.py, tests/test_api_hooks.py).
    ("POST", "/api/hooks/{kind}"),
}


READER = {
    # Their own login and account (the hints they have seen), and the live updates.
    ("GET", "/api/v1/auth/me"),
    ("GET", "/api/v1/account"),
    ("POST", "/api/v1/account/seen"),
    ("GET", "/api/v1/live"),
    # The pages to look at (FP-22.3): no playbacks, no settings, nothing of the system page.
    ("GET", "/api/v1/overview"),
    ("GET", "/api/v1/titles"),
    ("GET", "/api/v1/titles/unmatched"),
    ("GET", "/api/v1/titles/{title_id}"),
    ("GET", "/api/v1/titles/{title_id}/poster"),
    ("GET", "/api/v1/titles/{title_id}/episodes"),
    ("GET", "/api/v1/titles/{title_id}/book"),
    ("GET", "/api/v1/requests"),
    ("GET", "/api/v1/calendar"),
    ("GET", "/api/v1/activity/queue"),
    ("GET", "/api/v1/activity/history"),
    ("GET", "/api/v1/problems"),
    ("GET", "/api/v1/problems/scan"),
    ("GET", "/api/v1/problems/summary"),
    ("GET", "/api/v1/problems/{problem_id}"),
    ("GET", "/api/v1/subtitles"),
    ("GET", "/api/v1/subtitles/titles/{title_id}"),
    ("GET", "/api/v1/subtitles/series/{sonarr_series_id}/episodes"),
    ("GET", "/api/v1/subtitles/bazarr"),
    ("GET", "/api/v1/stats/library"),
    ("GET", "/api/v1/stats/downloads"),
}
"""What a reader reaches below ``/api`` besides the public paths. A route added to
``READER_ROUTES`` in ``api.security`` is added here too: a reader sees data of everyone."""


def _routes(app: FastAPI) -> list[tuple[str, str]]:
    """Every (method, path) the application serves, with path parameters as written.

    The web UI is mounted as a whole and appears as ``("GET", "<web UI>")``.
    """
    found: list[tuple[str, str]] = []
    for route in iter_route_contexts(app.routes):
        if isinstance(route.route, Mount):
            found.append(("GET", "<web UI>"))
            continue
        assert route.path is not None
        found.extend(
            (method, route.path)
            for method in sorted((route.methods or {"GET"}) - {"HEAD", "OPTIONS"})
        )
    return found


SIGNED_IN = {
    # Backups hold every stored secret, the sign-in settings decide who is an admin: the API
    # key (which scripts, Prometheus and AudioARR hold) does not open them.
    ("GET", "/api/v1/auth/settings"),
    ("PATCH", "/api/v1/auth/oidc"),
    ("POST", "/api/v1/auth/oidc/test"),
    ("PUT", "/api/v1/auth/roles"),
    ("POST", "/api/v1/auth/password"),
    ("POST", "/api/v1/auth/sessions/revoke"),
    ("POST", "/api/v1/auth/api-key"),
    ("DELETE", "/api/v1/auth/api-key"),
    ("GET", "/api/v1/system/backups"),
    ("POST", "/api/v1/system/backups"),
    ("POST", "/api/v1/system/backups/upload"),
    ("GET", "/api/v1/system/backups/{name}"),
    ("DELETE", "/api/v1/system/backups/{name}"),
    ("POST", "/api/v1/system/backups/{name}/restore"),
    ("DELETE", "/api/v1/system/restore"),
    ("POST", "/api/v1/system/update/install"),
    ("DELETE", "/api/v1/system/update/install"),
    # The chat agent has a login of its own.
    ("POST", "/api/v1/hermes/token"),
    ("DELETE", "/api/v1/hermes/token"),
    ("POST", "/api/v1/hermes/reports/secret"),
}


def _example(path: str) -> str:
    """The path with every parameter filled in."""
    return re.sub(r"\{[^}]+\}", "1", path)


def test_the_public_paths_are_exactly_the_listed_ones(app: FastAPI) -> None:
    served = set(_routes(app))
    public = {
        (method, path)
        for method, path in served
        if is_api_path(path) and not is_protected(_example(path))
    }

    assert public == PUBLIC
    # Nothing is listed as public that no route serves (a leftover would be a hole in waiting).
    exact = {path for _method, path in PUBLIC if not path.startswith(PUBLIC_API_PREFIXES)}
    assert exact == set(PUBLIC_API_PATHS)
    assert PUBLIC_API_PREFIXES == ("/api/hooks/",)


async def test_every_other_api_route_refuses_callers_without_a_login(
    app: FastAPI, anonymous_client: httpx.AsyncClient
) -> None:
    protected = [
        (method, path)
        for method, path in _routes(app)
        if is_api_path(path) and (method, path) not in PUBLIC
    ]
    assert len(protected) > 20, "the walk found the routes of the application"

    answers = {
        (method, path): (await anonymous_client.request(method, _example(path))).status_code
        for method, path in protected
    }

    assert {route: status for route, status in answers.items() if status != 401} == {}


def test_the_api_key_does_not_open_exactly_the_listed_routes(app: FastAPI) -> None:
    closed = {
        (method, path) for method, path in _routes(app) if needs_sign_in(method, _example(path))
    }

    assert closed == SIGNED_IN


async def test_the_api_key_is_refused_where_a_sign_in_is_needed(
    client: httpx.AsyncClient,
) -> None:
    answers = {
        (method, path): (await client.request(method, _example(path))).status_code
        for method, path in SIGNED_IN
    }

    assert {route: status for route, status in answers.items() if status != 403} == {}


async def test_paths_nobody_serves_are_refused_too(anonymous_client: httpx.AsyncClient) -> None:
    # Protection does not depend on a route existing: whatever lands below /api later is covered.
    for path in ("/api", "/api/", "/api/v1", "/api/v2/anything", "/api/v1/auth/status/extra"):
        assert (await anonymous_client.get(path)).status_code == 401, path
    assert (await anonymous_client.post("/api/v1/auth/status")).status_code == 405


async def test_what_is_not_the_api_holds_no_data(
    app: FastAPI, anonymous_client: httpx.AsyncClient
) -> None:
    outside = sorted({path for _method, path in _routes(app) if not is_api_path(path)})

    # The health check for Docker (and the files of the web UI, where it is built). Anything
    # else outside /api would be reachable without a login and has to be justified here: the
    # tools of the chat agent check a token of their own (tests/hermes/test_mcp.py), the
    # metrics for Prometheus the API key (tests/system/test_metrics.py).
    assert sorted(OWN_TOKEN_PATHS) == ["/mcp"]
    assert sorted(API_KEY_PATHS) == ["/metrics"]
    assert outside in (
        ["/healthz", "/mcp", "/metrics"],
        ["/healthz", "/mcp", "/metrics", "<web UI>"],
    )
    assert (await anonymous_client.post("/mcp")).status_code == 404
    assert (await anonymous_client.get("/metrics")).status_code == 401
    assert (await anonymous_client.get("/healthz")).json() == {"status": "ok"}


def test_no_route_is_defined_twice(app: FastAPI) -> None:
    # Modules register themselves. Two that claim the same path would shadow each other.
    counts = Counter(_routes(app))

    assert [route for route, count in counts.items() if count > 1] == []


@pytest.mark.parametrize(
    "path", ["/healthz", "/api/v1/auth/status", "/api/v1/system/status", "/nope"]
)
async def test_every_answer_carries_the_security_headers(
    anonymous_client: httpx.AsyncClient, path: str
) -> None:
    response = await anonymous_client.get(path)

    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value, name
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert SECURITY_HEADERS == {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "same-origin",
    }


async def test_answers_of_the_api_stay_out_of_caches(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    assert (await client.get("/api/v1/system/status")).headers["cache-control"] == "no-store"
    assert (await anonymous_client.get("/api/v1/auth/me")).headers["cache-control"] == "no-store"
    assert "cache-control" not in (await anonymous_client.get("/healthz")).headers


async def test_a_login_that_is_no_admin_gets_no_further(
    app: FastAPI, anonymous_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Whoever is neither an admin nor a reader is stopped here: a role that arrives later sees
    # nothing until someone decides what it may see.
    auth: AuthService = app.state.auth
    session = auth.issue_session(_Guest(name="mara", method=AuthMethod.LOCAL, role=Role.ADMIN))
    monkeypatch.setattr(auth, "read_session", lambda token: session)
    anonymous_client.cookies.set("filmarr_session", "any")

    refused = await anonymous_client.get("/api/v1/system/status")
    status = await anonymous_client.get("/api/v1/auth/status")

    assert refused.status_code == 403
    assert refused.json() == {"detail": "admins only"}
    # The public paths still answer, so the login page can say "no access".
    assert status.status_code == 200
    assert status.json()["authenticated"] is True


def test_a_reader_reaches_exactly_the_listed_routes(app: FastAPI) -> None:
    served = set(_routes(app))
    reachable = {
        (method, path)
        for method, path in served
        if is_api_path(path) and is_protected(_example(path)) and reader_may(method, _example(path))
    }

    assert reachable == READER
    # A path that only looks like one of them is not enough.
    assert not reader_may("GET", "/api/v1/titles/1/sync")
    assert not reader_may("POST", "/api/v1/titles/1")
    assert not reader_may("GET", "/api/v1/problems/1/releases")
    assert not reader_may("GET", "/api/v1/problems/1/replace")
    assert not reader_may("GET", "/api/v1/blocklist")
    assert not reader_may("GET", "/api/v1/requests/../settings")


async def test_a_reader_gets_to_the_listed_routes_only(
    app: FastAPI, anonymous_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    auth: AuthService = app.state.auth
    session = auth.issue_session(Principal(name="anna", method=AuthMethod.OIDC, role=Role.READER))
    monkeypatch.setattr(auth, "read_session", lambda token: session)
    anonymous_client.cookies.set("filmarr_session", "any")

    titles = await anonymous_client.get("/api/v1/titles")
    settings = await anonymous_client.get("/api/v1/settings")
    without_csrf = await anonymous_client.post("/api/v1/account/seen", json={"hints": []})

    assert titles.status_code == 200
    assert (settings.status_code, settings.json()) == (403, {"detail": "admins only"})
    assert without_csrf.status_code == 403  # a reader's changes need the CSRF token as well
