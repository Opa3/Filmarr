"""The audiobook that belongs to a book, asked from AudioARR (``docs/buchvorlagen.md``).

Filmarr names the book by its titles and authors, AudioARR says which production in its
catalogue that is and where to open it. Everything here only adds to the card of the book:
whatever goes wrong, the answer is "no audiobook" and the card shows the book alone.
"""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ValidationError

from filmarr.integrations.base import IntegrationError
from filmarr.integrations.knowledge.base import BookSource

logger = logging.getLogger(__name__)

AUDIOBOOK_PATH = "/api/v1/links/audiobook"
MAX_AUTHORS = 6
"""AudioARR takes at most this many ``author`` parameters; a work with more is asked by the
first ones."""


class AudioarrLike(Protocol):
    """What this needs of the client of AudioARR (``integrations/companion/audioarr.py``)."""

    async def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> Any: ...

    def link(self, path: str) -> str: ...


class Audiobook(BaseModel):
    asin: str
    title: str
    authors: list[str]
    narrators: list[str]
    language: str | None
    url: str
    """Its page in AudioARR, under the public address of AudioARR."""
    owned: bool
    """The book is in AudioARR's library."""
    requested: bool
    """Somebody has asked for it, it is not in the library yet."""


class _Linked(BaseModel):
    """What AudioARR answers (``GET /api/v1/links/audiobook``)."""

    asin: str
    title: str
    authors: list[str]
    narrators: list[str]
    language: str | None = None
    path: str
    owned: bool
    requested: bool


class _Lookup(BaseModel):
    state: Literal["found", "none"]
    audiobook: _Linked | None = None


def _distinct(names: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(name for name in names if name))


async def audiobook_of(client: AudioarrLike, book: BookSource) -> Audiobook | None:
    """The audiobook of one book, or ``None``: AudioARR does not have it, does not answer or
    answers something else. A whole series of books has no audiobook of its own."""
    titles = _distinct([book.titles.get("de", ""), book.titles.get("en", "")])
    if book.is_series or not titles or not book.authors:
        return None
    try:
        answer = _Lookup.model_validate(
            await client.get_json(
                AUDIOBOOK_PATH, {"title": titles, "author": list(book.authors)[:MAX_AUTHORS]}
            )
        )
    except (IntegrationError, ValidationError) as error:
        logger.info("No audiobook from AudioARR for %s: %s", book.id, error)
        return None
    found = answer.audiobook
    if answer.state != "found" or found is None or not found.path.startswith("/"):
        return None
    return Audiobook(
        asin=found.asin,
        title=found.title,
        authors=found.authors,
        narrators=found.narrators,
        language=found.language,
        url=client.link(found.path),
        owned=found.owned,
        requested=found.requested,
    )


async def audiobooks_of(
    client: AudioarrLike, books: Sequence[BookSource]
) -> list[Audiobook | None]:
    """One question per book, all at once. Whatever goes wrong with one, the others are
    answered and that one has no audiobook."""
    answers = await asyncio.gather(
        *(audiobook_of(client, book) for book in books), return_exceptions=True
    )
    found: list[Audiobook | None] = []
    for book, answer in zip(books, answers, strict=True):
        if isinstance(answer, Exception):
            logger.warning("No audiobook from AudioARR for %s: %r", book.id, answer)
            found.append(None)
        elif isinstance(answer, BaseException):
            raise answer
        else:
            found.append(answer)
    return found
