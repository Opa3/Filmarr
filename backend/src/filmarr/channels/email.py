"""E-mail to the admin addresses."""

from filmarr.channels import AdminChannel, ChannelTools
from filmarr.core.settings.sections.notifications import EmailSettings
from filmarr.integrations.notify.base import Notification
from filmarr.integrations.notify.smtp import EmailNotifier


class EmailChannel(AdminChannel[EmailSettings]):
    name = "email"
    settings_class = EmailSettings

    def missing(self, settings: EmailSettings) -> list[str]:
        return [
            name
            for name, value in (
                ("host", settings.host),
                ("sender", settings.sender),
                ("to", settings.to),
            )
            if not value
        ]

    async def deliver(self, settings: EmailSettings, notification: Notification) -> None:
        to = [address.strip() for address in settings.to.split(",") if address.strip()]
        notifier = EmailNotifier(self.tools.mailer(settings), to)
        try:
            await notifier.send(notification)
        finally:
            await notifier.aclose()


def build(tools: ChannelTools) -> EmailChannel:
    return EmailChannel(tools)
