"""Statistics: job ``stats.sample`` takes down every five minutes what the download clients and
the disks say now. See ``docs/statistik.md``."""

from datetime import timedelta

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.stats.sampling import sample_disks, sample_traffic
from filmarr.core.system.readings import get_readings
from filmarr.db.base import utcnow
from filmarr.jobs.handlers.sync import get_syncer
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

SAMPLE = "stats.sample"
EVERY = timedelta(minutes=5)


def register(registry: JobRegistry, context: AppContext) -> None:
    async def sample(_job: JobContext) -> JobResult:
        now = utcnow()
        traffic = await sample_traffic(
            context.session_factory,
            get_connections(context),
            get_syncer(context).categories,
            now=now,
        )
        disks = await sample_disks(context.session_factory, get_readings(context).latest, now=now)
        return {"traffic": traffic, "disks": disks}

    registry.register(SAMPLE, sample, max_attempts=1, concurrency=1)
    registry.add_recurring(SAMPLE, SAMPLE, every=EVERY, run_at_start=True)
