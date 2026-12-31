"""Converting big files down: job ``transcoding.run``.

One job that lives as long as converting is switched on: each run takes one step (look at the
running file, or start the next one) and comes back in a while (``RetryLater``). Switched off, it
stops after putting back what it changed; the schedule brings it back. Webhooks of Radarr and
Sonarr make it look for new files sooner. See ``docs/verkleinern.md``.
"""

from datetime import timedelta

from sqlalchemy import select

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.connections.hooks import IncomingWebhook
from filmarr.core.settings.sections.transcoding import TranscodingSettings
from filmarr.core.transcoding.controller import Converter
from filmarr.db.models.jobs import JobSchedule
from filmarr.integrations.base import ServiceKind
from filmarr.jobs.handlers.sync import get_syncer
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult, RetryLater

RUN = "transcoding.run"
BUSY_EVERY = timedelta(seconds=15)
"""While a file is converted or taken in."""
IDLE_EVERY = timedelta(seconds=60)
RUN_SCHEDULE = timedelta(minutes=2)
"""How soon the schedule brings ``transcoding.run`` back if it ended."""


def build_converter(context: AppContext) -> Converter:
    return Converter(
        context.session_factory,
        get_connections(context),
        context.settings_store,
        categories=get_syncer(context).categories,
    )


def get_converter(context: AppContext) -> Converter:
    """The converter of this application (one instance)."""
    return context.service(build_converter)


def register(registry: JobRegistry, context: AppContext) -> None:
    async def schedule_enabled() -> bool:
        async with context.session_factory() as session:
            enabled = await session.scalar(
                select(JobSchedule.enabled).where(JobSchedule.name == RUN)
            )
        return enabled is not False

    async def run(_job: JobContext) -> JobResult:
        converter = get_converter(context)
        result = await converter.tick()
        if not converter.settings.enabled and not result.busy:
            return {"stopped": "converting switched off"}
        if not await schedule_enabled():
            return {**result.summary(), "stopped": "schedule switched off"}
        raise RetryLater(
            BUSY_EVERY if result.busy else IDLE_EVERY,
            result.waiting or ("converting" if result.busy else "nothing to do"),
        )

    registry.register(RUN, run, max_attempts=3, concurrency=1)
    registry.add_recurring(RUN, RUN, every=RUN_SCHEDULE, run_at_start=True)

    async def on_change(_message: IncomingWebhook) -> None:
        if context.settings_store.get(TranscodingSettings).enabled:
            get_converter(context).nudge()

    get_connections(context).webhooks.subscribe(on_change, ServiceKind.RADARR, ServiceKind.SONARR)
