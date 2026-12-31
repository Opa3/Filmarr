"""Filmarr with ``FILMARR_DEMO=1``: every service is the demo world."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from filmarr.config import Settings
from filmarr.connections import get_connections
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.titles import Title, TitleKind
from filmarr.demo import DemoWorld, demo_base_url
from filmarr.demo.adapters import DemoRadarr, build, shared_world
from filmarr.integrations.base import ConnectionConfig, IntegrationResponseError, ServiceKind
from filmarr.integrations.registry import ADAPTER_MODULES
from filmarr.jobs.handlers.sync import get_syncer
from filmarr.jobs.registry import JobContext, RetryLater
from filmarr.main import create_app
from tests.sync.support import START


@pytest.fixture
async def demo_app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    settings = Settings(config_dir=tmp_path / "config", static_dir=tmp_path / "static", demo=True)
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


async def test_demo_mode_creates_a_connection_of_each_kind(demo_app: FastAPI) -> None:
    async with demo_app.state.session_factory() as session:
        connections = (await session.scalars(select(Connection))).all()

    # Tdarr converts real files; the demo world has none.
    assert {connection.kind for connection in connections} == set(ServiceKind) - {ServiceKind.TDARR}
    assert all(connection.base_url == demo_base_url(connection.kind) for connection in connections)
    assert ADAPTER_MODULES[ServiceKind.RADARR] == "filmarr.demo.adapters"


async def test_demo_services_pass_the_check(demo_app: FastAPI) -> None:
    connections = get_connections(demo_app.state.context)

    await connections.check()

    async with demo_app.state.session_factory() as session:
        states = set((await session.scalars(select(Connection.state))).all())
    assert states == {ConnectionState.OK}


async def test_the_demo_world_fills_filmarr(demo_app: FastAPI) -> None:
    syncer = get_syncer(demo_app.state.context)

    await syncer.slow()
    await syncer.medium()
    await syncer.fast()

    async with demo_app.state.session_factory() as session:
        movies = await session.scalar(
            select(func.count()).select_from(Title).where(Title.kind == TitleKind.MOVIE)
        )
        series = await session.scalar(
            select(func.count()).select_from(Title).where(Title.kind == TitleKind.SERIES)
        )
    assert (movies, series) == (12, 6)


async def test_the_fast_beat_comes_back_soon_while_something_loads(demo_app: FastAPI) -> None:
    definition = demo_app.state.job_registry.require("sync.fast")

    with pytest.raises(RetryLater):
        await definition.handler(
            JobContext(job_id=0, kind="sync.fast", payload={}, attempt=1, max_attempts=1)
        )


async def test_the_real_adapters_are_back_after_the_demo(tmp_path: Path) -> None:
    before = dict(ADAPTER_MODULES)
    settings = Settings(config_dir=tmp_path / "config", static_dir=tmp_path / "static", demo=True)
    application = create_app(settings)

    async with application.router.lifespan_context(application):
        assert dict(ADAPTER_MODULES) != before

    assert dict(ADAPTER_MODULES) == before
    assert ADAPTER_MODULES[ServiceKind.RADARR] == "filmarr.integrations.managers.radarr"


async def test_without_demo_mode_no_connection_is_created(app: FastAPI) -> None:
    async with app.state.session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Connection)) == 0


async def test_what_the_demo_has_not_is_refused_cleanly() -> None:
    radarr = DemoRadarr(DemoWorld.at(START))

    with pytest.raises(IntegrationResponseError, match="not part of the demo world"):
        await radarr.search_movie(42)


async def test_each_connection_gets_the_service_of_its_kind() -> None:
    config = ConnectionConfig(
        id=1,
        kind=ServiceKind.SONARR,
        name="Sonarr (Demo)",
        base_url=demo_base_url(ServiceKind.SONARR),
    )

    async with build(config) as sonarr:
        status = await sonarr.status()

    assert status.ok
    assert status.instance_name == "Sonarr (Demo)"


async def test_the_demo_world_keeps_its_time_across_restarts(tmp_path: Path) -> None:
    """Else every restart plays the first minutes again, and the same episodes arrive twice."""
    settings = Settings(config_dir=tmp_path / "config", static_dir=tmp_path / "static", demo=True)
    first = create_app(settings)
    async with first.router.lifespan_context(first):
        async with first.state.session_factory() as session:
            made = min((await session.scalars(select(Connection.created_at))).all())
        began = shared_world().start

    again = create_app(settings)
    async with again.router.lifespan_context(again):
        assert shared_world().start == began

    assert began == made
