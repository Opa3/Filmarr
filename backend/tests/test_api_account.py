"""The account of the person logged in: what they have seen of the introduction (FP-20)."""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.core.auth import AuthService
from filmarr.db.models.users import User

PASSWORD = "Filmabend im Advent 2026"


@pytest.fixture
async def browser(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Logged in as the local admin ``mara``, with a session cookie (no API key)."""
    auth: AuthService = app.state.auth
    code = auth._setup_code
    assert code is not None
    await auth.setup(code=code, username="mara", password=PASSWORD, client="test")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/login", json={"username": "mara", "password": PASSWORD}
        )
        assert response.status_code == 200
        client.headers["X-CSRF-Token"] = client.cookies["filmarr_csrf"]
        yield client


async def test_a_new_account_has_seen_nothing(browser: httpx.AsyncClient) -> None:
    response = await browser.get("/api/v1/account")

    assert response.status_code == 200
    assert response.json() == {"name": "mara", "seen": [], "stored": True}


async def test_seen_is_kept_at_the_account_and_only_grows(
    browser: httpx.AsyncClient, app: FastAPI
) -> None:
    first = await browser.post("/api/v1/account/seen", json={"hints": ["setup"]})
    again = await browser.post("/api/v1/account/seen", json={"hints": ["setup", "setup"]})
    read = await browser.get("/api/v1/account")

    assert first.status_code == 200
    assert first.json()["seen"] == ["setup"]
    assert again.json()["seen"] == ["setup"]
    assert read.json()["seen"] == ["setup"]
    async with app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.login == "mara"))
    assert user is not None and user.seen_hints == ["setup"]


async def test_the_parts_come_back_in_their_order(browser: httpx.AsyncClient) -> None:
    await browser.post("/api/v1/account/seen", json={"hints": ["tour"]})
    both = await browser.post("/api/v1/account/seen", json={"hints": ["setup"]})

    assert both.json()["seen"] == ["setup", "tour"]


async def test_hints_it_does_not_know_are_refused(browser: httpx.AsyncClient) -> None:
    unknown = await browser.post("/api/v1/account/seen", json={"hints": ["everything"]})
    empty = await browser.post("/api/v1/account/seen", json={"hints": []})

    assert unknown.status_code == 422
    assert empty.status_code == 422


async def test_values_of_a_newer_version_are_left_out(
    browser: httpx.AsyncClient, app: FastAPI
) -> None:
    async with app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.login == "mara"))
        assert user is not None
        user.seen_hints = ["later_feature", "setup"]
        await session.commit()

    read = await browser.get("/api/v1/account")
    added = await browser.post("/api/v1/account/seen", json={"hints": ["setup"]})

    assert read.json()["seen"] == ["setup"]
    assert added.json()["seen"] == ["setup"]
    async with app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.login == "mara"))
    assert user is not None and user.seen_hints == ["later_feature", "setup"]


async def test_the_api_key_has_no_account(client: httpx.AsyncClient) -> None:
    read = await client.get("/api/v1/account")
    write = await client.post("/api/v1/account/seen", json={"hints": ["setup"]})

    assert read.status_code == 200
    assert read.json() == {"name": "api", "seen": [], "stored": False}
    assert write.status_code == 409
    assert write.json()["detail"] == {"code": "no_account"}
