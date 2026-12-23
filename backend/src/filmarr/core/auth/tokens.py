"""Signed and encrypted tokens for cookies (Fernet: AES with HMAC, time stamped).

Two kinds share one key, told apart by ``typ`` so one can never be used as the other:

- ``session``: who is logged in, plus the CSRF token of that session.
- ``oidc``: state, nonce and PKCE verifier between the redirect to Keycloak and the callback.
"""

import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from filmarr.core.auth.principal import AuthMethod, Principal
from filmarr.core.roles import Role

SESSION_LIFETIME_SECONDS = 30 * 24 * 3600
"""A session ends after 30 days without any request."""
SESSION_RENEW_AFTER_SECONDS = 24 * 3600
"""A session cookie older than this is replaced by a fresh one on the next request."""
OIDC_SESSION_MAX_SECONDS = 7 * 24 * 3600
"""A login via Keycloak ends this long after it, however much it is used. Filmarr reads the
groups only at the login, so this is how long an account removed in Keycloak can stay."""
OIDC_FLOW_LIFETIME_SECONDS = 10 * 60

_SESSION_METHODS = frozenset({AuthMethod.LOCAL, AuthMethod.OIDC})


@dataclass(frozen=True, slots=True)
class Session:
    principal: Principal
    csrf_token: str
    issued_at: int
    signed_in_at: int
    """When the person logged in. A renewal keeps it."""

    def needs_renewal(self, now: float) -> bool:
        return now - self.issued_at >= SESSION_RENEW_AFTER_SECONDS


@dataclass(frozen=True, slots=True)
class OidcFlow:
    state: str
    nonce: str
    code_verifier: str
    next_path: str


class TokenCodec:
    def __init__(self, key: str, *, clock: Callable[[], float] = time.time) -> None:
        self._fernet = Fernet(key.encode("ascii"))
        self._clock = clock

    @staticmethod
    def generate_key() -> str:
        return Fernet.generate_key().decode("ascii")

    def issue_session(
        self,
        principal: Principal,
        *,
        csrf_token: str | None = None,
        signed_in_at: int | None = None,
    ) -> Session:
        if principal.method not in _SESSION_METHODS:
            raise ValueError(f"no sessions for {principal.method}")
        now = int(self._clock())
        return Session(
            principal=principal,
            csrf_token=csrf_token or secrets.token_urlsafe(32),
            issued_at=now,
            signed_in_at=now if signed_in_at is None else signed_in_at,
        )

    def encode_session(self, session: Session) -> str:
        principal = session.principal
        payload: dict[str, Any] = {
            "typ": "session",
            "sub": principal.name,
            "m": principal.method.value,
            "r": principal.role.value,
            "csrf": session.csrf_token,
            "iat": session.issued_at,
            "sat": session.signed_in_at,
        }
        if principal.groups is not None:
            payload["g"] = list(principal.groups)
        if principal.idp_roles is not None:
            payload["kr"] = list(principal.idp_roles)
        return self._encode(payload)

    def decode_session(self, token: str) -> Session | None:
        data = self._decode(token, "session", SESSION_LIFETIME_SECONDS)
        if data is None:
            return None
        try:
            method = AuthMethod(data["m"])
            if method not in _SESSION_METHODS:
                return None
            # A cookie from before this field: count from its last renewal.
            signed_in_at = int(data.get("sat", data["iat"]))
            if method is AuthMethod.OIDC and self._clock() - signed_in_at >= (
                OIDC_SESSION_MAX_SECONDS
            ):
                return None
            return Session(
                principal=Principal(
                    name=str(data["sub"]),
                    method=method,
                    role=Role(data["r"]),
                    groups=_names(data.get("g")),
                    idp_roles=_names(data.get("kr")),
                ),
                csrf_token=str(data["csrf"]),
                issued_at=int(data["iat"]),
                signed_in_at=signed_in_at,
            )
        except (KeyError, TypeError, ValueError):
            return None

    def encode_oidc_flow(self, flow: OidcFlow) -> str:
        return self._encode(
            {
                "typ": "oidc",
                "state": flow.state,
                "nonce": flow.nonce,
                "verifier": flow.code_verifier,
                "next": flow.next_path,
            }
        )

    def decode_oidc_flow(self, token: str) -> OidcFlow | None:
        data = self._decode(token, "oidc", OIDC_FLOW_LIFETIME_SECONDS)
        if data is None:
            return None
        try:
            return OidcFlow(
                state=str(data["state"]),
                nonce=str(data["nonce"]),
                code_verifier=str(data["verifier"]),
                next_path=str(data["next"]),
            )
        except KeyError:
            return None

    def _encode(self, payload: dict[str, Any]) -> str:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return self._fernet.encrypt_at_time(data, int(self._clock())).decode("ascii")

    def _decode(self, token: str, kind: str, ttl: int) -> dict[str, Any] | None:
        try:
            data = self._fernet.decrypt_at_time(
                token.encode("ascii"), ttl=ttl, current_time=int(self._clock())
            )
            payload = json.loads(data)
        except (InvalidToken, UnicodeError, ValueError):
            return None
        if not isinstance(payload, dict) or payload.get("typ") != kind:
            return None
        return payload


def _names(raw: object) -> tuple[str, ...] | None:
    return tuple(str(name) for name in raw) if isinstance(raw, list) else None
