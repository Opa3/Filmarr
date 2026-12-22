"""Persistent job queue with a worker in the same process.

Jobs are rows in SQLite. They survive restarts, are retried with a growing delay, respect
limits on how many run at once and can recur on an interval. Handlers live in
``jobs/handlers/`` and register themselves. See ``docs/jobs.md``.
"""

from filmarr.db.models.jobs import Job, JobSchedule, JobStatus
from filmarr.jobs.queue import JobQueue
from filmarr.jobs.registry import (
    Backoff,
    JobContext,
    JobDefinition,
    JobHandler,
    JobRegistry,
    JobResult,
    PermanentJobError,
    RecurringJob,
    RetryLater,
    UnknownJobKindError,
)
from filmarr.jobs.worker import JobWorker

__all__ = [
    "Backoff",
    "Job",
    "JobContext",
    "JobDefinition",
    "JobHandler",
    "JobQueue",
    "JobRegistry",
    "JobResult",
    "JobSchedule",
    "JobStatus",
    "JobWorker",
    "PermanentJobError",
    "RecurringJob",
    "RetryLater",
    "UnknownJobKindError",
]
