"""Webhook: JSON to an address, Filmarr's own or for Discord."""

from filmarr.channels import AdminChannel, ChannelIncompleteError, ChannelTools
from filmarr.core.settings.sections.notifications import WebhookFormat, WebhookSettings
from filmarr.integrations.notify.base import Notification
from filmarr.integrations.notify.webhook import WebhookNotifier


class WebhookChannel(AdminChannel[WebhookSettings]):
    name = "webhook"
    settings_class = WebhookSettings

    def missing(self, settings: WebhookSettings) -> list[str]:
        return [] if settings.url else ["url"]

    async def deliver(self, settings: WebhookSettings, notification: Notification) -> None:
        if settings.url is None:
            raise ChannelIncompleteError(f"{self.name}: not filled in: url")
        async with WebhookNotifier(
            settings.url.get_secret_value(),
            discord=settings.format is WebhookFormat.DISCORD,
            transport=self.tools.transport,
        ) as notifier:
            await notifier.send(notification)


def build(tools: ChannelTools) -> WebhookChannel:
    return WebhookChannel(tools)
