"""The sync with the services: jobs ``sync.fast``, ``sync.medium``, ``sync.slow`` and
``sync.now``.

``sync.fast`` runs every two minutes. While something loads it comes back after 20 seconds
(``RetryLater``, which keeps the same job and uses up no attempt) until nothing loads any more.

``sync.now`` looks at what a webhook or the button "sync now" named (``Syncer.nudge``), a few
seconds later, so that a burst of webhooks (one per episode of a season pack) is one run.
See ``docs/abgleich.md``.
"""

import logging
from datetime import timedelta

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.connections.hooks import IncomingWebhook
from filmarr.core.sync import FAST_ACTIVE, FAST_IDLE, MEDIUM, SLOW, Syncer
from filmarr.core.sync.webhooks import nudge_for
from filmarr.integrations.base import ServiceKind
from filmarr.jobs.handlers.problems import ask_reports_soon, detect_soon
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult, RetryLater

logger = logging.getLogger(__name__)

FAST = "sync.fast"
MEDIUM_KIND = "sync.medium"
SLOW_KIND = "sync.slow"
NOW = "sync.now"

NOW_DELAY = timedelta(seconds=3)
"""How long ``sync.now`` waits for more webhooks of the same burst."""


def build_syncer(context: AppContext) -> Syncer:
    return Syncer(context.session_factory, get_connections(context))


def get_syncer(context: AppContext) -> Syncer:
    """The syncer of this application (one instance)."""
    return context.service(build_syncer)


async def sync_soon(context: AppContext) -> int:
    """Queue ``sync.now`` for what was nudged. Several calls in a row make one job."""
    job = await context.jobs.enqueue(NOW, delay=NOW_DELAY, dedupe_key=NOW)
    return job.id


def register(registry: JobRegistry, context: AppContext) -> None:
    # After every run the interventions are looked at again (FP-14, ``problems.detect``).
    async def fast(job: JobContext) -> JobResult:
        result = await get_syncer(context).fast()
        await detect_soon(context)
        if result.active:
            raise RetryLater(FAST_ACTIVE, "something is loading")
        return result.summary()

    async def medium(job: JobContext) -> JobResult:
        result = await get_syncer(context).medium()
        await detect_soon(context)
        return result.summary()

    async def slow(job: JobContext) -> JobResult:
        result = await get_syncer(context).slow()
        await detect_soon(context)
        return result.summary()

    async def now(job: JobContext) -> JobResult:
        result = await get_syncer(context).now()
        await detect_soon(context)
        return result.summary()

    # One run of each at a time; the next beat comes anyway, so a failed one is not repeated.
    # A failing service does not fail the job: its own pause grows (``sync_states``).
    registry.register(FAST, fast, max_attempts=1, concurrency=1, timeout=timedelta(minutes=10))
    registry.register(
        MEDIUM_KIND, medium, max_attempts=1, concurrency=1, timeout=timedelta(minutes=10)
    )
    registry.register(SLOW_KIND, slow, max_attempts=1, concurrency=1, timeout=timedelta(hours=1))
    registry.register(NOW, now, max_attempts=1, concurrency=1, timeout=timedelta(minutes=10))
    registry.add_recurring(SLOW_KIND, SLOW_KIND, every=SLOW, run_at_start=True)
    registry.add_recurring(MEDIUM_KIND, MEDIUM_KIND, every=MEDIUM, run_at_start=True)
    registry.add_recurring(FAST, FAST, every=FAST_IDLE, run_at_start=True)

    async def on_webhook(message: IncomingWebhook) -> None:
        nudge = nudge_for(message)
        if not nudge:
            return
        if nudge.reports:
            await ask_reports_soon(context)
        if nudge.sources or nudge.items:
            get_syncer(context).nudge(nudge.sources, nudge.items)
            await sync_soon(context)

    get_connections(context).webhooks.subscribe(
        on_webhook,
        ServiceKind.RADARR,
        ServiceKind.SONARR,
        ServiceKind.SEERR,
        ServiceKind.JELLYFIN,
    )
