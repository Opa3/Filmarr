"""Watching the services: job ``connections.check``.

Runs every two minutes and checks the connections that are due (``core/connections/state.py``:
a failing one less and less often). With ``{"connection_id": …}`` it checks that one at once,
which the API asks for after a connection is created or changed.
"""

from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.connections.state import CHECK_EVERY
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult

CHECK_KIND = "connections.check"


def register(registry: JobRegistry, context: AppContext) -> None:
    connections = get_connections(context)

    async def check(job: JobContext) -> JobResult:
        connection_id = job.payload.get("connection_id")
        return await connections.check(connection_id if isinstance(connection_id, int) else None)

    # One at a time, so two checks of the same service never race each other. The next run
    # comes anyway, so a failed one is not repeated.
    registry.register(CHECK_KIND, check, max_attempts=1, concurrency=1)
    registry.add_recurring(CHECK_KIND, CHECK_KIND, every=CHECK_EVERY, run_at_start=True)
