"""``AppContext.service``: things that exist once per application, closed when Filmarr stops."""

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.config import Settings
from filmarr.context import AppContext
from filmarr.core.events import record
from filmarr.db.engine import create_engine, create_session_factory
from filmarr.db.models.events import Event
from filmarr.main import create_app


class PosterCache:
    """Stands in for a service of a later part of Filmarr."""

    closed_in_order: list[str]

    def __init__(self, context: AppContext, name: str = "posters") -> None:
        self.context = context
        self.name = name
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True
        type(self).closed_in_order.append(self.name)


@pytest.fixture(autouse=True)
def _fresh_order() -> None:
    PosterCache.closed_in_order = []


def _context(app: FastAPI) -> AppContext:
    context: AppContext = app.state.context
    return context


def build_posters(context: AppContext) -> PosterCache:
    return PosterCache(context, "posters")


def build_fanart(context: AppContext) -> PosterCache:
    return PosterCache(context, "fanart")


async def test_a_service_is_built_at_first_use_and_only_once(app: FastAPI) -> None:
    context = _context(app)
    built: list[AppContext] = []

    def build(app_context: AppContext) -> PosterCache:
        built.append(app_context)
        return PosterCache(app_context)

    assert built == []  # nothing is built before somebody asks
    first = context.service(build)
    second = context.service(build)

    assert second is first
    assert built == [context]
    assert first.context is context


async def test_each_factory_has_its_own_service(app: FastAPI) -> None:
    context = _context(app)

    posters = context.service(build_posters)
    fanart = context.service(build_fanart)

    assert posters is not fanart
    assert context.service(build_posters) is posters
    assert context.service(build_fanart) is fanart


async def test_a_class_can_be_its_own_factory(app: FastAPI) -> None:
    context = _context(app)

    cache = context.service(PosterCache)

    assert isinstance(cache, PosterCache)
    assert context.service(PosterCache) is cache


async def test_job_handlers_and_routes_share_the_same_services(app: FastAPI) -> None:
    # Handlers get the context when they register, routes through ``ContextDep``: one object.
    assert _context(app).jobs is app.state.jobs
    assert _context(app).settings_store is app.state.settings_store
    assert _context(app).session_factory is app.state.session_factory


async def test_services_are_closed_when_filmarr_stops(settings: Settings) -> None:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        posters = _context(app).service(build_posters)
        fanart = _context(app).service(build_fanart)
        assert not posters.closed

    assert posters.closed
    assert fanart.closed
    # Newest first: a service may still use one that was built before it.
    assert PosterCache.closed_in_order == ["fanart", "posters"]


async def test_a_service_can_still_write_to_the_database_while_it_closes(
    settings: Settings,
) -> None:
    class Journal:
        def __init__(self, context: AppContext) -> None:
            self._sessions: async_sessionmaker[AsyncSession] = context.session_factory

        async def aclose(self) -> None:
            async with self._sessions() as session:
                record(session, "probe.closed", "Journal closed")
                await session.commit()

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        _context(app).service(Journal)

    engine = create_engine(settings.database_path)
    try:
        async with create_session_factory(engine)() as session:
            events = (await session.scalars(select(Event.event_type))).all()
    finally:
        await engine.dispose()
    assert "probe.closed" in events


async def test_a_service_that_fails_to_close_does_not_keep_the_others_open(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    class Broken:
        def __init__(self, context: AppContext) -> None:
            pass

        async def aclose(self) -> None:
            raise RuntimeError("disk gone")

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        posters = _context(app).service(build_posters)
        _context(app).service(Broken)
        fanart = _context(app).service(build_fanart)

    assert posters.closed
    assert fanart.closed
    # Said in the log (the application logs to stdout), with what went wrong.
    log = capsys.readouterr().out
    assert "Could not close Broken" in log
    assert "disk gone" in log
    # The stop went through: the next start finds no lock and no open database.
    restarted = create_app(settings)
    async with restarted.router.lifespan_context(restarted):
        pass


async def test_a_service_needs_no_aclose(settings: Settings) -> None:
    def build_table(context: AppContext) -> dict[str, int]:
        return {"port": context.config.port}

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        assert _context(app).service(build_table) == {"port": settings.port}


async def test_after_the_stop_nothing_is_kept(settings: Settings) -> None:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        context = _context(app)
        before = context.service(build_posters)

    # A context is not reused after the stop; if it were, it would build anew, not hand out
    # something that is closed.
    assert context.service(build_posters) is not before
