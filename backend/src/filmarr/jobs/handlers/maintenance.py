"""Housekeeping of the queue itself."""

from datetime import timedelta

from filmarr.context import AppContext
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

PURGE_KIND = "jobs.purge"
KEEP_FINISHED = timedelta(days=30)


def register(registry: JobRegistry, context: AppContext) -> None:
    """Delete finished jobs after a while, so the table does not grow forever."""

    async def purge(_job: JobContext) -> JobResult:
        return {"deleted": await context.jobs.purge(KEEP_FINISHED)}

    registry.register(PURGE_KIND, purge, max_attempts=1)
    registry.add_recurring(PURGE_KIND, PURGE_KIND, every=timedelta(days=1))
