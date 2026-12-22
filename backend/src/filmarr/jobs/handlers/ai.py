"""Housekeeping of the language model (FP-23): the log of the calls is kept for 90 days.

The features have their own modules (``suggestions``, ``advice``); what they share is in
``_ai.py``.
"""

from datetime import timedelta

from filmarr.context import AppContext
from filmarr.jobs.handlers._ai import PURGE_CALLS, get_ai
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult


def register(registry: JobRegistry, context: AppContext) -> None:
    async def purge(_job: JobContext) -> JobResult:
        return {"deleted": await get_ai(context).purge()}

    registry.register(PURGE_CALLS, purge, max_attempts=1)
    registry.add_recurring(PURGE_CALLS, PURGE_CALLS, every=timedelta(days=1))
