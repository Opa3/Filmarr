"""Approving and declining a request from Filmarr's pages (FP-12.4), against Seerr behind
``httpx.MockTransport``."""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select

from filmarr.connections import get_connections
from filmarr.core.connections.store import ConnectionDraft, create_connection
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleKind, TitleRequest, TitleStatus
from filmarr.integrations.base import ServiceKind
from filmarr.jobs.handlers.sync import get_syncer
from tests.integrations.portal.fake_seerr import API_KEY, FakeSeerr, fixture, refused

REQUESTS = "/api/v1/requests"
AT = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def movie_request(status: int) -> Any:
    data = fixture("request_movie")
    data["status"] = status
    return data


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/request/44", movie_request(1), movie_request(2))
    fake.on("POST", "/request/44/approve", movie_request(2))
    fake.on("POST", "/request/44/decline", movie_request(3))
    return fake


@pytest.fixture
async def request_id(app: FastAPI, seerr: FakeSeerr) -> int:
    """A waiting request for "Poor Things" in Filmarr, and Seerr behind the mock."""
    await app.state.job_worker.stop()  # sync.now would ask the mock for more than it knows
    get_connections(app.state.context).use_transport(ServiceKind.SEERR, seerr.transport())
    async with app.state.session_factory() as session:
        connection = await create_connection(
            session,
            app.state.cipher,
            ConnectionDraft(
                kind=ServiceKind.SEERR, base_url="http://seerr:5055", api_key=SecretStr(API_KEY)
            ),
        )
        title = Title(
            kind=TitleKind.MOVIE,
            tmdb_id=792307,
            name="Poor Things",
            sort_name="poor things",
            year=2023,
            status=TitleStatus.REQUESTED,
        )
        session.add(title)
        await session.flush()
        row = TitleRequest(
            title_id=title.id,
            connection_id=connection.id,
            service_id=44,
            status="pending",
            requested_by_name="Mara",
            requested_at=AT,
            changed_at=AT,
        )
        session.add(row)
        await session.commit()
        return row.id


async def _actions(app: FastAPI) -> list[Event]:
    async with app.state.session_factory() as session:
        return list(
            (
                await session.scalars(
                    select(Event).where(Event.event_type.startswith("action.")).order_by(Event.id)
                )
            ).all()
        )


async def _title(app: FastAPI) -> tuple[Title, TitleRequest, list[Event]]:
    """The title, its request and its history."""
    async with app.state.session_factory() as session:
        title = (await session.scalars(select(Title))).one()
        row = (await session.scalars(select(TitleRequest))).one()
        history = list(
            (
                await session.scalars(
                    select(Event).where(Event.event_type.startswith("request.")).order_by(Event.id)
                )
            ).all()
        )
        return title, row, history


async def test_approving_a_waiting_request(
    app: FastAPI, client: httpx.AsyncClient, seerr: FakeSeerr, request_id: int
) -> None:
    response = await client.post(f"{REQUESTS}/{request_id}/approve")

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"
    assert seerr.called("POST", "/request/44/approve")
    [action] = await _actions(app)
    assert action.event_type == "action.request_approved"
    assert action.actor == "user:api"
    assert action.message == "api hat die Anfrage für „Poor Things“ freigegeben"
    assert action.data["request_id"] == 44
    assert action.data["requested_by"] == "mara"  # what Seerr says now
    assert action.title_id is not None
    # The page shows the new state at once; the sync looks at Seerr soon for the rest.
    title, row, [approved] = await _title(app)
    assert row.status == "approved"
    assert title.status == TitleStatus.APPROVED
    assert approved.event_type == "request.approved"
    assert approved.title_id == title.id
    assert approved.data["decided_by"] == "api"
    assert approved.message == "Anfrage für „Poor Things“ freigegeben von api"
    assert get_syncer(app.state.context).nudged


async def test_declining_with_a_reason(
    app: FastAPI, client: httpx.AsyncClient, seerr: FakeSeerr, request_id: int
) -> None:
    seerr.on("GET", "/request/44", movie_request(1), movie_request(3))

    response = await client.post(
        f"{REQUESTS}/{request_id}/decline", json={"reason": "  Haben wir schon auf DVD  "}
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "declined"
    assert seerr.called("POST", "/request/44/decline")[0].body is None
    [action] = await _actions(app)
    assert action.event_type == "action.request_declined"
    assert action.data["reason"] == "Haben wir schon auf DVD"
    assert action.message is not None
    assert action.message.endswith("abgelehnt: Haben wir schon auf DVD")
    title, row, [declined] = await _title(app)
    assert (row.status, title.status) == ("declined", TitleStatus.DECLINED)
    assert declined.event_type == "request.declined"
    assert declined.data["reason"] == "Haben wir schon auf DVD"


async def test_declining_without_a_reason(
    app: FastAPI, client: httpx.AsyncClient, request_id: int
) -> None:
    response = await client.post(f"{REQUESTS}/{request_id}/decline")

    assert response.status_code == 200, response.text
    [action] = await _actions(app)
    assert "reason" not in action.data


async def test_a_request_that_no_longer_waits(
    app: FastAPI, client: httpx.AsyncClient, seerr: FakeSeerr, request_id: int
) -> None:
    seerr.on("GET", "/request/44", movie_request(2))

    response = await client.post(f"{REQUESTS}/{request_id}/approve")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert (detail["code"], detail["reason"]) == ("refused", "wrong_state")
    assert "only a pending one" in detail["message"]
    assert await _actions(app) == []
    _, row, history = await _title(app)
    assert (row.status, history) == ("pending", [])


async def test_seerrs_csrf_protection_is_named(
    app: FastAPI, client: httpx.AsyncClient, seerr: FakeSeerr, request_id: int
) -> None:
    seerr.on("POST", "/request/44/approve", refused(403, "invalid csrf token"))

    response = await client.post(f"{REQUESTS}/{request_id}/approve")

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["code"] == "csrf"
    assert "CSRF" in detail["message"]
    assert await _actions(app) == []


async def test_seerr_not_reachable(
    client: httpx.AsyncClient, seerr: FakeSeerr, request_id: int
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    seerr.on("POST", "/request/44/approve", down)

    response = await client.post(f"{REQUESTS}/{request_id}/approve")

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "unreachable"


async def test_unknown_request(client: httpx.AsyncClient, request_id: int) -> None:
    response = await client.post(f"{REQUESTS}/{request_id + 1}/approve")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "unknown_request"


async def test_without_seerr(app: FastAPI, client: httpx.AsyncClient, request_id: int) -> None:
    async with app.state.session_factory() as session:
        connection = (await session.scalars(select(Connection))).one()
        connection.enabled = False
        await session.commit()

    response = await client.post(f"{REQUESTS}/{request_id}/approve")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "no_seerr"


async def test_a_reason_is_at_most_500_characters(
    client: httpx.AsyncClient, request_id: int
) -> None:
    response = await client.post(f"{REQUESTS}/{request_id}/decline", json={"reason": "x" * 501})

    assert response.status_code == 422
