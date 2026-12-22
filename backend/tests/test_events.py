"""The history: writing events and reading them over the API."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.auth import AuthMethod, Principal, Role
from filmarr.core.events import HERMES, SYSTEM, record
from filmarr.db.models.events import Event

NOON = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


async def test_an_event_is_written_with_the_callers_change(session: AsyncSession) -> None:
    event = record(session, "connection.down", "Radarr antwortet nicht", connection_id=3)
    assert event.id is None  # nothing is written before the caller commits

    await session.commit()

    stored = (await session.scalars(select(Event))).one()
    assert stored.id == 1
    assert (stored.event_type, stored.actor, stored.message) == (
        "connection.down",
        SYSTEM,
        "Radarr antwortet nicht",
    )
    assert (stored.data, stored.connection_id, stored.title_id) == ({}, 3, None)
    assert datetime.now(UTC) - stored.occurred_at < timedelta(minutes=1)


async def test_an_event_names_who_caused_it(session: AsyncSession) -> None:
    mara = Principal(name="mara", method=AuthMethod.OIDC, role=Role.ADMIN)
    record(session, "action.approved", "Freigabe für Dune", actor=mara.actor, title_id=7)
    record(session, "action.approved", "Freigabe für Arrival", actor=HERMES, data={"via": "chat"})
    await session.commit()

    actors = (await session.scalars(select(Event.actor).order_by(Event.id))).all()

    assert actors == ["user:mara", "hermes"]


async def test_an_event_can_carry_the_time_it_happened(session: AsyncSession) -> None:
    record(session, "download.finished", "Fertig", occurred_at=NOON - timedelta(hours=3))
    await session.commit()

    stored = (await session.scalars(select(Event))).one()

    assert stored.occurred_at == NOON - timedelta(hours=3)


@pytest.mark.parametrize("event_type", ["", "restart", ".restart", "system.", "."])
async def test_the_type_names_area_and_what_happened(
    session: AsyncSession, event_type: str
) -> None:
    with pytest.raises(ValueError, match=r"area\.what"):
        record(session, event_type, "x")


async def test_a_time_without_a_zone_is_refused(session: AsyncSession) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        record(session, "download.finished", "x", occurred_at=datetime(2026, 12, 9, 12, 0))


async def test_ids_are_never_handed_out_twice(session: AsyncSession) -> None:
    # Readers of the history (notifications, reports to Hermes) remember the last ID they saw.
    record(session, "system.start", "one")
    last = record(session, "system.start", "two")
    await session.commit()
    await session.delete(last)
    await session.commit()

    again = record(session, "system.start", "three")
    await session.commit()

    assert again.id == 3


# ------------------------------------------------------------------------------------- API


@pytest.fixture
async def history(app: FastAPI) -> list[int]:
    """Five events, written in an order that differs from when they happened."""
    async with app.state.session_factory() as session:
        events = [
            record(
                session,
                "connection.down",
                "Radarr antwortet nicht",
                connection_id=1,
                occurred_at=NOON,
            ),
            record(
                session,
                "action.approved",
                "Freigabe für Dune",
                actor="user:mara",
                connection_id=2,
                title_id=7,
                data={"request": 11},
                occurred_at=NOON + timedelta(minutes=5),
            ),
            record(
                session,
                "action.declined",
                "Abgelehnt: Cats",
                actor=HERMES,
                title_id=8,
                occurred_at=NOON + timedelta(minutes=10),
            ),
            record(
                session,
                "connection.up",
                "Radarr antwortet wieder",
                connection_id=1,
                occurred_at=NOON + timedelta(minutes=15),
            ),
            # Learned late: it happened before everything else.
            record(
                session,
                "download.finished",
                "Dune ist geladen",
                title_id=7,
                occurred_at=NOON - timedelta(hours=1),
            ),
        ]
        await session.commit()
        return [event.id for event in events]


async def _types(client: httpx.AsyncClient, **params: object) -> list[str]:
    response = await client.get("/api/v1/events", params={k: str(v) for k, v in params.items()})
    assert response.status_code == 200, response.text
    return [event["event_type"] for event in response.json()]


@pytest.mark.usefixtures("history")
async def test_events_are_listed_newest_first_by_when_they_happened(
    client: httpx.AsyncClient,
) -> None:
    events = (await client.get("/api/v1/events")).json()

    assert [event["event_type"] for event in events] == [
        "connection.up",
        "action.declined",
        "action.approved",
        "connection.down",
        "download.finished",
    ]
    assert events[2] == {
        "id": events[2]["id"],
        "occurred_at": "2026-12-09T12:05:00Z",
        "event_type": "action.approved",
        "actor": "user:mara",
        "message": "Freigabe für Dune",
        "data": {"request": 11},
        "connection_id": 2,
        "title_id": 7,
    }


@pytest.mark.usefixtures("history")
async def test_events_can_be_filtered(client: httpx.AsyncClient) -> None:
    assert await _types(client, event_type="connection.down") == ["connection.down"]
    # A type that ends in a dot means the whole area.
    assert await _types(client, event_type="action.") == ["action.declined", "action.approved"]
    assert await _types(client, event_type="action") == []
    assert await _types(client, actor="hermes") == ["action.declined"]
    assert await _types(client, actor="user:mara") == ["action.approved"]
    assert await _types(client, connection_id=1) == ["connection.up", "connection.down"]
    assert await _types(client, title_id=7) == ["action.approved", "download.finished"]
    assert await _types(client, title_id=7, event_type="action.") == ["action.approved"]
    assert await _types(client, since="2026-12-09T12:10:00Z") == [
        "connection.up",
        "action.declined",
    ]
    assert await _types(client, title_id=999) == []


@pytest.mark.usefixtures("history")
async def test_events_come_in_pages(client: httpx.AsyncClient) -> None:
    assert await _types(client, limit=2) == ["connection.up", "action.declined"]
    assert await _types(client, limit=2, offset=2) == ["action.approved", "connection.down"]
    assert await _types(client, limit=2, offset=4) == ["download.finished"]
    assert (await client.get("/api/v1/events", params={"limit": 0})).status_code == 422
    assert (await client.get("/api/v1/events", params={"limit": 501})).status_code == 422


@pytest.mark.usefixtures("history")
async def test_a_percent_sign_in_the_filter_is_no_wildcard(client: httpx.AsyncClient) -> None:
    assert await _types(client, event_type="%.") == []
    assert await _types(client, event_type="a_tion.") == []


async def test_the_history_needs_a_login(anonymous_client: httpx.AsyncClient) -> None:
    assert (await anonymous_client.get("/api/v1/events")).status_code == 401
