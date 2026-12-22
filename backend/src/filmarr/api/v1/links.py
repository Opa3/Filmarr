"""What AudioARR asks of Filmarr to link to it (``docs/buchvorlagen.md``).

AudioARR knows from Wikidata which films and series are based on a book and asks here, by their
TMDB numbers, what Filmarr has of them: whether it is in Jellyfin, to watch it there, or where
to ask for it in Seerr. It reads with Filmarr's API key like every other client, so the route is
admin only.
"""

import contextlib
import re
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import and_, or_, select

from filmarr.api.deps import ContextDep, SessionDep
from filmarr.connections import get_connections
from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.titles.queries import jellyfin_links
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind

router = APIRouter(prefix="/links", tags=["links"])

MAX_TITLES = 20
_KEY = re.compile(r"(movie|tv):([1-9][0-9]{0,9})")
WATCHABLE = frozenset({TitleStatus.AVAILABLE, TitleStatus.COMPLETE, TitleStatus.PARTIAL})
"""Files are there (a series: at least some episodes). Jellyfin may not have scanned them yet."""


class LinkedTitle(BaseModel):
    key: str
    """As asked: ``movie:438631`` or ``tv:1399``."""
    kind: Literal["movie", "series"]
    tmdb_id: int
    known: bool
    """Filmarr has the title (a requested one, one in Radarr or Sonarr or in Jellyfin)."""
    title_id: int | None
    name: str | None
    status: TitleStatus | None
    """Where it stands, see ``GET /api/v1/titles``."""
    available: bool
    """There is something to watch: Jellyfin has it, or its files are there (a series: at least
    some episodes). A title that is being downloaded again while Jellyfin has the old file is
    available too. ``watch_url`` is empty until Jellyfin has told its address."""
    path: str | None
    """Its page in Filmarr, ``/titles/12``. The caller puts the address of Filmarr in front."""
    watch_url: str | None
    """The title in Jellyfin, once Jellyfin has it."""
    request_url: str | None
    """Its page in Seerr, where a person asks for it. ``None`` without a Seerr connection."""


class LinkedTitles(BaseModel):
    titles: list[LinkedTitle]
    """One per asked number, in the order asked."""


def _parse(keys: list[str]) -> list[tuple[str, TitleKind, int]]:
    parsed = []
    for key in dict.fromkeys(keys):
        found = _KEY.fullmatch(key)
        if found is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"not like movie:123 or tv:123: {key!r}"
            )
        kind = TitleKind.MOVIE if found.group(1) == "movie" else TitleKind.SERIES
        parsed.append((key, kind, int(found.group(2))))
    return parsed


@router.get("/titles")
async def titles_by_tmdb(
    context: ContextDep,
    session: SessionDep,
    tmdb: Annotated[
        list[str],
        Query(min_length=1, max_length=MAX_TITLES, description="``movie:<id>`` or ``tv:<id>``."),
    ],
) -> LinkedTitles:
    """What Filmarr has of these films and series, for links from AudioARR."""
    asked = _parse(tmdb)
    rows = await session.scalars(
        select(Title).where(
            or_(*(and_(Title.kind == kind, Title.tmdb_id == number) for _, kind, number in asked)),
            Title.status != TitleStatus.REMOVED,
        )
    )
    known = {(title.kind, title.tmdb_id): title for title in rows}
    watch = await jellyfin_links(session, [title.id for title in known.values()])
    seerr = None
    with contextlib.suppress(UnreadableCredentialsError):
        seerr = await get_connections(context).config(ServiceKind.SEERR)
    found = []
    for key, kind, number in asked:
        title = known.get((kind, number))
        page = ("movie" if kind is TitleKind.MOVIE else "tv") + f"/{number}"
        found.append(
            LinkedTitle(
                key=key,
                kind="movie" if kind is TitleKind.MOVIE else "series",
                tmdb_id=number,
                known=title is not None,
                title_id=title.id if title else None,
                name=title.name if title else None,
                status=title.status if title else None,
                available=title is not None and (title.status in WATCHABLE or title.id in watch),
                path=f"/titles/{title.id}" if title else None,
                watch_url=watch.get(title.id) if title else None,
                request_url=f"{seerr.link_url}/{page}" if seerr else None,
            )
        )
    return LinkedTitles(titles=found)
