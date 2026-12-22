"""A new module in one of the shared packages works without a change to any shared file.

Several people build Filmarr at the same time. Each of these tests drops a file into a folder
that stands in for "a new file in the package" and shows that the running application uses
it: nobody has to edit a list of routers, job handlers or settings sections.
"""

import pytest

from filmarr.api import v1 as api_v1
from filmarr.config import Settings
from filmarr.core.settings import SettingsStore, section_classes
from filmarr.core.settings import sections as settings_sections
from filmarr.jobs import JobQueue, JobStatus
from filmarr.jobs import handlers as job_handlers
from filmarr.main import create_app
from tests.support import DropIn, job_done, running

# --------------------------------------------------------------------------- API modules

API_MODULE = """
from fastapi import APIRouter

from filmarr.api.deps import ContextDep, CurrentUserDep

router = APIRouter(prefix="/probe", tags=["probe"])


@router.get("")
async def probe(context: ContextDep, user: CurrentUserDep) -> dict[str, str]:
    return {"seen_by": user.name, "database": context.config.database_path.name}
"""


async def test_a_new_api_module_is_served_and_protected(
    settings: Settings, drop_in: DropIn
) -> None:
    drop_in(api_v1, "probe", API_MODULE)

    async with running(settings) as (app, client):
        answer = await client.get("/api/v1/probe")
        anonymous = await client.get("/api/v1/probe", headers={"X-Api-Key": ""})
        schema = (await client.get("/api/openapi.json")).json()

    assert answer.json() == {"seen_by": "api", "database": "filmarr.db"}
    # Protected like everything below /api, without the module doing anything for it.
    assert anonymous.status_code == 401
    assert schema["paths"]["/api/v1/probe"]["get"]["tags"] == ["probe"]
    assert app.url_path_for("probe") == "/api/v1/probe"


async def test_a_module_without_a_router_is_no_api_module(
    settings: Settings, drop_in: DropIn
) -> None:
    drop_in(api_v1, "shared_models", "VALUE = 1\n")

    async with running(settings) as (_app, client):
        assert (await client.get("/api/v1/system/status")).status_code == 200


# ---------------------------------------------------------------------- settings sections

SECTION_MODULE = """
from typing import ClassVar

from pydantic import SecretStr

from filmarr.core.settings.base import BaseUrl, SettingsSection


class ProbeSettings(SettingsSection):
    section: ClassVar[str] = "probe"
    exposed: ClassVar[bool] = {exposed}

    url: BaseUrl = ""
    token: SecretStr | None = None
    retries: int = 3
"""


async def test_a_new_settings_section_is_stored_and_served(
    settings: Settings, drop_in: DropIn
) -> None:
    drop_in(settings_sections, "probe", SECTION_MODULE.format(exposed=True))

    async with running(settings) as (app, client):
        store: SettingsStore = app.state.settings_store
        before = await client.get("/api/v1/settings/probe")
        changed = await client.patch(
            "/api/v1/settings/probe",
            json={"url": "http://probe.test:1234/", "token": "probe-token-0123456789"},
        )
        everything = (await client.get("/api/v1/settings")).json()
        section = store.section("probe")

    assert before.json() == {"url": "", "retries": 3, "token_set": False}
    assert changed.json() == {"url": "http://probe.test:1234", "retries": 3, "token_set": True}
    assert "probe-token-0123456789" not in changed.text
    assert {"general", "probe"} <= set(everything)
    assert section.model_dump()["token"].get_secret_value() == "probe-token-0123456789"

    # It survives a restart, like every other section.
    async with running(settings) as (_app, client):
        assert (await client.get("/api/v1/settings/probe")).json()["token_set"] is True


async def test_a_new_section_stays_hidden_until_it_says_otherwise(
    settings: Settings, drop_in: DropIn
) -> None:
    drop_in(settings_sections, "probe", SECTION_MODULE.format(exposed=False))

    async with running(settings) as (app, client):
        store: SettingsStore = app.state.settings_store
        hidden = await client.get("/api/v1/settings/probe")
        refused = await client.patch("/api/v1/settings/probe", json={"retries": 5})
        await store.update("probe", {"retries": 5})

        assert hidden.status_code == 404
        assert refused.status_code == 404
        assert "probe" not in (await client.get("/api/v1/settings")).json()
        # Code still reads and writes it.
        assert store.section("probe").model_dump()["retries"] == 5


def test_two_sections_cannot_share_a_name(drop_in: DropIn) -> None:
    drop_in(
        settings_sections,
        "second_general",
        SECTION_MODULE.format(exposed=False).replace('"probe"', '"general"'),
    )

    with pytest.raises(TypeError, match="defined twice"):
        section_classes()


def test_a_section_must_carry_a_name(drop_in: DropIn) -> None:
    drop_in(
        settings_sections,
        "nameless",
        "from filmarr.core.settings.base import SettingsSection\n\n\n"
        "class Nameless(SettingsSection):\n    value: int = 1\n",
    )

    with pytest.raises(TypeError, match="sets no section"):
        section_classes()


# --------------------------------------------------------------------------- job handlers

JOB_MODULE = """
from datetime import timedelta

from filmarr.context import AppContext
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult


def register(registry: JobRegistry, context: AppContext) -> None:
    async def ping(job: JobContext) -> JobResult:
        return {"echo": job.payload["say"], "database": context.config.database_path.name}

    registry.register("probe.ping", ping)
    registry.add_recurring("probe.ping", "probe.ping", every=timedelta(hours=1))
"""


async def test_a_new_job_module_registers_and_runs(settings: Settings, drop_in: DropIn) -> None:
    drop_in(job_handlers, "probe", JOB_MODULE)

    async with running(settings) as (app, client):
        queue: JobQueue = app.state.jobs
        job = await queue.enqueue("probe.ping", {"say": "hello"})
        # The worker of the application picks it up; queueing wakes it.
        done = await job_done(queue, job.id)
        schedules = (await client.get("/api/v1/system/schedules")).json()

    assert done.status is JobStatus.SUCCEEDED
    assert done.result == {"echo": "hello", "database": "filmarr.db"}
    assert "probe.ping" in {schedule["name"] for schedule in schedules}


async def test_a_job_module_without_register_stops_the_start(
    settings: Settings, drop_in: DropIn
) -> None:
    # Better no start than jobs that silently never run.
    file = drop_in(job_handlers, "forgotten", "KIND = 'forgotten.job'\n")

    app = create_app(settings)
    with pytest.raises(TypeError, match="offers no register"):
        async with app.router.lifespan_context(app):
            pass  # pragma: no cover

    # The failed start left nothing behind (lock, open database): the next one works.
    file.unlink()
    async with running(settings) as (_app, client):
        assert (await client.get("/api/v1/system/status")).status_code == 200
