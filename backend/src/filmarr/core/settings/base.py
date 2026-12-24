"""What every settings section is built from.

One class per section, each in its own module under ``core/settings/sections/``. A field of
type ``SecretStr | None`` is a secret: it is encrypted at rest, masked in logs and never
returned by the API. Adding a field or a section needs no migration, only a default.
"""

from collections.abc import Mapping
from typing import Annotated, Any, ClassVar, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, SecretStr


def _base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    if value and not value.startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return value


def _stripped(value: str) -> str:
    return value.strip()


BaseUrl = Annotated[str, AfterValidator(_base_url)]
"""An address, empty while it is not configured. Stored without a trailing slash."""

TrimmedStr = Annotated[str, AfterValidator(_stripped)]


class SettingsSection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    section: ClassVar[str]
    """Prefix of the keys in the ``settings`` table, and the name in the API."""

    exposed: ClassVar[bool] = False
    """Whether the general settings API (``/api/v1/settings/<section>``) shows and changes this
    section. Off unless a section says otherwise, so values that are not meant for a form
    (password hashes, signing keys) can never become readable or editable by accident. Such
    sections get routes of their own."""

    secret_destinations: ClassVar[Mapping[str, tuple[str, ...]]] = {}
    """For each secret that is sent to a server the user enters: the fields that decide which
    server that is, the address first. When they lead to another server, the stored secret does
    not go along (``core/settings/destinations.py``)."""

    @classmethod
    def secret_fields(cls) -> frozenset[str]:
        return frozenset(
            name
            for name, field in cls.model_fields.items()
            if field.annotation is SecretStr or SecretStr in get_args(field.annotation)
        )

    def public_dump(self) -> dict[str, Any]:
        """The section as the API may show it.

        Secrets are left out. In their place ``<field>_set`` tells whether a value is stored.
        """
        secrets = self.secret_fields()
        public: dict[str, Any] = self.model_dump(mode="json", exclude=set(secrets))
        for name in sorted(secrets):
            public[f"{name}_set"] = getattr(self, name) is not None
        return public
