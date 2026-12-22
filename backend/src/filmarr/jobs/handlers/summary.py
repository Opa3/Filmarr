"""The weekly summary (``core/notifications/summary.py``, ``docs/benachrichtigungen.md``).

``notify.summary`` looks every five minutes whether the weekday and time of the summary have
come and then writes it into the history; ``notify.collect`` and ``notify.send`` deliver it like
every other message. The job is named ``notify.*`` on purpose: like the other jobs of the
notifications its failures never become ``job.failed``, so a broken summary cannot report
itself over and over.
"""

from datetime import timedelta

from filmarr.context import AppContext
from filmarr.core.notifications.summary import WeeklySummary
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

SUMMARY_KIND = "notify.summary"
CHECK_EVERY = timedelta(minutes=5)
"""A summary leaves at most this much after its time."""


def weekly_summary(context: AppContext) -> WeeklySummary:
    """The one ``WeeklySummary`` of the application (``context.service(weekly_summary)``)."""
    return WeeklySummary(
        session_factory=context.session_factory,
        settings=context.settings_store,
        demo=context.config.demo,
    )


def register(registry: JobRegistry, context: AppContext) -> None:
    async def check(_job: JobContext) -> JobResult:
        return await context.service(weekly_summary).check()

    registry.register(SUMMARY_KIND, check, max_attempts=3, concurrency=1)
    registry.add_recurring(SUMMARY_KIND, SUMMARY_KIND, every=CHECK_EVERY, run_at_start=True)
