"""One detection run: look, compare with the rows, store (jobs ``problems.detect`` and
``problems.services``)."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import Readings
from filmarr.db.models.connections import Connection
from filmarr.integrations.base import ServiceKind

from .detect import from_readings, from_rows, known_connections
from .store import Changes, apply


async def detect_rows(
    session_factory: async_sessionmaker[AsyncSession],
    settings: ProblemSettings,
    *,
    now: datetime,
) -> Changes:
    """What Filmarr's own copy of the services shows. Asks no service."""
    async with session_factory() as session:
        rows = (await session.scalars(select(Connection))).all()
        known = known_connections(rows, (ServiceKind.JELLYFIN, ServiceKind.BAZARR))
        findings = await from_rows(session, settings, now=now, known=known)
        changes = await apply(session, findings, now=now)
        await session.commit()
    return changes


async def detect_services(
    session_factory: async_sessionmaker[AsyncSession],
    readings: Readings,
    settings: ProblemSettings,
    *,
    now: datetime,
) -> tuple[Changes, dict[str, str]]:
    """What the services reported about themselves (health, free space, blocked indexers;
    ``core/system/readings.py``), and the services that could not be asked, with why. The
    services are read before, so no session is open while they answer."""
    findings = from_readings(readings, settings, now=now)
    async with session_factory() as session:
        changes = await apply(session, findings, now=now)
        await session.commit()
    return changes, findings.errors
