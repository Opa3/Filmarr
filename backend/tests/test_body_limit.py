"""Nobody can fill the memory with one request (``api/limits.py``)."""

from collections.abc import AsyncIterator

import httpx

from filmarr.api.limits import MAX_BODY_BYTES

LOGIN = "/api/v1/auth/login"


def _login_body(size: int) -> bytes:
    return b'{"username": "admin", "password": "' + b"x" * size + b'"}'


async def test_a_huge_body_is_refused(anonymous_client: httpx.AsyncClient) -> None:
    response = await anonymous_client.post(
        LOGIN, content=_login_body(MAX_BODY_BYTES), headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 413
    assert len(response.content) < 1000


async def test_a_huge_body_without_a_length_is_refused_while_it_is_read(
    anonymous_client: httpx.AsyncClient,
) -> None:
    async def pieces() -> AsyncIterator[bytes]:
        body = _login_body(2 * MAX_BODY_BYTES)
        for start in range(0, len(body), 65536):
            yield body[start : start + 65536]

    response = await anonymous_client.post(
        LOGIN, content=pieces(), headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 413


async def test_an_ordinary_body_passes(anonymous_client: httpx.AsyncClient) -> None:
    response = await anonymous_client.post(LOGIN, json={"username": "a", "password": "b"})

    assert response.status_code != 413


async def test_the_chat_agent_tools_have_the_same_ceiling(
    anonymous_client: httpx.AsyncClient,
) -> None:
    response = await anonymous_client.post("/mcp", content=b"x" * (MAX_BODY_BYTES + 1))

    assert response.status_code == 413
