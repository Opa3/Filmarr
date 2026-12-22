"""Watching: when a connection is due, and which changes go into the history."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.connections.state import (
    CHECK_EVERY,
    LONGEST_PAUSE,
    PAUSE_AFTER_REFUSAL,
    CheckOutcome,
    apply_check,
    is_due,
    pause_after,
)
from filmarr.core.connections.store import create_connection
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.events import Event
from filmarr.integrations.base import ServiceStatus
from tests.connections.support import cipher, radarr_draft

NOW = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
OK = CheckOutcome(ConnectionState.OK, version="6.0.4", instance_name="Radarr")
DOWN = CheckOutcome(ConnectionState.DOWN, "Radarr: not reachable")
REFUSED = CheckOutcome(ConnectionState.AUTH_FAILED, "Radarr: access denied (HTTP 401)")


@pytest.fixture
async def radarr(session: AsyncSession) -> Connection:
    connection = await create_connection(session, cipher(), radarr_draft())
    await session.commit()
    return connection


async def _events(session: AsyncSession) -> list[tuple[str, str, dict[str, object]]]:
    rows = await session.scalars(select(Event).where(Event.event_type.like("connection.%")))
    return [
        (row.event_type, row.message or "", row.data)
        for row in rows.all()
        if row.event_type in ("connection.down", "connection.up")
    ]


def test_an_answer_of_an_adapter_becomes_a_state() -> None:
    assert CheckOutcome.of_status(ServiceStatus(ok=True, version="1")) == CheckOutcome(
        ConnectionState.OK, version="1"
    )
    assert CheckOutcome.of_status(ServiceStatus(ok=False, message="gone")).state is (
        ConnectionState.DOWN
    )
    refused = CheckOutcome.of_status(ServiceStatus(ok=False, message="no", auth_failed=True))
    assert (refused.state, refused.message) == (ConnectionState.AUTH_FAILED, "no")


async def test_a_new_connection_is_due_at_once_then_every_two_minutes(
    radarr: Connection,
) -> None:
    assert is_due(radarr, NOW)

    radarr.state, radarr.checked_at = ConnectionState.OK, NOW

    assert not is_due(radarr, NOW + timedelta(minutes=1))
    # A little early is fine, so the check does not miss the run of the job by a hair.
    assert is_due(radarr, NOW + CHECK_EVERY - timedelta(seconds=10))


@pytest.mark.parametrize(
    ("failures", "pause"),
    [
        (1, CHECK_EVERY),
        (2, timedelta(minutes=4)),
        (3, timedelta(minutes=8)),
        (4, timedelta(minutes=16)),
        (5, LONGEST_PAUSE),
        (40, LONGEST_PAUSE),
    ],
)
async def test_the_pause_grows_while_a_service_is_down(
    radarr: Connection, failures: int, pause: timedelta
) -> None:
    radarr.state, radarr.failures = ConnectionState.DOWN, failures

    assert pause_after(radarr) == pause


async def test_a_refusal_is_asked_again_rarely_and_switched_off_never(
    radarr: Connection,
) -> None:
    radarr.state, radarr.failures, radarr.checked_at = ConnectionState.AUTH_FAILED, 1, NOW

    assert pause_after(radarr) == PAUSE_AFTER_REFUSAL
    assert not is_due(radarr, NOW + timedelta(minutes=10))

    radarr.enabled = False
    assert not is_due(radarr, NOW + timedelta(days=1))


async def test_only_going_down_and_coming_back_are_recorded(
    session: AsyncSession, radarr: Connection
) -> None:
    written = [
        apply_check(session, radarr, OK, NOW),
        apply_check(session, radarr, OK, NOW + CHECK_EVERY),
        apply_check(session, radarr, DOWN, NOW + 2 * CHECK_EVERY),
        apply_check(session, radarr, REFUSED, NOW + 3 * CHECK_EVERY),
        apply_check(session, radarr, OK, NOW + 4 * CHECK_EVERY),
    ]
    await session.commit()

    assert written == [None, None, "connection.down", None, "connection.up"]
    assert await _events(session) == [
        (
            "connection.down",
            "Radarr ist nicht erreichbar",
            {"kind": "radarr", "name": "Radarr", "state": "down", "error": "Radarr: not reachable"},
        ),
        (
            "connection.up",
            "Radarr ist wieder erreichbar",
            {"kind": "radarr", "name": "Radarr", "state": "ok"},
        ),
    ]


async def test_a_check_keeps_what_it_learned(session: AsyncSession, radarr: Connection) -> None:
    apply_check(session, radarr, OK, NOW)
    apply_check(session, radarr, DOWN, NOW + CHECK_EVERY)
    apply_check(session, radarr, DOWN, NOW + 2 * CHECK_EVERY)

    assert radarr.state is ConnectionState.DOWN
    assert radarr.failures == 2
    assert radarr.checked_at == NOW + 2 * CHECK_EVERY
    assert radarr.last_ok_at == NOW
    assert radarr.last_error == "Radarr: not reachable"
    # The version stays on the card while the service is away.
    assert (radarr.version, radarr.instance_name) == ("6.0.4", "Radarr")

    apply_check(session, radarr, OK, NOW + 3 * CHECK_EVERY)

    assert radarr.failures == 0
    assert not radarr.last_error


async def test_a_refusal_from_the_start_is_recorded_as_down(
    session: AsyncSession, radarr: Connection
) -> None:
    assert apply_check(session, radarr, REFUSED, NOW) == "connection.down"
    await session.commit()

    assert (await _events(session))[0][1] == "Radarr lässt Filmarr nicht herein"


async def test_a_missing_adapter_is_neither_down_nor_up(
    session: AsyncSession, radarr: Connection
) -> None:
    apply_check(session, radarr, DOWN, NOW)

    event = apply_check(
        session, radarr, CheckOutcome(ConnectionState.NO_ADAPTER, "Radarr: not yet"), NOW
    )

    assert event is None
    assert (radarr.state, radarr.failures) == (ConnectionState.NO_ADAPTER, 0)
