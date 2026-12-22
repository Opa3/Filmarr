"""What Filmarr asks of a knowledge base: which book a film or a series is based on.

The only adapter is Wikidata (``wikidata.py``). Nobody has to log in, so there is no
connection to set up; ``main.py`` builds it once.
"""

from dataclasses import dataclass
from types import TracebackType
from typing import Literal, Protocol, Self

TitleType = Literal["movie", "series"]


@dataclass(frozen=True)
class TitleIdentity:
    """How a film or series is known outside Filmarr. Any of the numbers may be missing."""

    kind: TitleType
    tmdb_id: int | None = None
    tvdb_id: int | None = None
    """Series only."""
    imdb_id: str | None = None


@dataclass(frozen=True)
class BookSeries:
    """The series a book belongs to."""

    names: dict[str, str]
    """The name by language, ``de`` and ``en``; a language it has no name in is left out."""
    position: str | None
    """The place in the series as the knowledge base gives it: ``"1"``, ``"2"``, ``"0.5"``."""


@dataclass(frozen=True)
class BookSource:
    """A book, or a whole book series, that a film or series is based on."""

    id: str
    """The item in the knowledge base (``Q190192``)."""
    is_series: bool
    """The film is based on a series of books (or on a work in several volumes), not on one."""
    titles: dict[str, str]
    """The title by language, ``de`` and ``en``; a language it has no title in is left out."""
    authors: tuple[str, ...]
    series: BookSeries | None
    year: int | None
    """Year of the first publication."""


class BookKnowledge(Protocol):
    async def sources_of(self, title: TitleIdentity) -> list[BookSource]:
        """The books the title is based on, oldest first; empty if there is none.

        Raises the errors of ``integrations.base`` when the knowledge base cannot answer.
        """
        ...

    async def aclose(self) -> None: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...
