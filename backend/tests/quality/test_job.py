"""The job ``quality.sync``: every six hours, and only while the rules are on."""

import asyncio
from datetime import timedelta

import pytest
from fastapi import FastAPI

from filmarr.core.quality.service import QualityRules
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.jobs.handlers import quality as quality_job
from filmarr.jobs.registry import JobContext, JobRegistry
from tests.quality.fakes import FakeServices


def context() -> JobContext:
    return JobContext(job_id=1, kind=quality_job.SYNC, payload={}, attempt=1, max_attempts=1)


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def rules(app: FastAPI, services: FakeServices, monkeypatch: pytest.MonkeyPatch) -> QualityRules:
    rules = QualityRules(app.state.session_factory, services)
    monkeypatch.setattr(quality_job, "get_quality", lambda context: rules)
    return rules


async def test_the_job_is_registered_once_and_never_repeated_after_a_failure(
    app: FastAPI,
) -> None:
    registry: JobRegistry = app.state.job_registry

    definition = registry.require(quality_job.SYNC)
    assert definition.max_attempts == 1
    assert definition.concurrency == 1
    assert definition.timeout == timedelta(minutes=10)


async def test_it_comes_every_six_hours_and_once_after_the_start(app: FastAPI) -> None:
    registry: JobRegistry = app.state.job_registry

    (recurring,) = (job for job in registry.recurring if job.kind == quality_job.SYNC)

    assert recurring.interval == timedelta(hours=6)
    assert recurring.run_at_start is True


async def test_the_job_does_nothing_while_the_rules_are_off(
    app: FastAPI, services: FakeServices, rules: QualityRules
) -> None:
    handler = app.state.job_registry.require(quality_job.SYNC).handler

    result = await handler(context())

    assert result == {"skipped": "disabled"}
    assert services.radarr_fake.calls == []
    assert services.bazarr_fake.calls == []


async def test_the_job_writes_the_rules_when_they_are_on(
    app: FastAPI, services: FakeServices, rules: QualityRules
) -> None:
    await app.state.settings_store.update(QualitySettings, {"enabled": True})
    handler = app.state.job_registry.require(quality_job.SYNC).handler

    first = await handler(context())
    second = await handler(context())

    assert first == {"radarr": "done", "sonarr": "done", "bazarr": "done"}
    assert second == {"radarr": "unchanged", "sonarr": "unchanged", "bazarr": "unchanged"}
    assert services.radarr_fake.ours is not None


async def test_a_service_that_is_down_shows_in_the_result_and_does_not_fail_the_job(
    app: FastAPI, services: FakeServices, rules: QualityRules
) -> None:
    services.sonarr_fake.down = True
    await app.state.settings_store.update(QualitySettings, {"enabled": True})
    handler = app.state.job_registry.require(quality_job.SYNC).handler

    result = await handler(context())

    assert result == {"radarr": "done", "sonarr": "failed", "bazarr": "done"}


async def test_the_job_leaves_its_round_out_while_a_button_press_is_writing(
    app: FastAPI, services: FakeServices, rules: QualityRules
) -> None:
    await app.state.settings_store.update(QualitySettings, {"enabled": True})
    handler = app.state.job_registry.require(quality_job.SYNC).handler
    gate = asyncio.Event()
    services.radarr_fake.gate = gate
    running = asyncio.create_task(
        rules.apply(app.state.settings_store.get(QualitySettings), actor="x")
    )
    await services.radarr_fake.entered.wait()

    result = await handler(context())
    gate.set()
    await running

    assert result == {"skipped": "busy"}
