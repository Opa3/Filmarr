"""Central protection of the API: who is calling, and is the caller allowed to.

Every path below ``/api/`` needs a login as an admin, except the few in ``PUBLIC_API_PATHS``
that the login page itself needs (and ``PUBLIC_API_PREFIXES``). Readers (``Role.READER``) reach
only what ``READER_ROUTES`` lists. The rest of the site
(``/healthz``, the files of the web UI) stays open: the UI holds no data and asks the API,
which answers 401 until someone logs in. ``OWN_TOKEN_PATHS`` and ``API_KEY_PATHS`` lie
outside ``/api`` and check their caller themselves. New routers are protected without doing
anything. A new public path is added here and in ``tests/test_api_protection.py``, nowhere
else.

Two ways to authenticate:

- Header ``X-Api-Key`` (scripts, other services). A wrong key is refused, the request does
  not fall back to a cookie. It does not open ``SIGN_IN_ONLY`` (backups, sign-in settings).
- Session cookie from the login. Changing requests (POST, PUT, PATCH, DELETE) must also send
  the header ``X-CSRF-Token`` with the value of the ``filmarr_csrf`` cookie. Another site
  cannot read that cookie, so it cannot forge such a request.
"""

import hmac
import logging
import re
import time
from collections.abc import Callable
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from filmarr.core.auth import AuthMethod, AuthService, Principal, Session
from filmarr.core.auth.tokens import OIDC_FLOW_LIFETIME_SECONDS, SESSION_LIFETIME_SECONDS
from filmarr.core.roles import Role

logger = logging.getLogger(__name__)

SESSION_COOKIE = "filmarr_session"
CSRF_COOKIE = "filmarr_csrf"
OIDC_FLOW_COOKIE = "filmarr_oidc"
OIDC_FLOW_COOKIE_PATH = "/api/v1/auth/oidc"
API_KEY_HEADER = "X-Api-Key"
CSRF_HEADER = "X-CSRF-Token"

PUBLIC_API_PATHS = frozenset(
    {
        "/api/v1/auth/status",
        "/api/v1/auth/setup",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
        "/api/v1/auth/oidc/login",
        "/api/v1/auth/oidc/callback",
    }
)
"""What works without a login. Every other path below ``/api`` is for admins only."""

PUBLIC_API_PREFIXES: tuple[str, ...] = ("/api/hooks/",)
"""Like ``PUBLIC_API_PATHS``, for paths with a variable part. Each entry ends with a slash.
What is served there has to check its caller itself: the webhooks of the services
(``api/hooks.py``) check the secret of their connection."""

OWN_TOKEN_PATHS = frozenset({"/mcp"})
"""Outside ``/api``, so the login does not apply, and not for the browser: the tools of the
chat agent (``api/mcp.py``) check a token of their own and answer 404 while switched off. The
API key of the admins is no token there, and the token opens nothing below ``/api``."""

API_KEY_PATHS = frozenset({"/metrics"})
"""Outside ``/api`` for scrapers such as Prometheus (``api/metrics.py``), which cannot log in:
they answer only to the API key (``X-Api-Key`` or ``Authorization: Bearer``) and with 401 to
anything else, a login cookie included."""

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_READ = frozenset({"GET", "HEAD"})

READER_ROUTES: tuple[tuple[frozenset[str], re.Pattern[str]], ...] = tuple(
    (methods, re.compile(pattern))
    for methods, pattern in (
        (_READ, r"/api/v1/auth/me"),
        (_READ, r"/api/v1/account"),
        (frozenset({"POST"}), r"/api/v1/account/seen"),
        (_READ, r"/api/v1/live"),
        (_READ, r"/api/v1/overview"),
        (_READ, r"/api/v1/titles(/unmatched)?"),
        (_READ, r"/api/v1/titles/\d+(/poster|/episodes|/book)?"),
        (_READ, r"/api/v1/requests"),
        (_READ, r"/api/v1/calendar"),
        (_READ, r"/api/v1/activity/(queue|history)"),
        (_READ, r"/api/v1/problems(/summary|/scan|/\d+)?"),
        (_READ, r"/api/v1/subtitles(/titles/\d+|/series/\d+/episodes|/bazarr)?"),
        (_READ, r"/api/v1/stats/(library|downloads)"),
    )
)
"""What a reader (FP-22.3) reaches: the pages to look at and their own account (the hints they
have seen). Nothing that changes anything else, no settings, connections, Hermes,
notifications, people, playbacks, cleanup or system, and none of the reads that only prepare
an action (releases, candidates for subtitles). A path not listed answers a reader 403, so a
new router is for admins only until it is added here and in ``tests/test_api_protection.py``."""


SIGN_IN_ONLY: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern)
    for pattern in (
        r"/api/v1/auth/(settings|password|sessions/revoke|api-key|roles|oidc|oidc/test)",
        r"/api/v1/system/(backups|restore)(/.*)?",
    )
)
"""What the API key does not open: a backup holds every stored secret, and the sign-in settings
decide who is an admin. Both take somebody who signed in."""


def needs_sign_in(path: str) -> bool:
    return any(pattern.fullmatch(path) for pattern in SIGN_IN_ONLY)


def is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def is_protected(path: str) -> bool:
    if not is_api_path(path):
        return False
    return path not in PUBLIC_API_PATHS and not path.startswith(PUBLIC_API_PREFIXES)


def reader_may(method: str, path: str) -> bool:
    """Whether a reader may call ``method`` on ``path``."""
    return any(method in methods and pattern.fullmatch(path) for methods, pattern in READER_ROUTES)


def client_address(connection: HTTPConnection) -> str:
    """Address of the browser. Behind a reverse proxy see ``FORWARDED_ALLOW_IPS``."""
    return connection.client.host if connection.client else "unknown"


def is_secure(connection: HTTPConnection) -> bool:
    return connection.url.scheme in ("https", "wss")


def set_session_cookies(
    response: Response, auth: AuthService, session: Session, *, secure: bool
) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        auth.encode_session(session),
        max_age=SESSION_LIFETIME_SECONDS,
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )
    # Readable by the UI on purpose (double submit), worthless without the session cookie.
    response.set_cookie(
        CSRF_COOKIE,
        session.csrf_token,
        max_age=SESSION_LIFETIME_SECONDS,
        path="/",
        secure=secure,
        httponly=False,
        samesite="lax",
    )


def clear_session_cookies(response: Response, *, secure: bool) -> None:
    for name, httponly in ((SESSION_COOKIE, True), (CSRF_COOKIE, False)):
        response.delete_cookie(name, path="/", secure=secure, httponly=httponly, samesite="lax")


def set_oidc_flow_cookie(response: Response, value: str, *, secure: bool) -> None:
    response.set_cookie(
        OIDC_FLOW_COOKIE,
        value,
        max_age=OIDC_FLOW_LIFETIME_SECONDS,
        path=OIDC_FLOW_COOKIE_PATH,
        secure=secure,
        httponly=True,
        samesite="lax",
    )


def clear_oidc_flow_cookie(response: Response, *, secure: bool) -> None:
    response.delete_cookie(
        OIDC_FLOW_COOKIE, path=OIDC_FLOW_COOKIE_PATH, secure=secure, httponly=True, samesite="lax"
    )


class AuthMiddleware:
    """Puts ``principal`` and ``session`` into ``request.state`` and enforces the login."""

    def __init__(self, app: ASGIApp, *, clock: Callable[[], float] = time.time) -> None:
        self.app = app
        self._clock = clock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        if not is_api_path(path):
            await self.app(scope, receive, send)
            return

        auth: AuthService | None = getattr(scope["app"].state, "auth", None)
        if auth is None:  # pragma: no cover - only while the application starts
            await self._refuse(scope, receive, send, 503, "starting")
            return

        connection = HTTPConnection(scope)
        state = scope.setdefault("state", {})
        principal: Principal | None = None
        session: Session | None = None
        stale_cookie = False

        api_key = connection.headers.get(API_KEY_HEADER)
        if api_key is not None:
            principal = auth.authenticate_api_key(api_key.strip())
            if principal is None and is_protected(path):
                await self._refuse(scope, receive, send, 401, "invalid API key")
                return
        else:
            token = connection.cookies.get(SESSION_COOKIE)
            if token:
                session = auth.read_session(token)
                principal = session.principal if session else None
                stale_cookie = session is None

        state["principal"] = principal
        state["session"] = session

        if is_protected(path):
            if principal is None:
                await self._refuse(scope, receive, send, 401, "not logged in", clear=stale_cookie)
                return
            if session is not None and not _csrf_ok(scope, connection, session):
                await self._refuse(scope, receive, send, 403, "CSRF token missing or wrong")
                return
            if principal.method is AuthMethod.API_KEY and needs_sign_in(path):
                await self._refuse(
                    scope, receive, send, 403, "sign in for this, the API key does not open it"
                )
                return
            if not principal.is_admin and not (
                principal.role is Role.READER and reader_may(str(scope.get("method", "GET")), path)
            ):
                await self._refuse(scope, receive, send, 403, "admins only")
                return

        renewed: Session | None = None
        if session is not None and session.needs_renewal(self._clock()):
            renewed = auth.renew_session(session)
        if not (renewed or stale_cookie) or scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        extra = Response()
        if renewed is not None:
            set_session_cookies(extra, auth, renewed, secure=is_secure(connection))
        else:
            clear_session_cookies(extra, secure=is_secure(connection))
        cookie_headers = [value for key, value in extra.raw_headers if key == b"set-cookie"]

        async def send_with_cookies(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                # The endpoint may have set the session itself (login, logout): that wins.
                already = any(
                    value.startswith(f"{SESSION_COOKIE}=")
                    for value in headers.getlist("set-cookie")
                )
                if not already:
                    for value in cookie_headers:
                        headers.append("set-cookie", value.decode("latin-1"))
            await send(message)

        await self.app(scope, receive, send_with_cookies)

    async def _refuse(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        status: int,
        detail: str,
        *,
        clear: bool = False,
    ) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = JSONResponse({"detail": detail}, status_code=status)
        if clear:
            clear_session_cookies(response, secure=is_secure(HTTPConnection(scope)))
        await response(scope, receive, send)


def _csrf_ok(scope: Scope, connection: HTTPConnection, session: Session) -> bool:
    method: Any = scope.get("method", "GET")
    if method not in _UNSAFE_METHODS:
        return True
    if connection.headers.get("sec-fetch-site") == "cross-site":
        return False
    sent = connection.headers.get(CSRF_HEADER, "")
    return bool(sent) and hmac.compare_digest(sent.encode(), session.csrf_token.encode())


SECURITY_HEADERS = {
    # Never guess a content type: a file is what the server says it is.
    "X-Content-Type-Options": "nosniff",
    # Filmarr is not meant to be embedded in another site (clickjacking).
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    # Addresses of Filmarr's pages stay with Filmarr.
    "Referrer-Policy": "same-origin",
}
"""Sent with every answer, unless the route set the header itself."""


class SecurityHeadersMiddleware:
    """Adds ``SECURITY_HEADERS`` to every answer, and keeps answers of the API out of caches."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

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
                if api:
                    # Answers of the API depend on who asks and change all the time.
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)
