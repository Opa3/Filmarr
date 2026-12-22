"""``GET /api/v1/titles/{id}/book`` over the whole application."""

import httpx
import pytest
from fastapi import FastAPI

from filmarr.core.books.sources import BookSources
from filmarr.core.settings.sections.books import BookSourcesSettings
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.knowledge.base import BookSeries, BookSource, TitleIdentity

from .test_sources import DUNE, Knowledge


async def add_title(app: FastAPI, **fields: object) -> int:
    values: dict[str, object] = {
        "kind": TitleKind.MOVIE,
        "tmdb_id": 438631,
        "name": "Dune",
        "sort_name": "dune",
        "year": 2021,
        "status": TitleStatus.AVAILABLE,
    }
    values.update(fields)
    async with app.state.session_factory() as session:
        title = Title(**values)
        session.add(title)
        await session.commit()
        return title.id


async def switch(app: FastAPI, *, on: bool) -> None:
    store = app.state.settings_store
    await store.update(BookSourcesSettings, {"enabled": on})


@pytest.fixture
def knowledge(app: FastAPI) -> Knowledge:
    fake = Knowledge(DUNE)
    app.state.book_sources = BookSources(fake)
    return fake


async def test_off_by_default_and_nobody_is_asked(
    client: httpx.AsyncClient, app: FastAPI, knowledge: Knowledge
) -> None:
    title_id = await add_title(app)

    response = await client.get(f"/api/v1/titles/{title_id}/book")

    assert response.status_code == 200
    assert response.json() == {"state": "off", "books": []}
    assert knowledge.asked == []


async def test_on_the_book_comes_with_its_facts(
    client: httpx.AsyncClient, app: FastAPI, knowledge: Knowledge
) -> None:
    knowledge.books = [
        BookSource(
            id="Q190192",
            is_series=False,
            titles={"de": "Der Wüstenplanet", "en": "Dune"},
            authors=("Frank Herbert",),
            series=BookSeries(names={"en": "Dune"}, position="1"),
            year=1965,
        )
    ]
    title_id = await add_title(app)
    await switch(app, on=True)

    response = await client.get(f"/api/v1/titles/{title_id}/book")

    assert response.json() == {
        "state": "found",
        "books": [
            {
                "id": "Q190192",
                "url": "https://www.wikidata.org/wiki/Q190192",
                "is_series": False,
                "titles": {"de": "Der Wüstenplanet", "en": "Dune"},
                "authors": ["Frank Herbert"],
                "series": {"names": {"en": "Dune"}, "position": "1"},
                "year": 1965,
                "audiobook": None,
            }
        ],
    }
    assert knowledge.asked == [TitleIdentity("movie", tmdb_id=438631)]


async def test_a_series_is_asked_by_its_series_numbers(
    client: httpx.AsyncClient, app: FastAPI, knowledge: Knowledge
) -> None:
    title_id = await add_title(
        app, kind=TitleKind.SERIES, tmdb_id=None, tvdb_id=121361, imdb_id="tt0944947", name="GoT"
    )
    await switch(app, on=True)

    await client.get(f"/api/v1/titles/{title_id}/book")

    assert knowledge.asked == [
        TitleIdentity("series", tmdb_id=None, tvdb_id=121361, imdb_id="tt0944947")
    ]


async def test_no_book_and_no_answer_are_told_apart(
    client: httpx.AsyncClient, app: FastAPI, knowledge: Knowledge
) -> None:
    title_id = await add_title(app)
    await switch(app, on=True)

    knowledge.books = []
    assert (await client.get(f"/api/v1/titles/{title_id}/book")).json()["state"] == "none"

    app.state.book_sources = BookSources(Knowledge(fail=True))
    assert (await client.get(f"/api/v1/titles/{title_id}/book")).json() == {
        "state": "unavailable",
        "books": [],
    }


async def test_an_unknown_title_is_not_found(
    client: httpx.AsyncClient, knowledge: Knowledge
) -> None:
    assert (await client.get("/api/v1/titles/999/book")).status_code == 404


async def test_it_needs_a_login(anonymous_client: httpx.AsyncClient) -> None:
    assert (await anonymous_client.get("/api/v1/titles/1/book")).status_code == 401
