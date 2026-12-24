"""Application factory: assembles the parts of Filmarr.

New API modules, job handlers, settings sections and models are found by themselves (see
``docs/entwicklung.md``). Something that has to exist once per application and is shared is a
service of the ``AppContext``. Neither needs a change in this file.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from filmarr import __version__
from filmarr.api.docs import mount_docs
from filmarr.api.headers import SecurityHeadersMiddleware
from filmarr.api.health import router as health_router
from filmarr.api.hooks import router as hooks_router
from filmarr.api.limits import BodyLimitMiddleware
from filmarr.api.mcp import mount_mcp
from filmarr.api.metrics import router as metrics_router
from filmarr.api.security import AuthMiddleware
from filmarr.api.spa import SPA_FALLBACK, mount_spa
from filmarr.api.v1 import build_router
from filmarr.backup import InstanceLock, StartRestore, apply_pending_restore
from filmarr.config import Settings, get_settings
from filmarr.context import AppContext
from filmarr.core.auth import AuthService
from filmarr.core.books.sources import BookSources
from filmarr.core.crypto import SecretCipher
from filmarr.core.events import record
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.auth import OidcSettings
from filmarr.core.titles.posters import PosterCache
from filmarr.db.base import utcnow
from filmarr.db.engine import create_engine, create_session_factory
from filmarr.db.migrate import upgrade_database
from filmarr.demo import ADAPTER_MODULE as DEMO_ADAPTER_MODULE
from filmarr.demo import prepare_demo_connections
from filmarr.demo.books import DemoBooks
from filmarr.integrations.identity import OidcProvider
from filmarr.integrations.images.web import WebImages
from filmarr.integrations.knowledge.base import BookKnowledge
from filmarr.integrations.knowledge.wikidata import WikidataBooks
from filmarr.integrations.registry import ADAPTER_MODULES
from filmarr.jobs import JobQueue, JobRegistry, JobWorker
from filmarr.jobs.handlers import register_handlers
from filmarr.logbuffer import LogBuffer
from filmarr.logging import configure_logging

logger = logging.getLogger(__name__)


def build_identity_provider(oidc: OidcSettings) -> OidcProvider:
    """Keycloak login. Built for each login, so changed settings apply at once."""
    return OidcProvider(
        oidc.issuer_url,
        oidc.client_id,
        oidc.client_secret.get_secret_value() if oidc.client_secret else None,
        name=oidc.provider_name or "Keycloak",
        username_claim=oidc.username_claim or "preferred_username",
    )


def use_demo_adapters() -> Callable[[], None]:
    """``FILMARR_DEMO=1``: every connection talks to the demo world. Returns the way back."""
    before = dict(ADAPTER_MODULES)
    ADAPTER_MODULES.update(dict.fromkeys(before, DEMO_ADAPTER_MODULE))
    return lambda: ADAPTER_MODULES.update(before)


async def _record_restore(
    session_factory: async_sessionmaker[AsyncSession], restore: StartRestore
) -> None:
    """The history of the restored database tells what happened at this start."""
    async with session_factory() as session:
        if restore.error is not None:
            record(
                session,
                "system.restore_failed",
                f"Wiederherstellung von {restore.backup} fehlgeschlagen, der bisherige Stand "
                f"blieb: {restore.error}",
                data={"backup": restore.backup, "error": restore.error},
            )
        else:
            record(
                session,
                "system.restored",
                f"Sicherung {restore.backup} eingespielt"
                + (
                    f", der vorige Stand liegt in {restore.safety_backup}"
                    if restore.safety_backup
                    else ""
                ),
                data={"backup": restore.backup, "safety_backup": restore.safety_backup},
            )
        await session.commit()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Whatever the start has opened is closed again in reverse order, also when a later
        # step of the start fails.
        async with AsyncExitStack() as stack:
            configure_logging(settings.log_level, settings.log_format)
            log_buffer = LogBuffer()
            log_buffer.install()
            stack.callback(log_buffer.uninstall)
            app.state.logs = log_buffer
            logger.info("Starting Filmarr %s", __version__)
            if "*" in settings.forwarded_allow_ips:
                logger.warning(
                    "FORWARDED_ALLOW_IPS=* lets everyone choose the address that failed logins "
                    "are counted for. Enter the address of the reverse proxy instead "
                    "(docs/anmeldung.md)."
                )

            settings.config_dir.mkdir(parents=True, exist_ok=True)
            # One Filmarr per config directory; ``filmarr restore`` checks the same lock.
            instance_lock = InstanceLock(settings.config_dir)
            instance_lock.acquire()
            stack.callback(instance_lock.release)
            # A restore marked on the page "System" runs now, before anything opens the
            # database (docs/betrieb.md, "Wiederherstellen").
            restore = await asyncio.to_thread(apply_pending_restore, settings)
            migration = await asyncio.to_thread(
                upgrade_database, settings.database_path, settings.backup_dir
            )

            engine = create_engine(settings.database_path)
            stack.push_async_callback(engine.dispose)
            session_factory = create_session_factory(engine)
            if restore is not None:
                await _record_restore(session_factory, restore)
            cipher = await asyncio.to_thread(SecretCipher.load_or_create, settings.secret_key_path)
            if settings.demo:
                logger.warning("Demo mode: every connection talks to the demo world")
                stack.callback(use_demo_adapters())
                await prepare_demo_connections(session_factory, cipher)
            settings_store = SettingsStore(session_factory, cipher)
            await settings_store.load()
            auth = AuthService(
                settings_store, build_identity_provider, config_dir=settings.config_dir
            )
            await auth.start()

            job_registry = JobRegistry()
            jobs = JobQueue(session_factory, job_registry)
            context = AppContext(
                config=settings,
                session_factory=session_factory,
                cipher=cipher,
                settings_store=settings_store,
                jobs=jobs,
            )
            stack.push_async_callback(context.aclose)
            # Before the worker starts: a queued job whose kind is unknown when the worker sees
            # it is marked as failed.
            register_handlers(job_registry, context)

            app.state.settings = settings
            app.state.engine = engine
            app.state.session_factory = session_factory
            app.state.cipher = cipher
            app.state.settings_store = settings_store
            app.state.auth = auth
            images = WebImages()
            stack.push_async_callback(images.aclose)
            app.state.posters = PosterCache(settings.config_dir / "posters", images)
            knowledge: BookKnowledge = DemoBooks() if settings.demo else WikidataBooks()
            stack.push_async_callback(knowledge.aclose)
            app.state.book_sources = BookSources(knowledge)
            app.state.job_registry = job_registry
            app.state.jobs = jobs
            app.state.context = context
            app.state.db_revision = migration.current_revision
            app.state.restore_outcome = restore
            app.state.started_at = time.monotonic()
            app.state.started_at_time = utcnow()

            job_worker = JobWorker(jobs)
            await job_worker.start()
            stack.push_async_callback(job_worker.stop)
            app.state.job_worker = job_worker

            yield
        logger.info("Filmarr stopped")

    app = FastAPI(
        title="Filmarr",
        version=__version__,
        lifespan=lifespan,
        # Filmarr's own page, with Swagger UI at a fixed version (api/docs.py).
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    # Added last, called first: X-Forwarded-For from FORWARDED_ALLOW_IPS is applied before the
    # login looks at the address of the browser and at http or https.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(AuthMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, page=settings.static_dir / SPA_FALLBACK)
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=settings.forwarded_allow_ips)
    app.include_router(health_router)
    # For Prometheus, outside /api like /healthz: it checks the API key itself.
    app.include_router(metrics_router)
    app.include_router(build_router(), prefix="/api/v1")
    # Webhooks of the services, without a login: they prove themselves with a secret.
    app.include_router(hooks_router, prefix="/api/hooks")
    # Tools for the chat agent, outside /api: it proves itself with a token of its own
    # (api/mcp.py, docs/hermes.md).
    mount_mcp(app)
    mount_docs(app)
    mount_spa(app, settings.static_dir)
    return app
