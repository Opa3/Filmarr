"""Notifications: read the history, send the messages (``docs/benachrichtigungen.md``).

``notify.collect`` is one job that lives as long as Filmarr runs: after each look at the
history it comes back in ten seconds (``RetryLater``), so the table of jobs does not grow by a
row every ten seconds. Its schedule only brings it back if it ever ends (it failed, someone
cancelled it); switching the schedule off on the system page stops it after its next look.
"""

from datetime import timedelta

from sqlalchemy import select

from filmarr.channels import channel_set
from filmarr.context import AppContext
from filmarr.core.notifications.dispatch import SEND_KIND, Dispatcher
from filmarr.db.models.jobs import JobSchedule
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult, RetryLater

COLLECT_KIND = "notify.collect"
COLLECT_EVERY = timedelta(seconds=10)
"""How often the history is read. A message leaves at most this much after its event."""
WATCH_EVERY = timedelta(minutes=1)
"""How soon the schedule brings ``notify.collect`` back if it ended."""


def register(registry: JobRegistry, context: AppContext) -> None:
    dispatcher = Dispatcher(
        session_factory=context.session_factory,
        settings=context.settings_store,
        queue=context.jobs,
        channels=lambda: context.service(channel_set).all(),
    )

    async def schedule_enabled() -> bool:
        async with context.session_factory() as session:
            enabled = await session.scalar(
                select(JobSchedule.enabled).where(JobSchedule.name == COLLECT_KIND)
            )
        return enabled is not False

    async def collect(_job: JobContext) -> JobResult:
        queued = await dispatcher.collect()
        if not await schedule_enabled():
            return {"queued": queued, "stopped": "schedule switched off"}
        raise RetryLater(COLLECT_EVERY, "next look at the history")

    async def send(job: JobContext) -> JobResult:
        return await dispatcher.send(int(job.payload["event_id"]))

    registry.register(COLLECT_KIND, collect, max_attempts=3, concurrency=1)
    registry.register(SEND_KIND, send, max_attempts=5, concurrency=2)
    registry.add_recurring(COLLECT_KIND, COLLECT_KIND, every=WATCH_EVERY, run_at_start=True)
