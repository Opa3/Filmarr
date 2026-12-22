"""The book behind a film or series (``docs/buchvorlagen.md``): ``/api/v1/titles/{id}/book``.

Asks Wikidata through ``core.books``, only while the switch is on (settings section
``book_sources``).
"""

from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, SessionDep, SettingsStoreDep
from filmarr.connections import get_companions
from filmarr.core.books.audiobooks import Audiobook, audiobooks_of
from filmarr.core.books.sources import BookSources
from filmarr.core.settings.sections.books import BookSourcesSettings
from filmarr.db.models.titles import Title, TitleKind
from filmarr.integrations.knowledge.base import BookSource, TitleIdentity

router = APIRouter(prefix="/titles", tags=["books"])

WIKIDATA_ITEM = "https://www.wikidata.org/wiki/{id}"
OTHER_TIMEOUT = httpx.Timeout(5.0, connect=2.0)
"""The page does not wait long for AudioARR: without it, the card shows the book alone."""


class BookSeriesOut(BaseModel):
    names: dict[str, str]
    """The name of the series by language (``de``, ``en``)."""
    position: str | None
    """The place of the book in it: ``"1"``."""


class BookOut(BaseModel):
    id: str
    """The item at Wikidata (``Q190192``)."""
    url: str
    """Its page at Wikidata."""
    is_series: bool
    """The film or series is based on a whole series of books, not on one."""
    titles: dict[str, str]
    """The title by language (``de``, ``en``); one language may be missing."""
    authors: list[str]
    series: BookSeriesOut | None
    year: int | None
    """Year the book first appeared."""
    audiobook: Audiobook | None = None
    """Only while AudioARR is set up (Einstellungen → Verbindungen) and has the book."""


class BooksOut(BaseModel):
    state: Literal["off", "none", "found", "unavailable"]
    """``off``: the switch is off, nobody was asked. ``none``: no book known. ``unavailable``:
    Wikidata did not answer (asked again a few minutes later)."""
    books: list[BookOut]


def book_out(source: BookSource) -> BookOut:
    return BookOut(
        id=source.id,
        url=WIKIDATA_ITEM.format(id=source.id),
        is_series=source.is_series,
        titles=dict(source.titles),
        authors=list(source.authors),
        series=(
            BookSeriesOut(names=dict(source.series.names), position=source.series.position)
            if source.series
            else None
        ),
        year=source.year,
    )


async def _with_audiobooks(
    context: ContextDep, books: list[BookOut], sources: list[BookSource]
) -> None:
    """Add the audiobook to each book, while AudioARR is set up."""
    if not sources:
        return
    client = get_companions(context).audioarr(timeout=OTHER_TIMEOUT)
    if client is None:
        return
    async with client:
        found = await audiobooks_of(client, sources)
    for book, audiobook in zip(books, found, strict=True):
        book.audiobook = audiobook


def _sources(request: Request) -> BookSources:
    sources: BookSources = request.app.state.book_sources
    return sources


@router.get("/{title_id}/book")
async def get_title_book(
    title_id: int,
    request: Request,
    context: ContextDep,
    session: SessionDep,
    store: SettingsStoreDep,
) -> BooksOut:
    """The book or books the film or series is based on, as Wikidata knows them."""
    title = await session.get(Title, title_id)
    if title is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no title {title_id}")
    if not store.get(BookSourcesSettings).enabled:
        return BooksOut(state="off", books=[])
    identity = TitleIdentity(
        kind="movie" if title.kind is TitleKind.MOVIE else "series",
        tmdb_id=title.tmdb_id,
        tvdb_id=title.tvdb_id,
        imdb_id=title.imdb_id,
    )
    await session.close()  # not needed while Wikidata answers
    found = await _sources(request).of(identity)
    books = [book_out(book) for book in found.books]
    await _with_audiobooks(context, books, list(found.books))
    return BooksOut(state=found.state, books=books)
