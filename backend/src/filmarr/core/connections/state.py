"""Watching the services: when a connection is checked next, and what a check changes.

The job ``connections.check`` (``jobs/handlers/connections.py``) runs every two minutes and
checks every active connection that is due. A connection that fails is checked less and less
often, one that refuses access rarely (trying again does not help until someone changes it).
Only a change between "works" and "fails" goes into the history: ``connection.down`` and
``connection.up``.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.events import record
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.integrations.base import ServiceStatus

CHECK_EVERY = timedelta(minutes=2)
"""How often a connection that works is checked."""
LONGEST_PAUSE = timedelta(minutes=30)
"""The pause after failures doubles up to this."""
PAUSE_AFTER_REFUSAL = timedelta(minutes=30)
"""A service that refuses the credentials is asked again only after this."""
SLACK = timedelta(seconds=30)
"""A check is due a little early, so it does not miss a run of the job by a hair."""

FAILING = frozenset({ConnectionState.DOWN, ConnectionState.AUTH_FAILED})


@dataclass(frozen=True)
class CheckOutcome:
    """What one check found."""

    state: ConnectionState
    message: str = ""
    """Why it fails. Never contains credentials."""
    version: str | None = None
    instance_name: str | None = None

    @classmethod
    def of_status(cls, status: ServiceStatus) -> "CheckOutcome":
        if status.ok:
            state = ConnectionState.OK
        elif status.auth_failed:
            state = ConnectionState.AUTH_FAILED
        else:
            state = ConnectionState.DOWN
        return cls(
            state=state,
            message="" if status.ok else status.message,
            version=status.version,
            instance_name=status.instance_name,
        )

    @property
    def ok(self) -> bool:
        return self.state is ConnectionState.OK


def pause_after(connection: Connection) -> timedelta:
    """How long after its last check a connection is checked again."""
    if connection.state is ConnectionState.AUTH_FAILED:
        return PAUSE_AFTER_REFUSAL
    if connection.state is ConnectionState.DOWN and connection.failures > 1:
        doubled: timedelta = CHECK_EVERY * 2 ** (connection.failures - 1)
        return min(doubled, LONGEST_PAUSE)
    return CHECK_EVERY


def is_due(connection: Connection, now: datetime) -> bool:
    if not connection.enabled:
        return False
    if connection.checked_at is None:
        return True
    return now >= connection.checked_at + pause_after(connection) - SLACK


def apply_check(
    session: AsyncSession, connection: Connection, outcome: CheckOutcome, now: datetime
) -> str | None:
    """Store what a check found. Returns the event it recorded, if any. Does not commit."""
    was_failing = connection.state in FAILING
    connection.state = outcome.state
    connection.checked_at = now
    if outcome.state is ConnectionState.OK:
        connection.last_ok_at = now
        connection.failures = 0
        connection.last_error = None
        connection.version = outcome.version
        connection.instance_name = outcome.instance_name
    elif outcome.state in FAILING:
        connection.failures += 1
        connection.last_error = outcome.message or None
        # The last version that was seen stays on the card while the service is away.
        connection.version = outcome.version or connection.version
        connection.instance_name = outcome.instance_name or connection.instance_name
    else:
        connection.failures = 0
        connection.last_error = outcome.message or None

    data = {"kind": connection.kind.value, "name": connection.name, "state": outcome.state.value}
    if outcome.state in FAILING and not was_failing:
        if outcome.state is ConnectionState.AUTH_FAILED:
            message = f"{connection.name} lässt Filmarr nicht herein"
        else:
            message = f"{connection.name} ist nicht erreichbar"
        record(
            session,
            "connection.down",
            message,
            connection_id=connection.id,
            data={**data, "error": outcome.message},
        )
        return "connection.down"
    if outcome.ok and was_failing:
        record(
            session,
            "connection.up",
            f"{connection.name} ist wieder erreichbar",
            connection_id=connection.id,
            data=data,
        )
        return "connection.up"
    return None
