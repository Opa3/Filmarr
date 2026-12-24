"""Login: local admin, API key, session key, Keycloak and who is an admin.

None of these sections is exposed through the general settings API. They are managed through
``/api/v1/auth``, which knows what may be shown and what belongs together.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, ClassVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, model_validator

from filmarr.core.roles import Role
from filmarr.core.settings.base import BaseUrl, SettingsSection, TrimmedStr


class AuthSettings(SettingsSection):
    """Local admin login, API key and the key that signs the session cookies."""

    section: ClassVar[str] = "auth"

    admin_username: TrimmedStr = "admin"
    admin_password_hash: SecretStr | None = None
    """scrypt hash of the local admin password. Not set: the first start is not finished."""
    api_key_hash: SecretStr | None = None
    """SHA-256 of the API key. The key itself is shown once, when it is created."""
    session_key: SecretStr | None = None
    """Fernet key for the session cookies. A new one logs out every session."""


class OidcSettings(SettingsSection):
    """Login via Keycloak (any OpenID Connect provider works)."""

    section: ClassVar[str] = "oidc"
    secret_destinations: ClassVar[Mapping[str, tuple[str, ...]]] = {
        "client_secret": ("issuer_url",)
    }

    enabled: bool = False
    issuer_url: BaseUrl = ""
    """For Keycloak ``https://<host>/realms/<realm>``."""
    client_id: TrimmedStr = ""
    client_secret: SecretStr | None = None
    """Empty for a public client. PKCE is used either way."""
    provider_name: TrimmedStr = "Keycloak"
    """Shown on the login button."""
    username_claim: TrimmedStr = "preferred_username"
    auto_redirect: bool = False
    """The login page goes straight to the provider. ``/login?local`` still shows the form."""
    logout_at_provider: bool = False
    """Logging out of Filmarr also logs out of Keycloak (RP-initiated logout). Needs the login
    page of Filmarr under "Valid post logout redirect URIs" of the client."""


class RoleSource(StrEnum):
    GROUP = "group"
    """A group in Keycloak (``groups`` claim, without the leading ``/``)."""
    ROLE = "role"
    """A realm role or a role of the Filmarr client in Keycloak."""


def _name(value: str) -> str:
    value = value.strip().strip("/")
    if not value:
        raise ValueError("the name of a group or role is needed")
    return value


class RoleMapping(BaseModel):
    """Members of this group (or holders of this Keycloak role) get this role of Filmarr."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: RoleSource = RoleSource.GROUP
    value: Annotated[str, AfterValidator(_name)] = Field(max_length=255)
    role: Role = Role.ADMIN


class RolesSettings(SettingsSection):
    """Who gets in via Keycloak, and as what.

    A mapping to admin wins over one to reader, whatever their order. An account that matches
    none does not get in, so without any mapping nobody logs in via
    Keycloak. The local admin and the API key do not depend on this.
    """

    section: ClassVar[str] = "roles"

    mappings: tuple[RoleMapping, ...] = ()

    @model_validator(mode="after")
    def _unique(self) -> "RolesSettings":
        seen: set[tuple[RoleSource, str]] = set()
        for mapping in self.mappings:
            key = (mapping.source, mapping.value)
            if key in seen:
                raise ValueError(f"{mapping.value!r} is mapped twice")
            seen.add(key)
        return self
