"""Login: local admin account, API key, session cookies and Keycloak (OpenID Connect).

Details: ``docs/anmeldung.md``.
"""

from filmarr.core.auth.principal import API_KEY_PRINCIPAL_NAME, AuthMethod, Principal
from filmarr.core.auth.service import (
    AuthError,
    AuthService,
    InvalidCredentialsError,
    InvalidInputError,
    InvalidSetupCodeError,
    LockoutError,
    LoginThrottledError,
    OidcLoginError,
    ProviderFactory,
    SetupDoneError,
    SetupRequiredError,
    safe_next_path,
)
from filmarr.core.auth.throttle import LoginThrottle
from filmarr.core.auth.tokens import Session, TokenCodec
from filmarr.core.roles import Role

__all__ = [
    "API_KEY_PRINCIPAL_NAME",
    "AuthError",
    "AuthMethod",
    "AuthService",
    "InvalidCredentialsError",
    "InvalidInputError",
    "InvalidSetupCodeError",
    "LockoutError",
    "LoginThrottle",
    "LoginThrottledError",
    "OidcLoginError",
    "Principal",
    "ProviderFactory",
    "Role",
    "Session",
    "SetupDoneError",
    "SetupRequiredError",
    "TokenCodec",
    "safe_next_path",
]
