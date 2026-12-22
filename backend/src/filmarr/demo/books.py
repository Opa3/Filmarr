"""The books behind the demo titles, instead of Wikidata (``FILMARR_DEMO=1``).

Only what a look at the page needs: "Dune: Part Two" of the demo world, and the film of 2021,
are based on the novel.
"""

from types import TracebackType
from typing import Self

from filmarr.integrations.knowledge.base import BookSeries, BookSource, TitleIdentity

DUNE = BookSource(
    id="Q190192",
    is_series=False,
    titles={"de": "Der Wüstenplanet", "en": "Dune"},
    authors=("Frank Herbert",),
    series=BookSeries(names={"en": "Dune"}, position="1"),
    year=1965,
)

_FILMS = {("movie", 693134): [DUNE], ("movie", 438631): [DUNE]}


class DemoBooks:
    async def sources_of(self, title: TitleIdentity) -> list[BookSource]:
        return list(_FILMS.get((title.kind, title.tmdb_id or 0), []))

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None
