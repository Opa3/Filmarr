import shutil
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from types import ModuleType

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.api.security import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE
from filmarr.config import Settings
from filmarr.core.auth import AuthMethod, Principal, Role
from filmarr.db.engine import create_engine, create_session_factory
from filmarr.db.migrate import upgrade_database
from filmarr.main import create_app
from tests.support import DropIn


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path / "config", static_dir=tmp_path / "static")


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Logged in with the API key, so it can call every route the key opens. See
    ``signed_in`` for the rest and ``anonymous_client``."""
    api_key = await app.state.auth.create_api_key()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers={"X-Api-Key": api_key}
    ) as http_client:
        yield http_client


@pytest.fixture
async def signed_in(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Signed in as the local admin, like a browser: also for what the API key does not open
    (``api.security.SIGN_IN_ONLY``)."""
    auth = app.state.auth
    session = auth.issue_session(Principal("admin", AuthMethod.LOCAL, Role.ADMIN))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={SESSION_COOKIE: auth.encode_session(session), CSRF_COOKIE: session.csrf_token},
        headers={CSRF_HEADER: session.csrf_token},
    ) as http_client:
        yield http_client


@pytest.fixture
async def anonymous_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Without any login, like a browser on its first visit."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


@pytest.fixture(scope="session")
def _migrated_database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Migrating takes a moment, so it is done once and the file is copied for every test."""
    database = tmp_path_factory.mktemp("template") / "filmarr.db"
    upgrade_database(database, database.parent / "backups")
    return database


@pytest.fixture
async def session_factory(
    tmp_path: Path, _migrated_database: Path
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """A migrated database without the application around it."""
    database = tmp_path / "db" / "filmarr.db"
    database.parent.mkdir()
    shutil.copyfile(_migrated_database, database)
    engine = create_engine(database)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


@pytest.fixture
async def session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as db_session:
        yield db_session


@pytest.fixture
def drop_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[DropIn]:
    """``drop_in(package, "name", source)``: as if ``name.py`` had been added to the package.

    For the packages whose modules are found by themselves (API routes, settings sections, job
    handlers). Call it before the application starts. Returns the file, for a test that takes
    it away again.
    """
    added: list[str] = []

    def add(package: ModuleType, name: str, source: str) -> Path:
        folder = tmp_path / "drop-in" / package.__name__
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / f"{name}.py"
        file.write_text(source)
        if str(folder) not in package.__path__:
            monkeypatch.setattr(package, "__path__", [*package.__path__, str(folder)])
        added.append(f"{package.__name__}.{name}")
        return file

    yield add
    for module in added:
        sys.modules.pop(module, None)
