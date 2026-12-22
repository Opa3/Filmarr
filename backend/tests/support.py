"""Helpers shared by the tests."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType

import httpx
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.db.models.jobs import Job
from filmarr.jobs import JobQueue
from filmarr.jobs.queue import ACTIVE_STATUSES
from filmarr.main import create_app

DropIn = Callable[[ModuleType, str, str], Path]
"""The fixture ``drop_in``: ``drop_in(package, "name", source)`` adds a module to a package."""


@asynccontextmanager
async def running(settings: Settings) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    """The application from its start to its stop, and a client that is logged in.

    For a test that needs its own start: after ``drop_in``, or to look at a restart. Everything
    else takes the fixtures ``app`` and ``client``.
    """
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        api_key = await app.state.auth.create_api_key()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Api-Key": api_key},
        ) as client:
            yield app, client


async def wait_for(condition: Callable[[], bool], *, seconds: float = 5) -> None:
    """Wait for something a background task does. Fails instead of hanging."""
    async with asyncio.timeout(seconds):
        while not condition():  # noqa: ASYNC110 - polls plain state of the code under test
            await asyncio.sleep(0.005)


async def job_done(queue: JobQueue, job_id: int, *, seconds: float = 5) -> Job:
    """The job once the worker of the running application has finished it, however it ended.

    For tests with the whole application (fixture ``app``), where the worker runs in the
    background. A test with its own ``JobWorker`` calls ``run_until_idle()`` instead.
    """
    async with asyncio.timeout(seconds):
        while True:
            job = await queue.get(job_id)
            if job is not None and job.status not in ACTIVE_STATUSES:
                return job
            await asyncio.sleep(0.005)
