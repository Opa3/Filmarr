"""Reports to the chat agent: a channel with rules of its own (``core/hermes/reports/``).

It hears only events that some report takes and, for titles, only those the agent follows
(``core/hermes/follow.py``). Each report goes signed to the webhook of the agent, to the one
recipient ``hermes``; the dispatcher tries again and keeps the log, like for every channel. The
channel is not on the page of the notifications: it has its section ``hermes_reports`` and its
place on the page of Hermes.
"""

from collections.abc import Sequence
from typing import Any, ClassVar

from filmarr.channels import ChannelIncompleteError, ChannelTools
from filmarr.core.hermes.reports import (
    Report,
    applies,
    context_for,
    report_for,
    reported,
    test_report,
)
from filmarr.core.notifications.channel import Delivery, Look
from filmarr.core.settings.sections.hermes import HermesReportSettings, HermesSettings
from filmarr.db.models.events import Event
from filmarr.integrations.base import IntegrationError, ServiceStatus
from filmarr.integrations.notify.hermes import HermesWebhook
from filmarr.logging import redact

RECIPIENT = "hermes"
"""Recipient in the log of the deliveries."""


class HermesChannel:
    name: ClassVar[str] = "hermes"

    def __init__(self, tools: ChannelTools) -> None:
        self.tools = tools

    def current(self) -> HermesReportSettings:
        return self.tools.settings.get(HermesReportSettings)

    def preview(self, changes: dict[str, Any]) -> HermesReportSettings:
        """The section with the values of a form, saved or not."""
        preview = self.tools.settings.preview(HermesReportSettings.section, changes)
        return preview  # type: ignore[return-value]

    def _webhook(self, settings: HermesReportSettings) -> HermesWebhook:
        missing = settings.missing()
        if missing or settings.webhook_secret is None:
            raise ChannelIncompleteError(f"{self.name}: not filled in: {', '.join(missing)}")
        return HermesWebhook(
            settings.webhook_url,
            settings.webhook_secret.get_secret_value(),
            transport=self.tools.transport,
            clock=lambda: self.tools.clock().timestamp(),
        )

    async def _post(self, settings: HermesReportSettings, report: Report, key: str | None) -> None:
        async with self._webhook(settings) as webhook:
            await webhook.post(report.payload, delivery_id=key)

    # --- Channel ---------------------------------------------------------------------------

    async def wants(self, event: Event, look: Look) -> bool:
        settings = self.current()
        if not settings.enabled or settings.missing() or not reported(event.event_type):
            return False
        context = await context_for(
            look.session, event, look.settings, base_url=look.base_url, now=look.now
        )
        return await applies(context)

    async def deliveries(self, event: Event, look: Look) -> Sequence[Delivery]:
        settings = self.current()
        if not settings.enabled or settings.missing() or not reported(event.event_type):
            return []
        context = await context_for(
            look.session, event, look.settings, base_url=look.base_url, now=look.now
        )
        report = await report_for(context)
        if report is None:
            return []

        async def send() -> None:
            await self._post(settings, report, f"filmarr-event-{event.id}")

        return [Delivery(RECIPIENT, report.text, send)]

    # --- Page of Hermes ----------------------------------------------------------------------

    async def test(self, settings: HermesReportSettings) -> ServiceStatus:
        """Send a real, signed test report with these values, saved or not, also while the
        reports are switched off."""
        language = self.tools.settings.get(HermesSettings).language
        try:
            await self._post(settings, test_report(language), None)
        except IntegrationError as exc:
            return ServiceStatus(ok=False, message=redact(str(exc)))
        return ServiceStatus(ok=True, message=f"{self.name}: test report sent")


def build(tools: ChannelTools) -> HermesChannel:
    return HermesChannel(tools)
