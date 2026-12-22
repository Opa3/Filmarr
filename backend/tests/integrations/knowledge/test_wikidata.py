"""The Wikidata adapter against answers in the format of the SPARQL service.

The answers are written by hand after the standard result format of SPARQL services
(``application/sparql-results+json``); no test speaks to Wikidata.
"""

import json
from typing import Any

import httpx
import pytest

from filmarr.integrations.base import IntegrationResponseError, IntegrationUnavailableError
from filmarr.integrations.knowledge.base import TitleIdentity
from filmarr.integrations.knowledge.wikidata import WikidataBooks, parse_sources

ENTITY = "http://www.wikidata.org/entity/"


def literal(value: str, language: str | None = None) -> dict[str, str]:
    cell = {"type": "literal", "value": value}
    if language:
        cell["xml:lang"] = language
    return cell


def row(
    work: str, title: tuple[str, str], author: tuple[str, str, str], **more: Any
) -> dict[str, Any]:
    """One row of the answer: a work with one of its titles and one name of an author."""
    found = {
        "work": {"type": "uri", "value": f"{ENTITY}{work}"},
        "title": literal(title[1], title[0]),
        "titleLang": literal(title[0]),
        "author": {"type": "uri", "value": f"{ENTITY}{author[0]}"},
        "authorName": literal(author[2], author[1]),
        "authorLang": literal(author[1]),
        "hasParts": {"type": "literal", "value": "false"},
    }
    found.update(more)
    return found


def answer(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"head": {"vars": []}, "results": {"bindings": list(rows)}}


FRANK = ("Q7934", "mul", "Frank Herbert")


def dune_rows() -> list[dict[str, Any]]:
    series = {
        "series": {"type": "uri", "value": f"{ENTITY}Q1062"},
        "seriesName": literal("Dune", "en"),
        "seriesLang": literal("en"),
        "ordinal": literal("1"),
        "year": {"type": "literal", "value": "1965"},
    }
    return [
        row("Q190192", ("en", "Dune"), FRANK, **series),
        row("Q190192", ("de", "Der Wüstenplanet"), FRANK, **series),
    ]


def adapter(handler: Any) -> WikidataBooks:
    return WikidataBooks(transport=httpx.MockTransport(handler))


async def test_a_film_is_asked_by_its_tmdb_number_and_its_book_comes_back() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=answer(*dune_rows()))

    async with adapter(handler) as wikidata:
        books = await wikidata.sources_of(TitleIdentity("movie", tmdb_id=438631))

    assert len(books) == 1
    book = books[0]
    assert book.id == "Q190192"
    assert book.is_series is False
    assert book.titles == {"de": "Der Wüstenplanet", "en": "Dune"}
    assert book.authors == ("Frank Herbert",)
    assert book.series is not None
    assert book.series.names == {"en": "Dune"}
    assert book.series.position == "1"
    assert book.year == 1965

    (request,) = seen
    assert request.url.host == "query.wikidata.org"
    assert request.url.path == "/sparql"
    assert request.headers["accept"] == "application/sparql-results+json"
    assert request.headers["user-agent"].startswith("Filmarr/")
    query = request.url.params["query"]
    assert 'wdt:P4947 "438631"' in query
    assert "wdt:P144" in query
    assert request.url.params["format"] == "json"


@pytest.mark.parametrize(
    ("title", "wanted"),
    [
        (TitleIdentity("series", tmdb_id=1399, tvdb_id=121361), 'wdt:P4983 "1399"'),
        (TitleIdentity("series", tvdb_id=121361), 'wdt:P4835 "121361"'),
        (TitleIdentity("series", imdb_id="tt0944947"), 'wdt:P345 "tt0944947"'),
        (TitleIdentity("movie", imdb_id="tt1160419"), 'wdt:P345 "tt1160419"'),
        (TitleIdentity("movie", tmdb_id=1, imdb_id="tt1"), 'wdt:P4947 "1"'),
    ],
)
async def test_the_first_number_wikidata_can_use_is_taken(
    title: TitleIdentity, wanted: str
) -> None:
    queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        queries.append(request.url.params["query"])
        return httpx.Response(200, json=answer())

    async with adapter(handler) as wikidata:
        assert await wikidata.sources_of(title) == []

    assert wanted in queries[0]


async def test_a_title_without_any_number_asks_nobody() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("nobody should be asked")

    async with adapter(handler) as wikidata:
        assert await wikidata.sources_of(TitleIdentity("movie")) == []
        # A number is only text for the query: whatever is not a number is left out.
        assert await wikidata.sources_of(TitleIdentity("movie", imdb_id='tt1" } # ')) == []


def test_a_name_that_is_the_same_in_every_language_serves_german_and_english() -> None:
    books = parse_sources(answer(row("Q1", ("mul", "Dune"), FRANK)))

    assert books[0].titles == {"de": "Dune", "en": "Dune"}


def test_a_work_without_author_or_title_is_not_a_book() -> None:
    no_author = row("Q2", ("en", "A film"), FRANK)
    del no_author["author"]
    no_title = row("Q3", ("fr", "Seulement en français"), FRANK)

    assert parse_sources(answer(no_author, no_title)) == []


def test_books_come_oldest_first_and_never_more_than_five() -> None:
    rows = [
        row(f"Q{number}", ("en", f"Book {number}"), FRANK, year=literal(str(2000 - number)))
        for number in range(1, 9)
    ]
    rows.append(row("Q99", ("en", "No year"), FRANK))

    books = parse_sources(answer(*rows))

    assert [book.id for book in books] == ["Q8", "Q7", "Q6", "Q5", "Q4"]


def test_a_work_with_parts_is_a_series_of_books() -> None:
    parts = row(
        "Q45875", ("en", "A Song of Ice and Fire"), ("Q181677", "en", "George R. R. Martin")
    )
    parts["hasParts"] = literal("true")

    (book,) = parse_sources(answer(parts))

    assert book.is_series is True
    assert book.authors == ("George R. R. Martin",)


def test_two_authors_and_two_names_of_one_author_give_two_authors() -> None:
    first = row("Q5", ("en", "Good Omens"), ("Q1", "en", "Terry Pratchett"))
    second = row("Q5", ("en", "Good Omens"), ("Q2", "en", "Neil Gaiman"))
    other_language = row("Q5", ("en", "Good Omens"), ("Q2", "de", "Neil Gaiman (de)"))

    (book,) = parse_sources(answer(first, second, other_language))

    assert book.authors == ("Terry Pratchett", "Neil Gaiman")


@pytest.mark.parametrize("payload", [None, [], {"results": None}, {"results": {"bindings": 3}}])
def test_an_answer_of_another_shape_is_refused(payload: object) -> None:
    with pytest.raises(IntegrationResponseError):
        parse_sources(payload)


async def test_wikidata_not_answering_is_an_error_of_the_adapter() -> None:
    def busy(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "30"})

    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=json.dumps({"error": "timeout"}))

    def unreadable(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    title = TitleIdentity("movie", tmdb_id=1)
    async with adapter(busy) as wikidata:
        with pytest.raises(IntegrationUnavailableError):
            await wikidata.sources_of(title)
    async with adapter(broken) as wikidata:
        with pytest.raises(IntegrationUnavailableError):
            await wikidata.sources_of(title)
    async with adapter(unreadable) as wikidata:
        with pytest.raises(IntegrationResponseError):
            await wikidata.sources_of(title)


def test_a_year_that_is_no_year_does_not_break_the_answer() -> None:
    # Dates are typed in by people: superscript digits pass ``str.isdigit`` but not ``int``.
    rows = [
        row("Q1", ("en", "Book one"), FRANK, year=literal("19²5")),
        row("Q2", ("en", "Book two"), FRANK, year=literal("9" * 5000)),
        row("Q3", ("en", "Book three"), FRANK, year=literal("1965")),
    ]

    books = parse_sources(answer(*rows))

    assert {book.id: book.year for book in books} == {"Q1": None, "Q2": None, "Q3": 1965}
