"""What Filmarr remembers of the answers of the knowledge base."""

from datetime import timedelta
from types import TracebackType
from typing import Self

import pytest

from filmarr.core.books.sources import FAILED_FOR, FOUND_FOR, NONE_FOR, BookSources
from filmarr.integrations.base import IntegrationUnavailableError
from filmarr.integrations.knowledge.base import BookSource, TitleIdentity

DUNE = BookSource(
    id="Q190192",
    is_series=False,
    titles={"de": "Der Wüstenplanet", "en": "Dune"},
    authors=("Frank Herbert",),
    series=None,
    year=1965,
)
FILM = TitleIdentity("movie", tmdb_id=438631)


class Knowledge:
    """Answers what it is told to and counts the questions."""

    def __init__(self, *books: BookSource, fail: bool = False) -> None:
        self.books = list(books)
        self.fail = fail
        self.asked: list[TitleIdentity] = []

    async def sources_of(self, title: TitleIdentity) -> list[BookSource]:
        self.asked.append(title)
        if self.fail:
            raise IntegrationUnavailableError("Wikidata: request timed out")
        return self.books

    async def aclose(self) -> None: ...

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def pass_time(self, span: timedelta) -> None:
        self.now += span.total_seconds()


async def test_what_was_found_is_kept_for_a_day() -> None:
    knowledge, clock = Knowledge(DUNE), Clock()
    sources = BookSources(knowledge, clock=clock)

    first = await sources.of(FILM)
    clock.pass_time(FOUND_FOR - timedelta(minutes=1))
    again = await sources.of(FILM)
    clock.pass_time(timedelta(minutes=2))
    later = await sources.of(FILM)

    assert first.state == "found"
    assert first.books == (DUNE,)
    assert again == first
    assert later == first
    assert len(knowledge.asked) == 2


async def test_no_book_is_remembered_for_six_hours() -> None:
    knowledge, clock = Knowledge(), Clock()
    sources = BookSources(knowledge, clock=clock)

    assert (await sources.of(FILM)).state == "none"
    clock.pass_time(NONE_FOR - timedelta(minutes=1))
    await sources.of(FILM)
    assert len(knowledge.asked) == 1
    clock.pass_time(timedelta(minutes=2))
    knowledge.books = [DUNE]
    assert (await sources.of(FILM)).state == "found"


async def test_a_knowledge_base_that_fails_is_unavailable_and_asked_again_after_a_while() -> None:
    knowledge, clock = Knowledge(fail=True), Clock()
    sources = BookSources(knowledge, clock=clock)

    assert (await sources.of(FILM)).state == "unavailable"
    await sources.of(FILM)
    assert len(knowledge.asked) == 1

    clock.pass_time(FAILED_FOR + timedelta(seconds=1))
    knowledge.fail, knowledge.books = False, [DUNE]
    assert (await sources.of(FILM)).state == "found"


async def test_a_title_nobody_knows_by_number_is_not_asked() -> None:
    knowledge = Knowledge(DUNE)
    sources = BookSources(knowledge)

    assert (await sources.of(TitleIdentity("series"))).state == "none"
    assert knowledge.asked == []


async def test_a_film_and_a_series_with_the_same_number_are_two_questions() -> None:
    knowledge = Knowledge(DUNE)
    sources = BookSources(knowledge)

    await sources.of(TitleIdentity("movie", tmdb_id=1))
    await sources.of(TitleIdentity("series", tmdb_id=1))

    assert len(knowledge.asked) == 2


async def test_forgetting_asks_again() -> None:
    knowledge = Knowledge(DUNE)
    sources = BookSources(knowledge)

    await sources.of(FILM)
    sources.forget()
    await sources.of(FILM)

    assert len(knowledge.asked) == 2


@pytest.mark.parametrize("count", [2100])
async def test_the_memory_is_bounded(count: int) -> None:
    knowledge = Knowledge()
    sources = BookSources(knowledge)

    for number in range(count):
        await sources.of(TitleIdentity("movie", tmdb_id=number + 1))
    knowledge.asked.clear()
    await sources.of(TitleIdentity("movie", tmdb_id=1))  # the oldest was dropped
    await sources.of(TitleIdentity("movie", tmdb_id=count))  # the newest is still there

    assert len(knowledge.asked) == 1
