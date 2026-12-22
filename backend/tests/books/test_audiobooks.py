"""The audiobook of a book from AudioARR, on the card of the book (``docs/buchvorlagen.md``)."""

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from filmarr.connections import build_audioarr, get_companions
from filmarr.core.books.audiobooks import audiobook_of, audiobooks_of
from filmarr.core.books.sources import BookSources
from filmarr.core.settings.sections.audioarr import AudioarrSettings
from filmarr.core.settings.sections.books import BookSourcesSettings
from filmarr.integrations.knowledge.base import BookSource

from ..companion.fake_audioarr import (
    AUDIOARR_KEY,
    AUDIOARR_PUBLIC_URL,
    AUDIOARR_URL,
    FakeAudioarr,
)
from .test_api import add_title
from .test_sources import DUNE, Knowledge

PATH = "/api/v1/links/audiobook"
FOUND: dict[str, Any] = {
    "state": "found",
    "audiobook": {
        "asin": "B0DUNEDE01",
        "title": "Der Wüstenplanet",
        "authors": ["Frank Herbert"],
        "narrators": ["Reinhard Kuhnert"],
        "language": "de",
        "path": "/app/books/B0DUNEDE01",
        "owned": True,
        "requested": False,
    },
}


@pytest.fixture
async def audioarr(app: FastAPI) -> FakeAudioarr:
    """AudioARR is set up (with a public address) and answers like a real one."""
    fake = FakeAudioarr(routes={PATH: FOUND})
    get_companions(app.state.context).use_audioarr_transport(fake.transport)
    await app.state.settings_store.update(
        AudioarrSettings,
        {"url": AUDIOARR_URL, "api_key": AUDIOARR_KEY, "public_url": AUDIOARR_PUBLIC_URL},
    )
    await app.state.settings_store.update(BookSourcesSettings, {"enabled": True})
    app.state.book_sources = BookSources(Knowledge(DUNE))
    return fake


async def card(client: httpx.AsyncClient, app: FastAPI) -> dict[str, object]:
    title_id = await add_title(app)
    response = await client.get(f"/api/v1/titles/{title_id}/book")
    assert response.status_code == 200, response.text
    book: dict[str, object] = response.json()["books"][0]
    return book


async def test_the_audiobook_comes_with_a_link_into_audioarr(
    client: httpx.AsyncClient, app: FastAPI, audioarr: FakeAudioarr
) -> None:
    book = await card(client, app)

    assert book["audiobook"] == {
        "asin": "B0DUNEDE01",
        "title": "Der Wüstenplanet",
        "authors": ["Frank Herbert"],
        "narrators": ["Reinhard Kuhnert"],
        "language": "de",
        "url": f"{AUDIOARR_PUBLIC_URL}/app/books/B0DUNEDE01",
        "owned": True,
        "requested": False,
    }
    asked = audioarr.requests[-1]
    assert asked.headers["x-api-key"] == AUDIOARR_KEY
    # Both titles and the author, each as a parameter of its own.
    assert asked.url.params.get_list("title") == ["Der Wüstenplanet", "Dune"]
    assert asked.url.params.get_list("author") == ["Frank Herbert"]


async def test_without_audioarr_the_card_has_the_book_alone(
    client: httpx.AsyncClient, app: FastAPI, audioarr: FakeAudioarr
) -> None:
    await app.state.settings_store.update(AudioarrSettings, {"url": ""})

    book = await card(client, app)

    assert book["audiobook"] is None
    assert audioarr.requests == []


@pytest.mark.parametrize("trouble", ["down", "refused", "none", "outdated", "nonsense"])
async def test_whatever_goes_wrong_the_card_has_the_book_alone(
    client: httpx.AsyncClient, app: FastAPI, audioarr: FakeAudioarr, trouble: str
) -> None:
    match trouble:
        case "down":
            audioarr.down = True
        case "refused":
            await app.state.settings_store.update(
                AudioarrSettings, {"api_key": "wrong-key-0123456789abcdef"}
            )
        case "none":
            audioarr.routes[PATH] = {"state": "none", "audiobook": None}
        case "outdated":  # an AudioARR from before the route
            del audioarr.routes[PATH]
        case _:
            audioarr.routes[PATH] = {"hello": "world"}

    book = await card(client, app)

    assert book["audiobook"] is None


async def test_a_path_that_is_no_path_is_not_a_link(
    client: httpx.AsyncClient, app: FastAPI, audioarr: FakeAudioarr
) -> None:
    bad = deepcopy(FOUND)
    bad["audiobook"]["path"] = "https://evil.test"
    audioarr.routes[PATH] = bad

    assert (await card(client, app))["audiobook"] is None


async def test_a_whole_series_of_books_has_no_audiobook_of_its_own() -> None:
    series = BookSource(
        id="Q1",
        is_series=True,
        titles={"en": "A Song of Ice and Fire"},
        authors=("G. R. R. Martin",),
        series=None,
        year=None,
    )
    audioarr = FakeAudioarr(routes={PATH: FOUND})
    async with build_audioarr(
        AudioarrSettings(url=AUDIOARR_URL, api_key=AUDIOARR_KEY), transport=audioarr.transport
    ) as client:
        assert await audiobook_of(client, series) is None
    assert audioarr.requests == []


async def test_a_work_of_many_authors_is_asked_by_the_first_six() -> None:
    book = BookSource(
        id="Q2",
        is_series=False,
        titles={"en": "An Anthology"},
        authors=tuple(f"Author {number}" for number in range(1, 10)),
        series=None,
        year=None,
    )
    audioarr = FakeAudioarr(routes={PATH: FOUND})
    async with build_audioarr(
        AudioarrSettings(url=AUDIOARR_URL, api_key=AUDIOARR_KEY), transport=audioarr.transport
    ) as client:
        assert await audiobook_of(client, book) is not None

    assert audioarr.requests[-1].url.params.get_list("author") == [
        f"Author {number}" for number in range(1, 7)
    ]


async def test_one_book_going_wrong_does_not_take_the_others_with_it() -> None:
    class Odd:
        """A client whose answer for the first book breaks in a way nobody planned for."""

        async def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
            if params and params["title"] == ["Broken"]:
                raise httpx.DecodingError("bad content encoding")
            return FOUND

        def link(self, path: str) -> str:
            return f"{AUDIOARR_PUBLIC_URL}{path}"

    def book(identifier: str, title: str) -> BookSource:
        return BookSource(
            id=identifier,
            is_series=False,
            titles={"en": title},
            authors=("Frank Herbert",),
            series=None,
            year=None,
        )

    found = await audiobooks_of(Odd(), [book("Q1", "Broken"), book("Q2", "Dune")])

    assert found[0] is None
    assert found[1] is not None and found[1].asin == "B0DUNEDE01"
