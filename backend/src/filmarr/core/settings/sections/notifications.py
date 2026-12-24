"""Notifications: the language of the messages, one section per channel, and the key pair for
Web Push (``docs/benachrichtigungen.md``).

Every channel section has ``enabled`` (the switch "Verwenden") and ``groups`` (what the channel
reports), from ``ChannelSettings``. A channel with rules of its own (Hermes) has a section of
its own elsewhere.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, ClassVar

from pydantic import AfterValidator, Field, SecretStr

from filmarr.core.notifications.catalog import Language
from filmarr.core.settings.base import BaseUrl, SettingsSection, TrimmedStr
from filmarr.core.settings.sections._channel import ChannelSettings
from filmarr.integrations.notify.base import SmtpSecurity


def _address(value: str) -> str:
    value = value.strip()
    if value and (value.count("@") != 1 or value.startswith("@") or value.endswith("@")):
        raise ValueError("not an e-mail address")
    if any(char.isspace() or char in ",;<>" for char in value):
        raise ValueError("not an e-mail address")
    return value


def _addresses(value: str) -> str:
    parts = [part.strip() for part in value.replace(";", ",").split(",")]
    return ", ".join(_address(part) for part in parts if part)


EmailAddress = Annotated[str, AfterValidator(_address)]
EmailAddresses = Annotated[str, AfterValidator(_addresses)]
"""Addresses separated by commas, stored as ``a@x, b@y``."""


class NotificationSettings(SettingsSection):
    """What applies to all channels. The links in the messages use ``general.public_url``."""

    section: ClassVar[str] = "notifications"
    exposed: ClassVar[bool] = True

    language: Language = Language.DE
    """Language of the titles and texts of the messages."""


class EmailSettings(ChannelSettings):
    """Every message as a mail to the admin addresses."""

    section: ClassVar[str] = "email"
    exposed: ClassVar[bool] = True
    secret_destinations: ClassVar[Mapping[str, tuple[str, ...]]] = {
        "password": ("host", "port", "security")
    }

    host: TrimmedStr = ""
    port: int = Field(default=587, ge=1, le=65535)
    security: SmtpSecurity = SmtpSecurity.STARTTLS
    username: TrimmedStr = ""
    """Empty: the server accepts mail without a login."""
    password: SecretStr | None = None
    sender: EmailAddress = ""
    """Sender address, for example ``filmarr@example.org``."""
    to: EmailAddresses = ""
    """Admin addresses, separated by commas."""


class MatrixSettings(ChannelSettings):
    section: ClassVar[str] = "matrix"
    exposed: ClassVar[bool] = True
    secret_destinations: ClassVar[Mapping[str, tuple[str, ...]]] = {
        "access_token": ("homeserver_url",)
    }

    homeserver_url: BaseUrl = ""
    """For example ``https://matrix.example.org``."""
    room: TrimmedStr = ""
    """Room ID (``!abc:example.org``) or alias (``#filmarr:example.org``). The account of the
    token must have joined the room."""
    access_token: SecretStr | None = None
    """Access token of the account that posts (best a bot account of its own)."""


class NtfySettings(ChannelSettings):
    section: ClassVar[str] = "ntfy"
    exposed: ClassVar[bool] = True
    secret_destinations: ClassVar[Mapping[str, tuple[str, ...]]] = {"token": ("url",)}

    url: BaseUrl = "https://ntfy.sh"
    topic: TrimmedStr = ""
    token: SecretStr | None = None
    """Access token for a protected topic. Empty for a public topic."""


class WebhookFormat(StrEnum):
    JSON = "json"
    """Filmarr's own JSON (event, group, title, message, link)."""
    DISCORD = "discord"
    """A Discord webhook: the message as ``content``."""


class WebhookSettings(ChannelSettings):
    section: ClassVar[str] = "webhook"
    exposed: ClassVar[bool] = True

    url: SecretStr | None = None
    """Address the message is posted to. Secret, because webhook addresses (Discord) contain
    their token."""
    format: WebhookFormat = WebhookFormat.JSON


class PushSettings(ChannelSettings):
    """Web Push to the browsers the admins subscribe on the page of the notifications."""

    section: ClassVar[str] = "push"
    exposed: ClassVar[bool] = True


class VapidSettings(SettingsSection):
    """Filmarr's own key pair for Web Push, created when it is first needed.

    Not exposed: managed only by ``filmarr/channels/push.py``. A new key pair would make every
    browser subscribe again, and the private key is never readable through the API.
    """

    section: ClassVar[str] = "vapid"

    private_key: SecretStr | None = None
    """Private value of the P-256 key, base64url."""
    public_key: str = ""
    """Public key, base64url, as the browsers get it."""
