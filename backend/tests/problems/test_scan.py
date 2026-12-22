"""The scan of Jellyfin somebody asked for: joined while it runs, followed to its end."""

from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.api.v1 import problems as problems_api
from filmarr.core.problems.actions import Actions
from filmarr.core.problems.options import Option
from filmarr.core.problems.scan import Phase, Progress, ScanWatch
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.integrations.mediaserver.base import LibraryScan, ScanResult
from filmarr.jobs.handlers import problems as problem_jobs
from filmarr.jobs.registry import JobContext, RetryLater
from tests.problems.fakes import NOW, FakeServices
from tests.test_api_problems import PROBLEMS, add, queued

SECOND = timedelta(seconds=1)
MINUTE = timedelta(minutes=1)


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def asked_for_a_scan(at: datetime = NOW) -> Problem:
    return Problem(
        key="not_in_jellyfin:1",
        kind=ProblemKind.NOT_IN_JELLYFIN,
        state=ProblemState.OPEN,
        action=Option.SCAN_LIBRARY,
        action_at=at,
    )


async def test_a_running_scan_is_joined_not_started_again() -> None:
    services, clock = FakeServices(), Clock()
    watch = ScanWatch(services, clock=clock)

    async with services.jellyfin() as jellyfin:
        first = await watch.start(jellyfin)
        clock.now += 10 * MINUTE
        second = await watch.start(jellyfin)

    assert (first, second) == (False, True)
    assert services.jellyfin_fake.scans == 1


async def test_a_scan_jellyfin_does_not_show_yet_is_waited_for_a_minute() -> None:
    services, clock = FakeServices(), Clock()
    watch = ScanWatch(services, clock=clock)

    async with services.jellyfin() as jellyfin:
        await watch.start(jellyfin)
        services.jellyfin_fake.state = LibraryScan(running=False)  # still in Jellyfin's queue
        clock.now += 30 * SECOND
        soon = await watch.start(jellyfin)
        clock.now += MINUTE
        late = await watch.start(jellyfin)

    assert (soon, late) == (True, False)
    assert services.jellyfin_fake.scans == 2


async def test_the_scan_is_started_also_when_jellyfin_does_not_say_how_it_is_doing() -> None:
    services = FakeServices()
    services.jellyfin_fake.silent = True
    watch = ScanWatch(services, clock=Clock())

    async with services.jellyfin() as jellyfin:
        joined = await watch.start(jellyfin)

    assert not joined and services.jellyfin_fake.scans == 1
    assert watch.progress_of(asked_for_a_scan(), NOW) is None


async def test_the_way_of_a_scan_from_asking_to_the_end() -> None:
    services, clock = FakeServices(), Clock()
    watch = ScanWatch(services, clock=clock)
    row = asked_for_a_scan()

    async def look() -> Progress | None:
        await watch.look(fresh=timedelta())
        return watch.progress_of(row, clock.now)

    async with services.jellyfin() as jellyfin:
        await watch.start(jellyfin)
    services.jellyfin_fake.state = LibraryScan(running=False)
    assert await look() == Progress(Phase.STARTING)

    services.jellyfin_fake.state = LibraryScan(running=True, progress=0.42)
    assert await look() == Progress(Phase.RUNNING, share=0.42)

    end = clock.now = NOW + 5 * MINUTE
    services.jellyfin_fake.finish(end)
    assert await look() == Progress(Phase.READING, finished_at=end, ok=True)

    clock.now += MINUTE
    watch.seen_to_the_end()
    clock.now += 10 * SECOND
    assert await look() == Progress(Phase.OVER, finished_at=end, ok=True)
    assert watch.wanted_since is None


async def test_a_scan_that_did_not_go_through() -> None:
    services = FakeServices()
    services.jellyfin_fake.finish(NOW + MINUTE, ScanResult.FAILED)
    watch = ScanWatch(services, clock=Clock(NOW + 2 * MINUTE))

    await watch.look()

    assert watch.progress_of(asked_for_a_scan(), NOW + 2 * MINUTE) == Progress(
        Phase.OVER, finished_at=NOW + MINUTE, ok=False
    )


async def test_only_rows_that_asked_for_a_scan_have_one() -> None:
    watch = ScanWatch(FakeServices(), clock=Clock())
    await watch.look()
    searched = asked_for_a_scan()
    searched.action = Option.SEARCH

    assert watch.progress_of(searched, NOW) is None


async def test_jellyfin_is_not_asked_more_often_than_needed() -> None:
    services, clock = FakeServices(), Clock()
    watch = ScanWatch(services, clock=clock)
    await watch.look()
    services.jellyfin_fake.state = LibraryScan(running=True, progress=0.1)

    clock.now += SECOND
    soon = await watch.look()
    clock.now += 2 * SECOND
    later = await watch.look()

    assert soon is not None and not soon.running
    assert later is not None and later.running


# ------------------------------------------------------------------------------- the API


@pytest.fixture
async def stopped(app: FastAPI) -> FastAPI:
    await app.state.job_worker.stop()
    return app


@pytest.fixture
def services(stopped: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeServices:
    fake = FakeServices()
    actions = Actions(stopped.state.session_factory, fake)
    monkeypatch.setattr(problems_api, "get_actions", lambda context: actions)
    monkeypatch.setattr(problem_jobs, "get_actions", lambda context: actions)
    return fake


async def run_scan_job(app: FastAPI, since: datetime) -> Any:
    handler = app.state.job_registry.require(problem_jobs.SCAN).handler
    payload = {"since": since.isoformat()}
    return await handler(
        JobContext(job_id=0, kind=problem_jobs.SCAN, payload=payload, attempt=1, max_attempts=3)
    )


async def test_a_scan_asked_for_is_shown_and_followed(
    stopped: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    problem_id = await add(stopped, ProblemKind.NOT_IN_JELLYFIN, {"title_kind": "movie"})

    asked = await client.post(f"{PROBLEMS}/{problem_id}/actions/scan_library")

    assert asked.status_code == 200, asked.text
    assert asked.json()["problem"]["progress"]["phase"] == "running"
    assert asked.json()["problem"]["working"] is True
    assert problem_jobs.SCAN in await queued(stopped)
    state = (await client.get(f"{PROBLEMS}/scan")).json()
    assert (state["known"], state["running"], state["share"]) == (True, True, 0.0)

    since = datetime.fromisoformat(asked.json()["problem"]["action_at"])
    with pytest.raises(RetryLater):
        await run_scan_job(stopped, since)

    services.jellyfin_fake.finish(datetime.now(tz=since.tzinfo))
    done = await run_scan_job(stopped, since)

    assert done["scan"] == "Completed"
    assert problem_jobs.DETECT in await queued(stopped)


async def test_the_scan_of_a_jellyfin_that_says_nothing(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.jellyfin_fake.silent = True

    state = (await client.get(f"{PROBLEMS}/scan")).json()

    assert state == {"known": False, "running": False, "share": None, "finished_at": None}
