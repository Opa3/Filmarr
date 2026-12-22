"""Subtitles (FP-16): the orders of the page and of Hermes (``get_subtitles``), and the job
``subtitles.recheck``.

A search at Bazarr only starts work there; the providers take a while. So after an order
Filmarr does not look at once, but has the sync read Bazarr's missing subtitles again two
minutes later (``recheck_soon``). The regular sync does it every 15 minutes anyway.
"""

from datetime import timedelta

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.subtitles.orders import Subtitles
from filmarr.jobs.handlers.sync import get_syncer, sync_soon
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

RECHECK = "subtitles.recheck"
RECHECK_AFTER = timedelta(minutes=2)
"""How long Bazarr gets for a search before the sync looks again."""


def build_subtitles(context: AppContext) -> Subtitles:
    return Subtitles(context.session_factory, get_connections(context))


def get_subtitles(context: AppContext) -> Subtitles:
    """The subtitle orders of this application (one instance: it keeps the offered hits)."""
    return context.service(build_subtitles)


async def recheck_soon(context: AppContext) -> None:
    """Queue ``subtitles.recheck``. Several orders in a row make one job."""
    await context.jobs.enqueue(RECHECK, delay=RECHECK_AFTER, dedupe_key=RECHECK)


def register(registry: JobRegistry, context: AppContext) -> None:
    async def recheck(job: JobContext) -> JobResult:
        get_syncer(context).nudge(("bazarr.subtitles",))
        return {"sync_job": await sync_soon(context)}

    registry.register(RECHECK, recheck, max_attempts=1, concurrency=1)
