"""Login, logout, admin account, API key, and the settings for Keycloak and who is an admin.

The paths in ``api.security.PUBLIC_API_PATHS`` work without a login, all others need one.
"""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.api.deps import AuthDep, CurrentUserDep, FreshLogin, SessionDep, SettingsStoreDep
from filmarr.api.security import (
    OIDC_FLOW_COOKIE,
    clear_oidc_flow_cookie,
    clear_session_cookies,
    client_address,
    is_secure,
    set_oidc_flow_cookie,
    set_session_cookies,
)
from filmarr.core.auth import (
    AuthError,
    AuthMethod,
    AuthService,
    InvalidCredentialsError,
    InvalidInputError,
    InvalidSetupCodeError,
    LockoutError,
    LoginThrottledError,
    OidcLoginError,
    Principal,
    Role,
    SetupDoneError,
    SetupRequiredError,
)
from filmarr.core.settings import InvalidSettingError, SettingsStore
from filmarr.core.settings.sections.auth import OidcSettings, RoleMapping, RolesSettings
from filmarr.core.settings.sections.general import GeneralSettings
from filmarr.core.users import record_login
from filmarr.db.base import utcnow
from filmarr.integrations.base import ServiceStatus
from filmarr.integrations.identity.base import IdentityClaims

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

LOGIN_PAGE = "/login"
OIDC_CALLBACK_PATH = "/api/v1/auth/oidc/callback"


# ------------------------------------------------------------------------------- models


class UserInfo(BaseModel):
    name: str
    method: AuthMethod
    role: Role

    @classmethod
    def of(cls, principal: Principal) -> "UserInfo":
        return cls(name=principal.name, method=principal.method, role=principal.role)


class LogoutResult(BaseModel):
    provider_logout_url: str | None = None
    """Send the browser here to log out of Keycloak too (setting ``logout_at_provider``)."""


class OidcLoginInfo(BaseModel):
    enabled: bool
    provider_name: str
    auto_redirect: bool


class AuthStatus(BaseModel):
    authenticated: bool
    user: UserInfo | None
    setup_required: bool
    """No admin account yet: the login page shows the setup form."""
    oidc: OidcLoginInfo


class SetupRequest(BaseModel):
    setup_code: str = Field(max_length=64)
    username: str = Field(max_length=256)
    password: str = Field(max_length=1024)


class LoginRequest(BaseModel):
    username: str = Field(max_length=256)
    password: str = Field(max_length=1024)


class PasswordChange(BaseModel):
    current_password: str | None = Field(default=None, max_length=1024)
    """Not needed after a login via Keycloak."""
    new_password: str = Field(max_length=1024)


class ApiKeyCreated(BaseModel):
    api_key: str
    """Shown only in this answer. Filmarr keeps a hash only."""


class OidcView(BaseModel):
    enabled: bool
    issuer_url: str
    client_id: str
    client_secret_set: bool
    provider_name: str
    username_claim: str
    auto_redirect: bool
    logout_at_provider: bool
    redirect_uri: str
    """Enter this in Keycloak as "Valid redirect URI"."""
    post_logout_redirect_uri: str
    """Enter this in Keycloak as "Valid post logout redirect URI" for ``logout_at_provider``."""


class OidcUpdate(BaseModel):
    """Only the fields that are sent change. ``client_secret``: empty removes it."""

    enabled: bool | None = None
    issuer_url: str | None = None
    client_id: str | None = None
    client_secret: SecretStr | None = None
    provider_name: str | None = None
    username_claim: str | None = None
    auto_redirect: bool | None = None
    logout_at_provider: bool | None = None

    def changes(self) -> dict[str, Any]:
        """What the settings store takes: left-out fields stay as they are."""
        changes = self.model_dump(exclude_unset=True)
        if "client_secret" in self.model_fields_set:
            secret = self.client_secret
            changes["client_secret"] = secret.get_secret_value() if secret else None
        return {
            key: value
            for key, value in changes.items()
            if value is not None or key == "client_secret"
        }


class RoleMappingsUpdate(BaseModel):
    mappings: list[RoleMapping] = Field(max_length=100)


class AuthSettingsView(BaseModel):
    admin_username: str
    api_key_set: bool
    oidc: OidcView
    mappings: list[RoleMapping]
    """Who gets in via Keycloak. The first match decides, no match: no access."""


class AuthErrorDetail(BaseModel):
    code: str
    message: str
    field: str | None = None
    retry_after: int | None = None


# ------------------------------------------------------------------------------ helpers


def _status(auth: AuthService, principal: Principal | None) -> AuthStatus:
    oidc = auth.oidc
    return AuthStatus(
        authenticated=principal is not None,
        user=UserInfo.of(principal) if principal else None,
        setup_required=auth.setup_required,
        oidc=OidcLoginInfo(
            enabled=auth.oidc_ready,
            provider_name=oidc.provider_name,
            auto_redirect=auth.oidc_ready and oidc.auto_redirect,
        ),
    )


def _base(request: Request, store: SettingsStore) -> str:
    """Address of Filmarr as the browser uses it: the one from the settings, else this request's."""
    return store.get(GeneralSettings).public_url or str(request.base_url).rstrip("/")


def _oidc_view(request: Request, store: SettingsStore, oidc: OidcSettings) -> OidcView:
    public: dict[str, Any] = oidc.public_dump()
    base = _base(request, store)
    return OidcView(
        **public,
        redirect_uri=f"{base}{OIDC_CALLBACK_PATH}",
        post_logout_redirect_uri=f"{base}{LOGIN_PAGE}",
    )


def _http_error(exc: AuthError) -> HTTPException:
    detail = AuthErrorDetail(code="error", message=str(exc))
    code = status.HTTP_400_BAD_REQUEST
    headers: dict[str, str] | None = None
    if isinstance(exc, InvalidCredentialsError):
        code, detail.code = status.HTTP_401_UNAUTHORIZED, "invalid_credentials"
    elif isinstance(exc, InvalidSetupCodeError):
        code, detail.code = status.HTTP_401_UNAUTHORIZED, "invalid_setup_code"
    elif isinstance(exc, LoginThrottledError):
        code, detail.code = status.HTTP_429_TOO_MANY_REQUESTS, "throttled"
        detail.retry_after = exc.retry_after
        headers = {"Retry-After": str(exc.retry_after)}
    elif isinstance(exc, SetupRequiredError):
        code, detail.code = status.HTTP_409_CONFLICT, "setup_required"
    elif isinstance(exc, SetupDoneError):
        code, detail.code = status.HTTP_409_CONFLICT, "setup_done"
    elif isinstance(exc, LockoutError):
        code, detail.code = status.HTTP_409_CONFLICT, "lockout"
    elif isinstance(exc, InvalidInputError):
        code, detail.code = status.HTTP_422_UNPROCESSABLE_CONTENT, f"invalid_{exc.field}"
        detail.field = exc.field
        detail.message = exc.reason
    return HTTPException(code, detail.model_dump(exclude_none=True), headers=headers)


async def _remember(
    session: AsyncSession, principal: Principal, claims: IdentityClaims | None = None
) -> None:
    """Keep the person in the table ``users``."""
    await record_login(
        session,
        principal,
        now=utcnow(),
        email=claims.email if claims else None,
        display_name=claims.name if claims else None,
        picture_url=claims.picture if claims else None,
    )
    await session.commit()


def _keep_session(response: Response, auth: AuthService, user: Principal, request: Request) -> None:
    """A new cookie for the caller after all sessions ended. The login is not new, so its
    age stays: a session cannot be made younger this way."""
    current = getattr(request.state, "session", None)
    session = auth.issue_session(
        user, signed_in_at=None if current is None else current.signed_in_at
    )
    set_session_cookies(response, auth, session, secure=is_secure(request))


def _login_error_redirect(code: str, *, secure: bool) -> RedirectResponse:
    response = RedirectResponse(f"{LOGIN_PAGE}?error=oidc_{code}", status.HTTP_303_SEE_OTHER)
    clear_oidc_flow_cookie(response, secure=secure)
    return response


_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": AuthErrorDetail},
    409: {"model": AuthErrorDetail},
    422: {"model": AuthErrorDetail},
    429: {"model": AuthErrorDetail},
}
_REJECTED: dict[int | str, dict[str, Any]] = {422: {"model": dict[str, str]}}
_SIGN_IN_AGAIN: dict[int | str, dict[str, Any]] = {403: {"model": AuthErrorDetail}}


# ---------------------------------------------------------------------- public routes


@router.get("/status")
async def auth_status(request: Request, auth: AuthDep) -> AuthStatus:
    """What the login page needs to know. Works without a login."""
    return _status(auth, request.state.principal)


@router.post("/setup", responses=_ERRORS)
async def setup(
    body: SetupRequest, request: Request, response: Response, auth: AuthDep, session: SessionDep
) -> AuthStatus:
    """First start: create the admin account with the setup code from the log."""
    try:
        principal = await auth.setup(
            code=body.setup_code,
            username=body.username,
            password=body.password,
            client=client_address(request),
        )
    except AuthError as exc:
        raise _http_error(exc) from None
    await _remember(session, principal)
    set_session_cookies(response, auth, auth.issue_session(principal), secure=is_secure(request))
    return _status(auth, principal)


@router.post("/login", responses=_ERRORS)
async def login(
    body: LoginRequest, request: Request, response: Response, auth: AuthDep, session: SessionDep
) -> AuthStatus:
    try:
        principal = await auth.login(
            username=body.username, password=body.password, client=client_address(request)
        )
    except AuthError as exc:
        raise _http_error(exc) from None
    await _remember(session, principal)
    set_session_cookies(response, auth, auth.issue_session(principal), secure=is_secure(request))
    return _status(auth, principal)


@router.post("/logout")
async def logout(
    request: Request, response: Response, auth: AuthDep, store: SettingsStoreDep
) -> LogoutResult:
    """Ends the session of this browser. Works without a login, so it never fails.

    After a Keycloak login, and with ``logout_at_provider``, the answer names the logout page
    of Keycloak, which sends the browser back to the login page of Filmarr afterwards.
    """
    principal: Principal | None = getattr(request.state, "principal", None)
    clear_session_cookies(response, secure=is_secure(request))
    if principal is None or principal.method is not AuthMethod.OIDC:
        return LogoutResult()
    if not auth.oidc.logout_at_provider:
        return LogoutResult()
    return LogoutResult(
        provider_logout_url=await auth.oidc_logout_url(_base(request, store) + LOGIN_PAGE)
    )


@router.get("/oidc/login", response_class=RedirectResponse, status_code=status.HTTP_303_SEE_OTHER)
async def oidc_login(
    request: Request,
    auth: AuthDep,
    store: SettingsStoreDep,
    next_path: Annotated[str | None, Query(alias="next", max_length=2048)] = None,
) -> RedirectResponse:
    """Sends the browser to Keycloak."""
    secure = is_secure(request)
    try:
        url, flow = await auth.start_oidc(
            redirect_uri=f"{_base(request, store)}{OIDC_CALLBACK_PATH}", next_path=next_path
        )
    except OidcLoginError as exc:
        return _login_error_redirect(exc.code, secure=secure)
    response = RedirectResponse(url, status.HTTP_303_SEE_OTHER)
    set_oidc_flow_cookie(response, flow, secure=secure)
    return response


@router.get(
    "/oidc/callback", response_class=RedirectResponse, status_code=status.HTTP_303_SEE_OTHER
)
async def oidc_callback(
    request: Request,
    auth: AuthDep,
    store: SettingsStoreDep,
    session: SessionDep,
    code: Annotated[str | None, Query(max_length=4096)] = None,
    state: Annotated[str | None, Query(max_length=1024)] = None,
    error: Annotated[str | None, Query(max_length=256)] = None,
) -> RedirectResponse:
    """Keycloak sends the browser back here.

    An account that no mapping makes an admin gets no session and lands on the login page with
    ``?error=oidc_forbidden``, which says "no access".
    """
    secure = is_secure(request)
    if error is not None:
        return _login_error_redirect(
            "denied" if error == "access_denied" else "provider", secure=secure
        )
    if not code or not state:
        return _login_error_redirect("state", secure=secure)
    try:
        principal, next_path, claims = await auth.finish_oidc(
            code=code,
            state=state,
            flow_token=request.cookies.get(OIDC_FLOW_COOKIE),
            redirect_uri=f"{_base(request, store)}{OIDC_CALLBACK_PATH}",
        )
    except OidcLoginError as exc:
        return _login_error_redirect(exc.code, secure=secure)
    await _remember(session, principal, claims)
    response = RedirectResponse(next_path, status.HTTP_303_SEE_OTHER)
    clear_oidc_flow_cookie(response, secure=secure)
    set_session_cookies(response, auth, auth.issue_session(principal), secure=secure)
    return response


# ------------------------------------------------------------------- protected routes


@router.get("/me")
async def me(user: CurrentUserDep) -> UserInfo:
    return UserInfo.of(user)


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**_ERRORS, **_SIGN_IN_AGAIN},
    dependencies=[FreshLogin],
)
async def change_password(
    body: PasswordChange, request: Request, response: Response, user: CurrentUserDep, auth: AuthDep
) -> None:
    """New admin password. Logs out every session, except the one making this request."""
    try:
        await auth.change_password(
            user,
            current_password=body.current_password,
            new_password=body.new_password,
            client=client_address(request),
        )
    except AuthError as exc:
        raise _http_error(exc) from None
    if user.method is not AuthMethod.API_KEY:
        _keep_session(response, auth, user, request)


@router.post("/sessions/revoke", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_sessions(
    request: Request, response: Response, user: CurrentUserDep, auth: AuthDep
) -> None:
    """Log out everywhere, except the session making this request."""
    await auth.revoke_sessions()
    if user.method is not AuthMethod.API_KEY:
        _keep_session(response, auth, user, request)


@router.post(
    "/api-key",
    status_code=status.HTTP_201_CREATED,
    responses=_SIGN_IN_AGAIN,
    dependencies=[FreshLogin],
)
async def create_api_key(_user: CurrentUserDep, auth: AuthDep) -> ApiKeyCreated:
    """Create a new API key. The old one stops working at once."""
    return ApiKeyCreated(api_key=await auth.create_api_key())


@router.delete("/api-key", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_key(_user: CurrentUserDep, auth: AuthDep) -> None:
    await auth.delete_api_key()


@router.get("/settings")
async def auth_settings(
    request: Request, _user: CurrentUserDep, auth: AuthDep, store: SettingsStoreDep
) -> AuthSettingsView:
    return AuthSettingsView(
        admin_username=auth.admin_username,
        api_key_set=auth.api_key_set,
        oidc=_oidc_view(request, store, auth.oidc),
        mappings=list(auth.roles.mappings),
    )


@router.patch("/oidc", responses={**_REJECTED, **_SIGN_IN_AGAIN}, dependencies=[FreshLogin])
async def update_oidc(
    body: OidcUpdate,
    request: Request,
    _user: CurrentUserDep,
    auth: AuthDep,
    store: SettingsStoreDep,
) -> OidcView:
    try:
        updated = await auth.update_oidc(body.changes())
    except InvalidSettingError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.errors) from None
    return _oidc_view(request, store, updated)


@router.post("/oidc/test", responses=_REJECTED)
async def test_oidc(
    _user: CurrentUserDep, auth: AuthDep, body: OidcUpdate | None = None
) -> ServiceStatus:
    """Checks the provider: issuer reachable, metadata and signing keys readable.

    Without a body the saved settings are tested. With one, the values of the form, saved or
    not; a secret that is left out is the stored one. Nothing is saved.
    """
    try:
        return await auth.test_oidc(body.changes() if body else None)
    except InvalidSettingError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.errors) from None


@router.put(
    "/roles",
    responses={**_REJECTED, **_SIGN_IN_AGAIN, 409: {"model": AuthErrorDetail}},
    dependencies=[FreshLogin],
)
async def update_role_mappings(
    body: RoleMappingsUpdate, user: CurrentUserDep, auth: AuthDep
) -> list[RoleMapping]:
    """Replace who gets in via Keycloak. Applies to open sessions with their next request: an
    account whose mapping is gone is logged out. 409 ``lockout`` if that would be the account
    making this request."""
    try:
        updated: RolesSettings = await auth.update_role_mappings(body.mappings, by=user)
    except InvalidSettingError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.errors) from None
    except AuthError as exc:
        raise _http_error(exc) from None
    return list(updated.mappings)
