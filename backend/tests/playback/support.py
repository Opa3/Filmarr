"""Helpers for the tests of the playbacks: the demo world, and Jellyfin played by
``FakeJellyfin`` behind the real adapter."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import httpx
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import ConnectionDraft, create_connection, to_config
from filmarr.core.crypto import SecretCipher
from filmarr.core.playback.watcher import Watcher
from filmarr.db.models.connections import Connection
from filmarr.db.models.playback import Playback
from filmarr.integrations.base import ConnectionConfig, IntegrationUnavailableError, ServiceKind
from filmarr.integrations.mediaserver import jellyfin
from tests.integrations.mediaserver.fake_jellyfin import API_KEY, FakeJellyfin
from tests.sync.support import Clock, SyncWorld, sync_world


@dataclass
class FakeServices:
    """One Jellyfin connection, answered by ``FakeJellyfin``. ``down`` refuses every call."""

    config_: ConnectionConfig
    fake: FakeJellyfin = field(default_factory=FakeJellyfin)
    down: bool = False

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        return self.config_ if kind is ServiceKind.JELLYFIN else None

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[object]:
        if self.down:
            return _refusing(config)
        return jellyfin.build(config, transport=httpx.MockTransport(self.fake))


@asynccontextmanager
async def _refusing(config: ConnectionConfig) -> AsyncIterator[object]:
    raise IntegrationUnavailableError(f"{config.name}: connection refused")
    yield  # pragma: no cover


@dataclass
class FakeWorld:
    session_factory: async_sessionmaker[AsyncSession]
    clock: Clock
    services: FakeServices
    watcher: Watcher

    @property
    def fake(self) -> FakeJellyfin:
        return self.services.fake

    @property
    def connection_id(self) -> int:
        return self.services.config_.id

    async def playbacks(self) -> list[Playback]:
        return await playbacks(self.session_factory)


async def fake_world(
    session_factory: async_sessionmaker[AsyncSession], key_dir: Path, clock: Clock
) -> FakeWorld:
    cipher = SecretCipher.load_or_create(key_dir / "secret.key")
    async with session_factory() as session:
        await create_connection(
            session,
            cipher,
            ConnectionDraft(
                kind=ServiceKind.JELLYFIN,
                name="Jellyfin",
                base_url="http://jellyfin:8096",
                api_key=SecretStr(API_KEY),
            ),
            actor="test",
        )
        await session.commit()
        row = (await session.scalars(select(Connection))).one()
        config = to_config(row, cipher)
    services = FakeServices(config)
    return FakeWorld(
        session_factory, clock, services, Watcher(session_factory, services, clock=clock)
    )


@dataclass
class DemoWatch:
    """The demo world with its sync, and a watcher on the same clock."""

    sync: SyncWorld
    watcher: Watcher

    @property
    def clock(self) -> Clock:
        return self.sync.clock

    async def playbacks(self) -> list[Playback]:
        return await playbacks(self.sync.session_factory)

    async def later(self, minutes: float) -> None:
        self.clock.advance(minutes=minutes)


async def demo_watch(session_factory: async_sessionmaker[AsyncSession], key_dir: Path) -> DemoWatch:
    world = await sync_world(session_factory, key_dir)
    await world.all_beats()
    watcher = Watcher(session_factory, world.services, clock=world.clock)
    return DemoWatch(world, watcher)


async def playbacks(session_factory: async_sessionmaker[AsyncSession]) -> list[Playback]:
    async with session_factory() as session:
        return list(
            (
                await session.scalars(select(Playback).order_by(Playback.started_at, Playback.id))
            ).all()
        )


MINUTE = timedelta(minutes=1)
