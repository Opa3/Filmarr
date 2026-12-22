import httpx
from fastapi import FastAPI

from filmarr.db.migrate import head_revision


async def test_healthz_answers_without_login(client: httpx.AsyncClient) -> None:
    response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_database_is_migrated_at_start(app: FastAPI) -> None:
    assert app.state.db_revision == head_revision()
    assert app.state.settings.database_path.is_file()


async def test_openapi_is_served_below_api(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Filmarr"
