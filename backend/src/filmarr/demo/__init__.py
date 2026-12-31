"""The demo world (FP-24.1): Filmarr without a single real service.

With ``FILMARR_DEMO=1`` every connection talks to the demo world instead of a real service
(``main.py`` points the adapter registry at ``filmarr.demo.adapters``), and a connection of each
of the eight kinds is created if there is none yet. Use a config directory of its own for it:
the demo connections are ordinary rows of the database.

The world begins when the demo connections were made and keeps that time across restarts:
otherwise every restart would play its first minutes again, and Filmarr would see the same
episodes arrive in Jellyfin twice. What somebody requested in the demo (``asked.py``) lives in
memory and is gone after a restart.

The core tests use the same world, at a clock of their own (``DemoWorld.at``). See
``docs/abgleich.md``.
"""

import logging
from datetime import datetime

from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.kinds import kind_info
from filmarr.core.connections.store import ConnectionDraft, connection_of_kind, create_connection
from filmarr.core.crypto import SecretCipher
from filmarr.db.models.connections import Connection
from filmarr.integrations.base import ServiceKind

from . import adapters
from .world import DemoWorld

__all__ = ["ADAPTER_MODULE", "DemoWorld", "demo_base_url", "prepare_demo_connections"]

logger = logging.getLogger(__name__)

ADAPTER_MODULE = "filmarr.demo.adapters"
"""The module that builds the adapters of every kind in demo mode."""

DEMO_API_KEY = "filmarr-demo-without-a-secret"
"""What the demo connections carry where a real one needs an API key. It opens nothing."""


def demo_base_url(kind: ServiceKind) -> str:
    """The address of a demo service. ``.invalid`` never resolves, so nothing leaves Filmarr."""
    return f"http://{kind.value}.demo.invalid"


async def prepare_demo_connections(
    session_factory: async_sessionmaker[AsyncSession], cipher: SecretCipher
) -> list[ServiceKind]:
    """Create the connection of each kind that is still missing, and let the shared world begin
    when the first demo connection was made. Returns the kinds created."""
    created: list[ServiceKind] = []
    async with session_factory() as session:
        for kind in ServiceKind:
            if kind is ServiceKind.TDARR:
                continue  # the demo world converts nothing
            if await connection_of_kind(session, kind) is not None:
                continue
            await create_connection(
                session,
                cipher,
                ConnectionDraft(
                    kind=kind,
                    name=f"{kind_info(kind).label} (Demo)",
                    base_url=demo_base_url(kind),
                    api_key=SecretStr(DEMO_API_KEY),
                ),
                actor="demo",
            )
            created.append(kind)
        await session.commit()
        began: datetime | None = await session.scalar(
            select(func.min(Connection.created_at)).where(
                Connection.base_url.like("%.demo.invalid")
            )
        )
    if began is not None:
        adapters.begin_at(began)
    if created:
        logger.info(
            "Demo mode: created connections for %s", ", ".join(kind.value for kind in created)
        )
    return created
