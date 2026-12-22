"""ntfy: a message on one topic."""

from filmarr.channels import AdminChannel, ChannelTools
from filmarr.core.settings.sections.notifications import NtfySettings
from filmarr.integrations.notify.base import Notification
from filmarr.integrations.notify.ntfy import NtfyNotifier


class NtfyChannel(AdminChannel[NtfySettings]):
    name = "ntfy"
    settings_class = NtfySettings

    def missing(self, settings: NtfySettings) -> list[str]:
        return [
            name for name, value in (("url", settings.url), ("topic", settings.topic)) if not value
        ]

    async def deliver(self, settings: NtfySettings, notification: Notification) -> None:
        async with NtfyNotifier(
            settings.url,
            settings.topic,
            token=settings.token.get_secret_value() if settings.token else None,
            transport=self.tools.transport,
        ) as notifier:
            await notifier.send(notification)


def build(tools: ChannelTools) -> NtfyChannel:
    return NtfyChannel(tools)
