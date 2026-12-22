"""Who is making a request."""

from dataclasses import dataclass
from enum import StrEnum

from filmarr.core.roles import Role


class AuthMethod(StrEnum):
    LOCAL = "local"
    """Local admin account (emergency access if Keycloak is down)."""
    OIDC = "oidc"
    """Keycloak or another OpenID Connect provider."""
    API_KEY = "api_key"
    """Scripts and other services, header ``X-Api-Key``."""


API_KEY_PRINCIPAL_NAME = "api"
"""Name recorded for requests made with the API key."""


@dataclass(frozen=True, slots=True)
class Principal:
    name: str
    """Login name, as it appears in the history (``user:<name>``)."""
    method: AuthMethod
    role: Role
    """Local admin and API key are always ``admin``. For Keycloak logins the mappings in the
    settings section ``roles`` decide, worked out again on every request."""
    groups: tuple[str, ...] | None = None
    """Groups from Keycloak. ``None`` for other logins."""
    idp_roles: tuple[str, ...] | None = None
    """Realm roles and roles of the Filmarr client from Keycloak. ``None`` for other logins."""

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    @property
    def actor(self) -> str:
        """How this principal is named in the history."""
        return f"user:{self.name}"
