"""FastAPI dependencies shared by all routers."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.config import Settings
from filmarr.context import AppContext
from filmarr.core.auth import AuthService, Principal, Session
from filmarr.core.crypto import SecretCipher
from filmarr.core.settings import SettingsStore
from filmarr.jobs import JobQueue


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


def get_context(request: Request) -> AppContext:
    """What the parts of the application share, see ``filmarr.context``."""
    context: AppContext = request.app.state.context
    return context


def get_jobs(request: Request) -> JobQueue:
    jobs: JobQueue = request.app.state.jobs
    return jobs


def get_settings_store(request: Request) -> SettingsStore:
    store: SettingsStore = request.app.state.settings_store
    return store


def get_cipher(request: Request) -> SecretCipher:
    cipher: SecretCipher = request.app.state.cipher
    return cipher


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
"""Process configuration from the environment. The settings of the web UI: ``SettingsStoreDep``."""
SessionDep = Annotated[AsyncSession, Depends(get_session)]
ContextDep = Annotated[AppContext, Depends(get_context)]
JobsDep = Annotated[JobQueue, Depends(get_jobs)]
SettingsStoreDep = Annotated[SettingsStore, Depends(get_settings_store)]
CipherDep = Annotated[SecretCipher, Depends(get_cipher)]


api_key_scheme = APIKeyHeader(
    name="X-Api-Key",
    auto_error=False,
    description="API key from Settings > Sign-in. The browser uses the session cookie instead.",
)
"""Documents the API key in OpenAPI. Checking happens in ``api.security.AuthMiddleware``."""


def get_auth(request: Request) -> AuthService:
    auth: AuthService = request.app.state.auth
    return auth


def current_user(
    request: Request, _api_key: Annotated[str | None, Security(api_key_scheme)] = None
) -> Principal:
    """The logged-in admin. Tests without a login override this dependency."""
    principal: Principal | None = getattr(request.state, "principal", None)
    if principal is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not logged in")
    return principal


AuthDep = Annotated[AuthService, Depends(get_auth)]
CurrentUserDep = Annotated[Principal, Depends(current_user)]


def fresh_login(request: Request, auth: AuthDep) -> None:
    """403 ``sign_in_again`` when the login via Keycloak is older than a few minutes
    (``AuthService.is_fresh``). The web UI then offers to sign in again."""
    session: Session | None = getattr(request.state, "session", None)
    if session is not None and not auth.is_fresh(session):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "sign_in_again", "message": "sign in via Keycloak again for this"},
        )


FreshLogin = Depends(fresh_login)
"""For what outlives a session, in ``dependencies`` of the route."""
