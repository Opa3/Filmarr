"""Wikidata as the knowledge base for "which book is this film based on".

Wikidata is public and needs no account. One SPARQL query (``https://query.wikidata.org``)
finds the film or series by the number it has at TMDB, TheTVDB or IMDb, follows "based on"
(property ``P144``, or the other way round ``P4969`` "derivative work") to a written work and
reads its title, authors, series and year.

Properties used (numbers as listed on ``wikidata.org/wiki/Property:...``; the query was not
run against the live service from the development machine, see ``docs/buchvorlagen.md``):

- ``P4947`` TMDB movie ID, ``P4983`` TMDB TV series ID, ``P4835`` TheTVDB series ID,
  ``P345`` IMDb ID: how Filmarr finds the film or series. All are text, not numbers.
- ``P144`` based on, ``P4969`` derivative work: film and book.
- ``P50`` author: only a work with an author counts as a book (a film that is a remake of a
  film has none).
- ``P179`` part of the series with the qualifier ``P1545`` series ordinal.
- ``P527`` has part: a work with parts is a series of books (or a work in volumes).
- ``P577`` publication date.

Labels come in German, English and ``mul`` (the language Wikidata keeps names in that are the
same in every language, such as the name of a person).
"""

import logging
import re
from collections import defaultdict
from collections.abc import Mapping
from types import TracebackType
from typing import Any, Self

import httpx

from filmarr import __version__
from filmarr.integrations.base import IntegrationResponseError
from filmarr.integrations.http import build_client, request_json

from .base import BookSeries, BookSource, TitleIdentity

logger = logging.getLogger(__name__)

SYSTEM = "Wikidata"
BASE_URL = "https://query.wikidata.org"
USER_AGENT = f"Filmarr/{__version__} (self-hosted; looks up the book behind a film)"
"""Wikimedia asks automated clients to say what they are. No contact details of the person."""

LANGUAGES = ("de", "en")
MAX_BOOKS = 5
"""A film based on more works than this is cut off; the oldest come first."""

_ENTITY = re.compile(r"/entity/(Q\d+)$")
_NAME_ORDER = ("en", "mul", "de")
"""Which label of a person or a series wins: the same name in English first."""


def _query(title: TitleIdentity) -> str | None:
    """The SPARQL query for the title, ``None`` if it has no number Wikidata knows."""
    if title.kind == "movie":
        candidates = [("P4947", title.tmdb_id), ("P345", title.imdb_id)]
    else:
        candidates = [("P4983", title.tmdb_id), ("P4835", title.tvdb_id), ("P345", title.imdb_id)]
    for prop, value in candidates:
        if value is None or value == "":
            continue
        # The value is a number or an IMDb ID (tt + digits): both are checked here, as the
        # text goes into the query.
        text = str(value)
        if not re.fullmatch(r"tt\d+|\d+", text):
            continue
        return _SELECT.format(prop=prop, value=text)
    return None


_SELECT = """
SELECT ?work ?title (LANG(?title) AS ?titleLang) ?author ?authorName
       (LANG(?authorName) AS ?authorLang) ?series ?seriesName
       (LANG(?seriesName) AS ?seriesLang) ?ordinal ?year ?hasParts WHERE {{
  ?film wdt:{prop} "{value}" .
  {{ ?film wdt:P144 ?work }} UNION {{ ?work wdt:P4969 ?film }}
  ?work wdt:P50 ?author .
  ?work rdfs:label ?title . FILTER(LANG(?title) IN ("de", "en", "mul"))
  ?author rdfs:label ?authorName . FILTER(LANG(?authorName) IN ("de", "en", "mul"))
  OPTIONAL {{
    ?work p:P179 ?member . ?member ps:P179 ?series .
    OPTIONAL {{ ?member pq:P1545 ?ordinal }}
    ?series rdfs:label ?seriesName . FILTER(LANG(?seriesName) IN ("de", "en", "mul"))
  }}
  OPTIONAL {{ ?work wdt:P577 ?published . BIND(YEAR(?published) AS ?year) }}
  BIND(EXISTS {{ ?work wdt:P527 ?part }} AS ?hasParts)
}}
LIMIT 2000
"""


def _value(row: Mapping[str, Any], name: str) -> str | None:
    cell = row.get(name)
    if not isinstance(cell, Mapping):
        return None
    value = cell.get("value")
    return value if isinstance(value, str) and value else None


def _item(row: Mapping[str, Any], name: str) -> str | None:
    value = _value(row, name)
    found = _ENTITY.search(value) if value else None
    return found.group(1) if found else None


class _Work:
    """The rows of one work, collected until all of them are read."""

    def __init__(self) -> None:
        self.titles: dict[str, str] = {}
        self.authors: dict[str, dict[str, str]] = {}
        self.series: dict[str, dict[str, str]] = {}
        self.ordinals: dict[str, str] = {}
        self.years: list[int] = []
        self.has_parts = False


def _named(names: Mapping[str, str]) -> dict[str, str]:
    """German and English name; one that is the same in every language (``mul``) serves both."""
    return {
        language: found
        for language in LANGUAGES
        if (found := names.get(language) or names.get("mul"))
    }


def _by_language(names: Mapping[str, str], order: tuple[str, ...]) -> str | None:
    for language in order:
        if language in names:
            return names[language]
    return None


def parse_sources(payload: object) -> list[BookSource]:
    """The books in the answer of the SPARQL query (JSON of the standard result format)."""
    if not isinstance(payload, Mapping) or not isinstance(payload.get("results"), Mapping):
        raise IntegrationResponseError(f"{SYSTEM}: unexpected answer")
    rows = payload["results"].get("bindings")
    if not isinstance(rows, list):
        raise IntegrationResponseError(f"{SYSTEM}: unexpected answer")

    works: dict[str, _Work] = defaultdict(_Work)
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        work_id = _item(row, "work")
        if work_id is None:
            continue
        work = works[work_id]
        title, language = _value(row, "title"), _value(row, "titleLang")
        if title and language:
            work.titles.setdefault(language, title)
        author, name, language = (
            _item(row, "author"),
            _value(row, "authorName"),
            _value(row, "authorLang"),
        )
        if author and name and language:
            work.authors.setdefault(author, {}).setdefault(language, name)
        series, name, language = (
            _item(row, "series"),
            _value(row, "seriesName"),
            _value(row, "seriesLang"),
        )
        if series and name and language:
            work.series.setdefault(series, {}).setdefault(language, name)
            ordinal = _value(row, "ordinal")
            if ordinal:
                work.ordinals.setdefault(series, ordinal)
        year = _value(row, "year")
        if year and year.isascii() and year.isdigit() and len(year) <= 4:
            work.years.append(int(year))
        if _value(row, "hasParts") == "true":
            work.has_parts = True

    sources = []
    for work_id, work in works.items():
        titles = _named(work.titles)
        authors = tuple(
            name for names in work.authors.values() if (name := _by_language(names, _NAME_ORDER))
        )
        if not titles or not authors:
            continue
        book_series = None
        for series_id, names in work.series.items():
            named = _named(names)
            if named:
                book_series = BookSeries(names=named, position=work.ordinals.get(series_id))
                break
        sources.append(
            BookSource(
                id=work_id,
                is_series=work.has_parts,
                titles=titles,
                authors=authors,
                series=book_series,
                year=min(work.years) if work.years else None,
            )
        )
    sources.sort(key=lambda source: (source.year is None, source.year or 0, int(source.id[1:])))
    return sources[:MAX_BOOKS]


class WikidataBooks:
    """Asks Wikidata. One per application, closed with ``aclose``."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = build_client(
            BASE_URL, headers={"User-Agent": USER_AGENT}, transport=transport
        )

    async def sources_of(self, title: TitleIdentity) -> list[BookSource]:
        query = _query(title)
        if query is None:
            return []
        payload = await request_json(
            self._client,
            "GET",
            "/sparql",
            system=SYSTEM,
            params={"query": query, "format": "json"},
            headers={"Accept": "application/sparql-results+json"},
        )
        return parse_sources(payload)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()
