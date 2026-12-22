"""Web Push to the browsers the admins subscribed on the page of the notifications.

Filmarr has only admins, so every subscribed device gets the messages of this channel. The
key pair for VAPID is created when it is first needed and kept in the section ``vapid`` (the
private value encrypted like every secret, never readable through the API).
"""

import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.channels import AdminChannel, ChannelTools
from filmarr.core.notifications.channel import Delivery, RecipientGoneError
from filmarr.core.notifications.messages import message_for_test
from filmarr.core.settings.sections.notifications import (
    EmailSettings,
    PushSettings,
    VapidSettings,
)
from filmarr.db.models.notifications import PushSubscription
from filmarr.integrations.base import IntegrationError, ServiceStatus
from filmarr.integrations.notify.base import URGENT_GROUPS, Notification
from filmarr.integrations.notify.webpush import (
    InvalidSubscriptionError,
    PushMessage,
    SubscriptionGoneError,
    VapidKeys,
    WebPushSender,
    check_endpoint,
    check_keys,
)
from filmarr.logging import redact

logger = logging.getLogger(__name__)

FALLBACK_SUBJECT = "mailto:filmarr@localhost"
MAX_ERROR = 500


class InvalidDeviceError(ValueError):
    """The subscription of a browser is unusable: not a known push service, or broken keys."""


@dataclass(frozen=True, slots=True)
class NewSubscription:
    """What the browser hands over after ``pushManager.subscribe``."""

    endpoint: str
    p256dh: str
    auth: str
    device: str
    login: str


class PushChannel(AdminChannel[PushSettings]):
    name = "push"
    settings_class = PushSettings

    def __init__(self, tools: ChannelTools) -> None:
        super().__init__(tools)
        self._key_lock = asyncio.Lock()

    # --- Keys ----------------------------------------------------------------------------

    async def keys(self) -> VapidKeys:
        """The key pair, created and stored if there is none yet."""
        async with self._key_lock:
            stored = self.tools.settings.get(VapidSettings)
            if stored.private_key is not None:
                return VapidKeys.from_private(stored.private_key.get_secret_value())
            keys = VapidKeys.generate()
            await self.tools.settings.update(
                VapidSettings,
                {"private_key": keys.private_value, "public_key": keys.public_key},
            )
            logger.info("Created the key pair for Web Push")
            return keys

    def subject(self) -> str:
        """Contact for the push services (``sub`` of the JWT): Filmarr's HTTPS address, else
        the sender of the mails. Apple refuses messages without one."""
        base = self.tools.base_url()
        if base.startswith("https://"):
            return base
        sender = self.tools.settings.get(EmailSettings).sender
        return f"mailto:{sender}" if sender else FALLBACK_SUBJECT

    # --- Devices -------------------------------------------------------------------------

    async def subscribe(self, session: AsyncSession, new: NewSubscription) -> PushSubscription:
        """Add a device, or renew it if the browser subscribes again. The caller commits.

        Raises ``InvalidDeviceError`` for an endpoint that is not a known push service or keys
        that do not fit.
        """
        try:
            check_endpoint(new.endpoint)
            check_keys(new.p256dh, new.auth)
        except InvalidSubscriptionError as exc:
            raise InvalidDeviceError(str(exc)) from exc
        device = await session.scalar(
            select(PushSubscription).where(PushSubscription.endpoint == new.endpoint)
        )
        if device is None:
            device = PushSubscription(endpoint=new.endpoint)
            session.add(device)
        device.p256dh = new.p256dh
        device.auth = new.auth
        device.device = new.device.strip()[:255]
        device.login = new.login[:255]
        device.last_error = None
        await session.flush()
        return device

    @staticmethod
    async def devices(session: AsyncSession) -> list[PushSubscription]:
        return list(
            (await session.scalars(select(PushSubscription).order_by(PushSubscription.id))).all()
        )

    # --- Sending -------------------------------------------------------------------------

    def missing(self, settings: PushSettings) -> list[str]:
        return []

    async def unready(self, settings: PushSettings, session: AsyncSession) -> list[str]:
        return [] if await self.devices(session) else ["devices"]

    def _message(self, notification: Notification) -> PushMessage:
        return PushMessage(
            title=notification.title,
            body=notification.message,
            url=notification.path,
            tag=notification.key,
        )

    async def _send_to(
        self, session: AsyncSession, device: PushSubscription, notification: Notification
    ) -> None:
        sender = WebPushSender(await self.keys(), self.subject(), transport=self.tools.transport)
        try:
            await sender.send(
                device.endpoint,
                device.p256dh,
                device.auth,
                self._message(notification),
                now=self.tools.clock(),
                urgency="high" if notification.group in URGENT_GROUPS else "normal",
            )
        except (SubscriptionGoneError, InvalidSubscriptionError) as exc:
            logger.info("Web Push: removed the device %s, it is no longer subscribed", device.id)
            await session.delete(device)
            raise RecipientGoneError(str(exc)) from exc
        except IntegrationError as exc:
            device.last_error = redact(str(exc))[:MAX_ERROR]
            raise
        finally:
            await sender.aclose()
        device.last_success_at = self.tools.clock()
        device.last_error = None

    async def recipients(
        self, settings: PushSettings, notification: Notification, session: AsyncSession
    ) -> list[Delivery]:
        deliveries = []
        for device in await self.devices(session):

            async def send(device: PushSubscription = device) -> None:
                await self._send_to(session, device, notification)

            deliveries.append(Delivery(f"device:{device.id}", notification.title, send))
        return deliveries

    async def deliver(self, settings: PushSettings, notification: Notification) -> None:
        status = await self._to_all(notification)
        if not status.ok:
            raise IntegrationError(status.message)

    async def test(self, settings: PushSettings) -> ServiceStatus:
        """A test message to every subscribed device, whether the channel is on or not."""
        return await self._to_all(
            message_for_test(language=self.tools.language(), base_url=self.tools.base_url())
        )

    async def _to_all(self, notification: Notification) -> ServiceStatus:
        sent = 0
        errors: list[str] = []
        async with self.tools.session_factory() as session:
            devices = await self.devices(session)
            if not devices:
                return ServiceStatus(ok=False, message="push: no device subscribed")
            for device in devices:
                try:
                    await self._send_to(session, device, notification)
                except (RecipientGoneError, IntegrationError) as exc:
                    errors.append(redact(str(exc)))
                else:
                    sent += 1
            await session.commit()
        message = f"push: sent to {sent} of {len(devices)} devices"
        if errors:
            message += f" ({errors[0]})"
        return ServiceStatus(ok=sent > 0, message=message)


def build(tools: ChannelTools) -> PushChannel:
    return PushChannel(tools)
