"""Matrix: a message in one room."""

from filmarr.channels import AdminChannel, ChannelIncompleteError, ChannelTools
from filmarr.core.settings.sections.notifications import MatrixSettings
from filmarr.integrations.notify.base import Notification
from filmarr.integrations.notify.matrix import MatrixNotifier


class MatrixChannel(AdminChannel[MatrixSettings]):
    name = "matrix"
    settings_class = MatrixSettings

    def missing(self, settings: MatrixSettings) -> list[str]:
        return [
            name
            for name, value in (
                ("homeserver_url", settings.homeserver_url),
                ("room", settings.room),
                ("access_token", settings.access_token),
            )
            if not value
        ]

    async def deliver(self, settings: MatrixSettings, notification: Notification) -> None:
        if settings.access_token is None:
            raise ChannelIncompleteError(f"{self.name}: not filled in: access_token")
        async with MatrixNotifier(
            settings.homeserver_url,
            settings.room,
            settings.access_token.get_secret_value(),
            transport=self.tools.transport,
        ) as notifier:
            await notifier.send(notification)


def build(tools: ChannelTools) -> MatrixChannel:
    return MatrixChannel(tools)
