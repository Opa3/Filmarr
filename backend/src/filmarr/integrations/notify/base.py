"""What the notification channels exchange with the rest of Filmarr.

A channel gets a finished ``Notification`` and delivers it. Messages are plain text; channels
that know formatting add it themselves. They never contain credentials or download links.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable


class Group(StrEnum):
    """What a message is about. People choose per channel which groups they hear about."""

    AVAILABLE = "available"
    """A film or a season arrived in Jellyfin."""
    APPROVAL = "approval"
    """A request in Seerr waits for approval."""
    ATTENTION = "attention"
    """Something needs a person: an import hangs, a download failed."""
    SERVICE = "service"
    """A service went down or is back."""
    ERROR = "error"
    """A task of Filmarr itself failed."""
    ACTIVITY = "activity"
    """Everyday steps: a request was made, a download started."""
    SUMMARY = "summary"
    """The weekly summary, once it is switched on (``core/notifications/summary.py``)."""
    TEST = "test"
    """A test message from the settings. Never chosen, always sent."""


SELECTABLE_GROUPS: tuple[Group, ...] = tuple(group for group in Group if group is not Group.TEST)
"""The groups a person can choose, in the order the settings show them."""

DEFAULT_GROUPS: tuple[Group, ...] = tuple(
    group for group in SELECTABLE_GROUPS if group is not Group.ACTIVITY
)
"""Chosen until someone changes it: everything but the everyday steps. The weekly summary is
chosen too: it has a switch of its own, which is off."""

URGENT_GROUPS = frozenset({Group.ATTENTION, Group.APPROVAL, Group.SERVICE, Group.ERROR})
"""Groups a channel that knows priorities shows as urgent."""


class SmtpSecurity(StrEnum):
    """How the connection to a mail server is protected."""

    STARTTLS = "starttls"
    """Plain connection that switches to TLS, usually port 587."""
    TLS = "tls"
    """TLS from the start, usually port 465."""
    NONE = "none"
    """No encryption, only for a mail server in the own network."""


@dataclass(frozen=True, slots=True)
class Notification:
    title: str
    message: str
    group: Group
    link: str | None = None
    """Page of Filmarr that belongs to the message, as a full address. ``None`` while Filmarr
    does not know its own address."""
    path: str | None = None
    """The same page as a path (``/system``), for Web Push: the browser knows the address."""
    event_type: str | None = None
    """Event of the history the message reports, ``None`` for a test message."""
    key: str | None = None
    """Stays the same when the same message is sent again, so a channel that can (Matrix)
    drops the repeat."""

    def plain_text(self) -> str:
        """Title, message and link as plain text, for channels without fields of their own."""
        parts = [self.title, self.message]
        if self.link:
            parts.append(self.link)
        return "\n".join(part for part in parts if part)


@runtime_checkable
class Notifier(Protocol):
    """One configured channel. The caller closes it."""

    name: str

    async def send(self, notification: Notification) -> None:
        """Deliver the message. Raises ``IntegrationError`` when it does not arrive."""
        ...

    async def aclose(self) -> None: ...


@runtime_checkable
class Mailer(Protocol):
    """A mail server."""

    async def send_mail(self, to: list[str], subject: str, body: str) -> None:
        """Raises ``IntegrationError`` when the server does not accept the mail."""
        ...
