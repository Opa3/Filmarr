"""Login logic: local admin, API key, sessions and OpenID Connect (Keycloak).

Everything lives in the settings sections ``auth`` (hashes and the session key, encrypted at
rest), ``oidc`` and ``roles``. There is one local admin account, sessions are signed cookies.
"""

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from filmarr.core.auth.passwords import check_password_policy, hash_password, verify_password
from filmarr.core.auth.principal import API_KEY_PRINCIPAL_NAME, AuthMethod, Principal
from filmarr.core.auth.roles import (
    SESSION_ROLES_MAX_BYTES,
    keycloak_role,
    names_for_session,
    relevant_names,
)
from filmarr.core.auth.throttle import LoginThrottle
from filmarr.core.auth.tokens import OidcFlow, Session, TokenCodec
from filmarr.core.roles import Role
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.auth import (
    AuthSettings,
    OidcSettings,
    RoleMapping,
    RolesSettings,
)
from filmarr.integrations.base import IntegrationError, ServiceStatus
from filmarr.integrations.identity.base import (
    IdentityClaims,
    IdentityProvider,
    IdentityTokenError,
)
from filmarr.logging import register_secret

logger = logging.getLogger(__name__)

ProviderFactory = Callable[[OidcSettings], IdentityProvider]

RESET_FILE_NAME = "reset-login"
"""Creating ``/config/reset-login`` and restarting removes the admin password."""

FRESH_LOGIN_SECONDS = 10 * 60

_SETUP_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_USERNAME_MAX_LENGTH = 64


class AuthError(Exception):
    """Base class. Messages are safe to show and never contain what was typed."""


class InvalidCredentialsError(AuthError):
    def __init__(self) -> None:
        super().__init__("user name or password is wrong")


class LoginThrottledError(AuthError):
    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after
        super().__init__(f"too many failed attempts, try again in {retry_after} s")


class SetupRequiredError(AuthError):
    def __init__(self) -> None:
        super().__init__("the admin account is not set up yet")


class SetupDoneError(AuthError):
    def __init__(self) -> None:
        super().__init__("the admin account is already set up")


class InvalidSetupCodeError(AuthError):
    def __init__(self) -> None:
        super().__init__("the setup code is wrong (see the log of Filmarr)")


class InvalidInputError(AuthError):
    """A new user name or password does not meet the rules. ``field`` names the input."""

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"{field}: {reason}")


class LockoutError(AuthError):
    """The change would end the access of the person who asks for it."""

    def __init__(self) -> None:
        super().__init__("with these mappings your own account would lose its access")


class OidcLoginError(AuthError):
    """Login via the provider failed. ``code`` goes to the login page as ``?error=oidc_<code>``."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def safe_next_path(value: str | None) -> str:
    """Only paths on this site, so a login link cannot send anyone elsewhere."""
    if (
        not value
        or not value.startswith("/")
        or value.startswith(("//", "/\\"))
        or any(char in value for char in "\\\r\n\t")
        or value.startswith("/api/")
    ):
        return "/"
    return value


class AuthService:
    def __init__(
        self,
        store: SettingsStore,
        provider_factory: ProviderFactory,
        *,
        config_dir: Path | None = None,
        throttle: LoginThrottle | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self.provider_factory = provider_factory
        """Builds the login provider from the settings. Tests replace it to simulate Keycloak."""
        self._config_dir = config_dir
        self._throttle = throttle or LoginThrottle()
        self._clock = clock
        # One password check at a time: bounds memory (scrypt) and keeps the throttle exact.
        self._password_lock = asyncio.Lock()
        self._setup_code: str | None = None
        self._codec: TokenCodec | None = None
        self._codec_key: str | None = None

    # ------------------------------------------------------------------------------ start

    async def start(self) -> None:
        """Run once after the settings are loaded."""
        if self._config_dir is not None:
            await self._apply_reset_file(self._config_dir / RESET_FILE_NAME)
        if self._auth.session_key is None:
            await self._store.update(AuthSettings, {"session_key": TokenCodec.generate_key()})
        if self.setup_required:
            self._setup_code = _new_setup_code()
            logger.warning(
                "No admin account is set up yet. Open Filmarr in the browser and enter this "
                "setup code: %s",
                format_setup_code(self._setup_code),
            )

    async def _apply_reset_file(self, path: Path) -> None:
        try:
            await asyncio.to_thread(path.unlink)
        except FileNotFoundError:
            return
        except OSError:
            logger.error("%s exists but cannot be deleted, the login is NOT reset", path)
            return
        await self._store.update(
            AuthSettings, {"admin_password_hash": None, "session_key": TokenCodec.generate_key()}
        )
        logger.warning("Login reset via %s: the admin account has to be set up again", path)

    # ---------------------------------------------------------------------------- state

    @property
    def _auth(self) -> AuthSettings:
        return self._store.get(AuthSettings)

    @property
    def setup_required(self) -> bool:
        return self._auth.admin_password_hash is None

    @property
    def admin_username(self) -> str:
        return self._auth.admin_username

    @property
    def api_key_set(self) -> bool:
        return self._auth.api_key_hash is not None

    @property
    def oidc(self) -> OidcSettings:
        return self._store.get(OidcSettings)

    @property
    def oidc_ready(self) -> bool:
        oidc = self.oidc
        return oidc.enabled and bool(oidc.issuer_url and oidc.client_id)

    @property
    def roles(self) -> RolesSettings:
        return self._store.get(RolesSettings)

    @property
    def codec(self) -> TokenCodec:
        key = self._auth.session_key
        if key is None:
            raise RuntimeError("AuthService.start() has not run")
        plain = key.get_secret_value()
        if self._codec is None or plain != self._codec_key:
            self._codec = TokenCodec(plain, clock=self._clock)
            self._codec_key = plain
        return self._codec

    # ------------------------------------------------------------------- local account

    async def setup(self, *, code: str, username: str, password: str, client: str) -> Principal:
        username = _check_username(username)
        _check_new_password(password)
        async with self._password_lock:
            self._check_throttle(client)
            if not self.setup_required:
                raise SetupDoneError
            expected = self._setup_code or ""
            # As bytes: letters like "Ä" in a mistyped code are no code, not an error.
            if not expected or not hmac.compare_digest(
                _normalize_code(code).encode(), expected.encode()
            ):
                self._throttle.record_failure(client)
                raise InvalidSetupCodeError
            password_hash = await asyncio.to_thread(hash_password, password)
            await self._store.update(
                AuthSettings, {"admin_username": username, "admin_password_hash": password_hash}
            )
            self._setup_code = None
            self._throttle.record_success(client)
        logger.info("Admin account %s set up", username)
        return Principal(name=username, method=AuthMethod.LOCAL, role=Role.ADMIN)

    async def login(self, *, username: str, password: str, client: str) -> Principal:
        async with self._password_lock:
            self._check_throttle(client)
            auth = self._auth
            if auth.admin_password_hash is None:
                raise SetupRequiredError
            # Always verify, also for a wrong user name, so the timing reveals nothing.
            password_ok = await asyncio.to_thread(
                verify_password, password, auth.admin_password_hash.get_secret_value()
            )
            user_ok = hmac.compare_digest(
                username.strip().casefold().encode("utf-8"),
                auth.admin_username.casefold().encode("utf-8"),
            )
            if not (password_ok and user_ok):
                self._throttle.record_failure(client)
                logger.warning("Failed login from %s", client)
                raise InvalidCredentialsError
            self._throttle.record_success(client)
        logger.info("Login: %s from %s", auth.admin_username, client)
        return Principal(name=auth.admin_username, method=AuthMethod.LOCAL, role=Role.ADMIN)

    async def change_password(
        self,
        principal: Principal,
        *,
        current_password: str | None,
        new_password: str,
        client: str,
    ) -> None:
        """Set a new admin password and log out every session.

        The current password is required, except after a login via Keycloak: that way an
        admin who forgot the local password can set a new one.
        """
        _check_new_password(new_password)
        async with self._password_lock:
            self._check_throttle(client)
            stored = self._auth.admin_password_hash
            if stored is None:
                raise SetupRequiredError
            if principal.method is not AuthMethod.OIDC:
                ok = current_password is not None and await asyncio.to_thread(
                    verify_password, current_password, stored.get_secret_value()
                )
                if not ok:
                    self._throttle.record_failure(client)
                    raise InvalidCredentialsError
            password_hash = await asyncio.to_thread(hash_password, new_password)
            await self._store.update(
                AuthSettings,
                {"admin_password_hash": password_hash, "session_key": TokenCodec.generate_key()},
            )
        logger.info("Admin password changed by %s, all sessions logged out", principal.name)

    # -------------------------------------------------------------------------- API key

    async def create_api_key(self) -> str:
        """A new key, returned only this once. The old one stops working."""
        key = secrets.token_urlsafe(32)
        register_secret(key)
        await self._store.update(AuthSettings, {"api_key_hash": _api_key_hash(key)})
        logger.info("New API key created")
        return key

    async def delete_api_key(self) -> None:
        await self._store.update(AuthSettings, {"api_key_hash": None})
        logger.info("API key deleted")

    def authenticate_api_key(self, key: str) -> Principal | None:
        stored = self._auth.api_key_hash
        if stored is None or not key:
            return None
        if not hmac.compare_digest(_api_key_hash(key), stored.get_secret_value()):
            return None
        register_secret(key)
        return Principal(name=API_KEY_PRINCIPAL_NAME, method=AuthMethod.API_KEY, role=Role.ADMIN)

    # ------------------------------------------------------------------------- sessions

    def issue_session(self, principal: Principal, *, signed_in_at: int | None = None) -> Session:
        return self.codec.issue_session(principal, signed_in_at=signed_in_at)

    def renew_session(self, session: Session) -> Session:
        return self.codec.issue_session(
            session.principal, csrf_token=session.csrf_token, signed_in_at=session.signed_in_at
        )

    def encode_session(self, session: Session) -> str:
        return self.codec.encode_session(session)

    def read_session(self, token: str) -> Session | None:
        """The session in the cookie, with the role under the current settings.

        A Keycloak login gets its role from its groups and Keycloak roles on every request, so
        a change of the mappings applies at once. ``None`` if the session is invalid or its
        account may no longer log in.
        """
        session = self.codec.decode_session(token)
        if session is None:
            return None
        if session.principal.method is not AuthMethod.OIDC:
            return session
        principal = self.keycloak_principal(session.principal)
        return None if principal is None else replace(session, principal=principal)

    def keycloak_principal(self, principal: Principal) -> Principal | None:
        """``principal`` with its role under the current mappings, ``None``: it may not log in
        (any more). Also ``None`` while the login via Keycloak is switched off."""
        if not self.oidc.enabled:
            return None
        role = keycloak_role(principal.groups, principal.idp_roles, self.roles)
        return None if role is None else replace(principal, role=role)

    def is_fresh(self, session: Session) -> bool:
        """Whether Keycloak let the person in just now. A session lives on for days after
        Keycloak has locked the account, so what outlives the session (a new password, API key
        or token, who gets in) takes a new login there. A local login has no such gap."""
        if session.principal.method is not AuthMethod.OIDC:
            return True
        return self._clock() - session.signed_in_at < FRESH_LOGIN_SECONDS

    async def revoke_sessions(self) -> None:
        """Log out everywhere: a new key makes every existing session cookie invalid."""
        await self._store.update(AuthSettings, {"session_key": TokenCodec.generate_key()})
        logger.info("All sessions logged out")

    # ------------------------------------------------------------------------------ OIDC

    async def start_oidc(self, *, redirect_uri: str, next_path: str | None) -> tuple[str, str]:
        """URL of the provider's login page and the value of the flow cookie."""
        oidc = self._require_oidc()
        try:
            async with self.provider_factory(oidc) as provider:
                request = await provider.authorization_request(redirect_uri)
        except IntegrationError as exc:
            logger.warning("Login via %s not possible: %s", oidc.provider_name, exc)
            raise OidcLoginError("unavailable", str(exc)) from None
        flow = OidcFlow(
            state=request.state,
            nonce=request.nonce,
            code_verifier=request.code_verifier,
            next_path=safe_next_path(next_path),
        )
        return request.url, self.codec.encode_oidc_flow(flow)

    async def finish_oidc(
        self, *, code: str, state: str, flow_token: str | None, redirect_uri: str
    ) -> tuple[Principal, str, IdentityClaims]:
        """The logged-in user, the path to continue on and what Keycloak says about them."""
        oidc = self._require_oidc()
        flow = self.codec.decode_oidc_flow(flow_token) if flow_token else None
        if flow is None or not hmac.compare_digest(flow.state.encode(), state.encode()):
            raise OidcLoginError("state", "the login took too long or was started elsewhere")
        try:
            async with self.provider_factory(oidc) as provider:
                claims = await provider.complete(
                    code=code,
                    redirect_uri=redirect_uri,
                    nonce=flow.nonce,
                    code_verifier=flow.code_verifier,
                )
        except IdentityTokenError as exc:
            logger.warning("Login via %s refused: %s", oidc.provider_name, exc)
            raise OidcLoginError("token", str(exc)) from None
        except IntegrationError as exc:
            logger.warning("Login via %s failed: %s", oidc.provider_name, exc)
            raise OidcLoginError("unavailable", str(exc)) from None

        groups, idp_roles = relevant_names(self.roles)
        principal = self.keycloak_principal(
            Principal(
                name=claims.username,
                method=AuthMethod.OIDC,
                role=Role.ADMIN,  # replaced by the role the mappings give, or refused
                groups=names_for_session(claims.groups, groups),
                idp_roles=names_for_session(
                    claims.roles, idp_roles, max_bytes=SESSION_ROLES_MAX_BYTES
                ),
            )
        )
        if principal is None:
            logger.warning(
                "Login via %s refused for %s: no group or role is mapped to a role of Filmarr",
                oidc.provider_name,
                claims.username,
            )
            raise OidcLoginError("forbidden", "this account has no access to Filmarr")
        logger.info("Login via %s: %s (%s)", oidc.provider_name, claims.username, principal.role)
        return principal, flow.next_path, claims

    async def oidc_logout_url(self, post_logout_redirect_uri: str) -> str | None:
        """Where the browser logs out at the provider too (RP-initiated logout), ``None`` if
        the provider has no such page or cannot be reached."""
        if not self.oidc_ready:
            return None
        try:
            async with self.provider_factory(self.oidc) as provider:
                return await provider.logout_url(post_logout_redirect_uri)
        except IntegrationError as exc:
            logger.info("No logout at %s: %s", self.oidc.provider_name, exc)
            return None

    async def update_oidc(self, changes: Mapping[str, Any]) -> OidcSettings:
        return await self._store.update(OidcSettings, changes)

    async def test_oidc(self, changes: Mapping[str, Any] | None = None) -> ServiceStatus:
        """Check the provider: with the saved settings, or with ``changes`` from a form that is
        not saved yet (a secret that is left out is the stored one)."""
        oidc = self._store.preview(OidcSettings.section, changes or {})
        assert isinstance(oidc, OidcSettings)  # noqa: S101 - narrows the type for mypy
        missing = [name for name in ("issuer_url", "client_id") if not getattr(oidc, name)]
        if missing:
            return ServiceStatus(
                ok=False, message=f"{oidc.provider_name}: {', '.join(missing)} missing"
            )
        async with self.provider_factory(oidc) as provider:
            return await provider.test()

    async def update_role_mappings(
        self, mappings: Sequence[RoleMapping], *, by: Principal
    ) -> RolesSettings:
        """Replace who gets in via Keycloak. Applies to open sessions with their next request.

        Refused with ``LockoutError`` if ``by`` is logged in via Keycloak and would not be an
        admin any more: nobody removes their own access by accident.
        """
        changes = {"mappings": tuple(mappings)}
        if by.method is AuthMethod.OIDC:
            after = self._store.preview(RolesSettings.section, changes)
            assert isinstance(after, RolesSettings)  # noqa: S101 - narrows the type for mypy
            if keycloak_role(by.groups, by.idp_roles, after) is not Role.ADMIN:
                raise LockoutError
        return await self._store.update(RolesSettings, changes)

    def _require_oidc(self) -> OidcSettings:
        if not self.oidc_ready:
            raise OidcLoginError("disabled", "login via OpenID Connect is not set up")
        return self.oidc

    # ---------------------------------------------------------------------------- helpers

    def _check_throttle(self, client: str) -> None:
        retry_after = self._throttle.retry_after(client)
        if retry_after is not None:
            raise LoginThrottledError(retry_after)


def _api_key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _new_setup_code() -> str:
    return "".join(secrets.choice(_SETUP_CODE_ALPHABET) for _ in range(12))


def _normalize_code(code: str) -> str:
    return "".join(char for char in code.upper() if char.isalnum())


def format_setup_code(code: str) -> str:
    return "-".join(code[index : index + 4] for index in range(0, len(code), 4))


def _check_username(username: str) -> str:
    username = username.strip()
    if not username:
        raise InvalidInputError("username", "must not be empty")
    if len(username) > _USERNAME_MAX_LENGTH:
        raise InvalidInputError("username", f"at most {_USERNAME_MAX_LENGTH} characters")
    if any(not char.isprintable() for char in username):
        raise InvalidInputError("username", "must not contain control characters")
    return username


def _check_new_password(password: str) -> None:
    try:
        check_password_policy(password)
    except ValueError as exc:
        raise InvalidInputError("password", str(exc)) from None
