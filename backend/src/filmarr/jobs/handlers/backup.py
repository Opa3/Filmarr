"""The daily backup."""

import asyncio
from datetime import timedelta

from filmarr.backup import create_backup, prune_backups
from filmarr.context import AppContext
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

BACKUP_KIND = "system.backup"


def register(registry: JobRegistry, context: AppContext) -> None:
    """A full backup once a day; old daily ones are pruned (``filmarr.backup``)."""

    async def run(_job: JobContext) -> JobResult:
        backup = await asyncio.to_thread(create_backup, context.config, label="daily")
        deleted = await asyncio.to_thread(prune_backups, context.config)
        return {"backup": backup.name, "size": backup.size, "deleted": deleted}

    registry.register(BACKUP_KIND, run, max_attempts=2, concurrency=1)
    registry.add_recurring(BACKUP_KIND, BACKUP_KIND, every=timedelta(days=1))
