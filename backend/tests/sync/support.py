"""The demo world as the services of a sync under test, on a clock the test moves."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import to_config
from filmarr.core.crypto import SecretCipher
from filmarr.core.sync import Syncer
from filmarr.core.titles.events import EVENT_TYPES
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import Title, TitleKind
from filmarr.demo import DemoWorld, prepare_demo_connections
from filmarr.demo.adapters import adapter_for
from filmarr.integrations.base import ConnectionConfig, IntegrationUnavailableError, ServiceKind

START = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@dataclass
class Clock:
    now: datetime = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@dataclass
class DemoServices:
    """What ``Connections`` is in the application: the configs of the connections and their
    adapters, here all of the demo world. Kinds in ``off`` count as switched off, kinds in
    ``down`` refuse every call."""

    world: DemoWorld
    configs: dict[ServiceKind, ConnectionConfig]
    off: set[ServiceKind] = field(default_factory=set)
    down: set[ServiceKind] = field(default_factory=set)

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        return None if kind in self.off else self.configs.get(kind)

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[object]:
        if config.kind in self.down:
            return _refusing(config)
        return adapter_for(config.kind, self.world, config.name)


@asynccontextmanager
async def _refusing(config: ConnectionConfig) -> AsyncIterator[object]:
    raise IntegrationUnavailableError(f"{config.name}: connection refused")
    yield  # pragma: no cover


@dataclass
class SyncWorld:
    session_factory: async_sessionmaker[AsyncSession]
    clock: Clock
    world: DemoWorld
    services: DemoServices
    syncer: Syncer

    async def all_beats(self) -> None:
        await self.syncer.slow()
        await self.syncer.medium()
        await self.syncer.fast()

    async def make_all_due(self) -> None:
        """As if every source's pause were over."""
        async with self.session_factory() as session:
            await session.execute(update(SyncState).values(next_run_at=None))
            await session.commit()

    async def title(self, name: str, kind: TitleKind | None = None) -> Title:
        async with self.session_factory() as session:
            statement = select(Title).where(Title.name == name)
            if kind is not None:
                statement = statement.where(Title.kind == kind)
            return (await session.scalars(statement)).one()

    async def events(self) -> list[Event]:
        async with self.session_factory() as session:
            return list(
                (
                    await session.scalars(
                        select(Event).where(Event.event_type.in_(EVENT_TYPES)).order_by(Event.id)
                    )
                ).all()
            )

    async def state(self, source: str) -> SyncState | None:
        async with self.session_factory() as session:
            return await session.get(SyncState, source)


async def sync_world(session_factory: async_sessionmaker[AsyncSession], key_dir: Path) -> SyncWorld:
    cipher = SecretCipher.load_or_create(key_dir / "secret.key")
    await prepare_demo_connections(session_factory, cipher)
    async with session_factory() as session:
        configs = {
            row.kind: to_config(row, cipher)
            for row in (await session.scalars(select(Connection))).all()
        }
    clock = Clock()
    world = DemoWorld.at(START, clock)
    services = DemoServices(world, configs)
    return SyncWorld(
        session_factory, clock, world, services, Syncer(session_factory, services, clock=clock)
    )
