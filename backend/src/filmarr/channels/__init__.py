"""The channels of the notifications, one module per channel.

Each module offers ``build(tools: ChannelTools) -> Channel`` and is found by itself
(``filmarr.discovery``), so a further channel (Hermes, FP-13) is one more file here and nothing
else changes. A channel decides by itself whether and what it sends for an event
(``core/notifications/channel.py``).

The channels of the admins (e-mail, Matrix, ntfy, webhook, Web Push) share ``AdminChannel``:
a section of their own with the switch "Verwenden" and the groups chosen on the page of the
notifications, and a test that sends a real message.

Like ``connections.py``, this package builds adapters (``integrations/notify``); the rest of
Filmarr reaches the channels only through ``ChannelSet``.
"""

import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.context import AppContext
from filmarr.core.notifications.catalog import Language
from filmarr.core.notifications.channel import ADMINS, Channel, Delivery, Look
from filmarr.core.notifications.messages import link_base, message_for_test
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections._channel import ChannelSettings
from filmarr.core.settings.sections.general import GeneralSettings
from filmarr.core.settings.sections.notifications import EmailSettings, NotificationSettings
from filmarr.db.base import utcnow
from filmarr.db.models.events import Event
from filmarr.discovery import submodules
from filmarr.integrations.base import IntegrationError, ServiceStatus
from filmarr.integrations.notify.base import Mailer, Notification
from filmarr.integrations.notify.smtp import SmtpMailer
from filmarr.logging import redact


class ChannelIncompleteError(IntegrationError):
    """A channel is switched on, but something it needs is not filled in."""


def smtp_mailer(settings: EmailSettings) -> Mailer:
    return SmtpMailer(
        settings.host,
        settings.port,
        security=settings.security,
        sender=settings.sender,
        username=settings.username,
        password=settings.password.get_secret_value() if settings.password else None,
    )


@dataclass(eq=False)
class ChannelTools:
    """What the channels build their adapters with. Tests replace ``transport`` and ``mailer``
    on the running application: ``context.service(channel_set).tools``."""

    settings: SettingsStore
    session_factory: async_sessionmaker[AsyncSession]
    transport: httpx.AsyncBaseTransport | None = None
    """For the HTTP channels. ``None``: the real network."""
    mailer: Callable[[EmailSettings], Mailer] = field(default=smtp_mailer)
    clock: Callable[[], datetime] = field(default=utcnow)

    def language(self) -> Language:
        return self.settings.get(NotificationSettings).language

    def base_url(self) -> str:
        return link_base(self.settings.get(GeneralSettings).public_url)


class AdminChannel[S: ChannelSettings](ABC):
    """A channel of the admins: on or off, reports the groups chosen for it.

    A subclass names its section and delivers one message; ``deliveries`` and ``test`` follow
    from that. One that sends to several recipients (Web Push) overrides ``recipients``.
    """

    name: ClassVar[str]
    settings_class: ClassVar[type[ChannelSettings]]

    def __init__(self, tools: ChannelTools) -> None:
        self.tools = tools

    def current(self) -> S:
        section = self.tools.settings.section(self.settings_class.section)
        return section  # type: ignore[return-value]

    def preview(self, changes: dict[str, Any]) -> S:
        """The section with the values of a form, saved or not."""
        return self.tools.settings.preview(self.settings_class.section, changes)  # type: ignore[return-value]

    @abstractmethod
    def missing(self, settings: S) -> list[str]:
        """Fields the channel needs and that are empty."""

    async def unready(self, settings: S, session: AsyncSession) -> list[str]:
        """What keeps the channel from sending: the empty fields, for Web Push also "no device".
        Shown on the page while the channel is switched on."""
        return self.missing(settings)

    @abstractmethod
    async def deliver(self, settings: S, notification: Notification) -> None:
        """Send one message to the admins. Raises ``IntegrationError``."""

    def _check(self, settings: S) -> None:
        missing = self.missing(settings)
        if missing:
            raise ChannelIncompleteError(f"{self.name}: not filled in: {', '.join(missing)}")

    async def recipients(
        self, settings: S, notification: Notification, session: AsyncSession
    ) -> list[Delivery]:
        async def send() -> None:
            self._check(settings)
            await self.deliver(settings, notification)

        return [Delivery(ADMINS, notification.title, send)]

    # --- Channel -------------------------------------------------------------------------

    async def wants(self, event: Event, look: Look) -> bool:
        settings = self.current()
        return (
            settings.enabled and look.message is not None and look.message.group in settings.groups
        )

    async def deliveries(self, event: Event, look: Look) -> Sequence[Delivery]:
        if look.message is None or not await self.wants(event, look):
            return []
        return await self.recipients(self.current(), look.message, look.session)

    # --- Settings page -------------------------------------------------------------------

    async def test(self, settings: S) -> ServiceStatus:
        """Send a real test message with these values, saved or not."""
        notification = message_for_test(
            language=self.tools.language(), base_url=self.tools.base_url()
        )
        try:
            self._check(settings)
            await self.deliver(settings, notification)
        except IntegrationError as exc:
            return ServiceStatus(ok=False, message=redact(str(exc)))
        return ServiceStatus(ok=True, message=f"{self.name}: test message sent")


def _build_all(tools: ChannelTools) -> list[Channel]:
    channels: list[Channel] = []
    names: dict[str, str] = {}
    for module in submodules(sys.modules[__name__]):
        build = getattr(module, "build", None)
        if not callable(build):
            raise TypeError(f"{module.__name__} offers no build(tools)")
        channel = build(tools)
        if not isinstance(channel, Channel):
            raise TypeError(f"{module.__name__}.build returned {channel!r}, not a Channel")
        if channel.name in names:
            raise TypeError(
                f"channel {channel.name!r} is built twice: {names[channel.name]} and "
                f"{module.__name__}"
            )
        names[channel.name] = module.__name__
        channels.append(channel)
    return channels


class ChannelSet:
    """All channels of the running application (``context.service(channel_set)``)."""

    def __init__(self, tools: ChannelTools) -> None:
        self.tools = tools
        self.channels: list[Channel] = _build_all(tools)

    def all(self) -> Sequence[Channel]:
        return self.channels

    def admin_channels(self) -> list[AdminChannel[Any]]:
        """The channels of the page of the notifications, in the order shown there."""
        found = [channel for channel in self.channels if isinstance(channel, AdminChannel)]
        return sorted(
            found,
            key=lambda channel: ORDER.index(channel.name) if channel.name in ORDER else len(ORDER),
        )

    def admin_channel(self, name: str) -> AdminChannel[Any] | None:
        return next((channel for channel in self.admin_channels() if channel.name == name), None)


ORDER = ("push", "email", "matrix", "ntfy", "webhook")
"""Order of the channels on the page; one that is not named here comes last."""


def channel_set(context: AppContext) -> ChannelSet:
    """The one ``ChannelSet`` of the application, as a service of the ``AppContext``."""
    return ChannelSet(ChannelTools(context.settings_store, context.session_factory))
