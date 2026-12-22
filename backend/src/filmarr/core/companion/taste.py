"""What a person watched or listened to, for the suggestions of the other app
(``docs/vorschlaege-gemeinsam.md``).

Both apps hand out the same small list: ``GET /api/v1/companion/taste?login=`` answers with the
titles one person got through lately, the newest first, without a name and without anything
else about them. The other app sends it to the language model as one more kind of data, so its
suggestions can follow from films and series as well as from audiobooks.

Whose list it is, is told by the login: the person in Filmarr who has that login among their
accounts (Einstellungen, Personen) and their accounts in Jellyfin. A login nobody has is
answered with ``person: "unknown"`` and no titles, not with an error: the other app then goes
on without.
"""

from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.playback.queries import watched_titles
from filmarr.db.models.people import AccountKind, PersonAccount
from filmarr.db.models.titles import Title, TitleKind

MAX_ITEMS = 100
"""Titles one answer holds at most."""
MAX_TITLE = 200
MAX_CREATOR = 200


class Entry(BaseModel):
    """One film, series or audiobook a person got through."""

    kind: Literal["movie", "series", "audiobook"]
    title: str = Field(max_length=MAX_TITLE)
    year: int | None = None
    creator: str | None = Field(default=None, max_length=MAX_CREATOR)
    """Audiobooks: the authors."""
    state: str = Field(max_length=80)
    """``finished``, ``started``, ``N episodes seen``, ``heard N %``, ``requested``."""
    at: datetime | None = None
    """When they last watched or listened, if the app knows."""


class Offer(BaseModel):
    """What the app answers to ``GET /api/v1/companion/taste``."""

    app: str
    version: str
    person: Literal["found", "unknown"]
    items: list[Entry] = Field(default_factory=list, max_length=MAX_ITEMS)


type Audiobooks = Callable[[Sequence[str]], Awaitable[Sequence[Entry]]]
"""Audiobooks the person with these logins heard, the newest first. Empty without AudioARR, or
when it does not answer or does not know the person: the suggestions go on without."""


def _state(items: int, finished: int, kind: TitleKind) -> str:
    if kind is TitleKind.MOVIE:
        return "finished" if finished else "started"
    if finished == items:
        return f"{items} episodes seen"
    return f"{items} episodes seen, {finished} finished"


async def person_of(session: AsyncSession, login: str) -> int | None:
    """The person who has ``login`` among their accounts, or ``None``."""
    wanted = login.strip().casefold()
    if not wanted:
        return None
    return await session.scalar(
        select(PersonAccount.person_id)
        .where(PersonAccount.kind == AccountKind.LOGIN, func.lower(PersonAccount.key) == wanted)
        .limit(1)
    )


async def offer(
    session: AsyncSession, *, login: str, limit: int = MAX_ITEMS
) -> tuple[Literal["found", "unknown"], list[Entry]]:
    """Whether Filmarr knows ``login``, and the films and series their person watched."""
    person = await person_of(session, login)
    if person is None:
        return "unknown", []
    keys = list(
        await session.scalars(
            select(PersonAccount.key).where(
                PersonAccount.person_id == person, PersonAccount.kind == AccountKind.JELLYFIN
            )
        )
    )
    watched = await watched_titles(session, user_ids=keys, limit=min(limit, MAX_ITEMS))
    titles = {
        title.id: title
        for title in await session.scalars(
            select(Title).where(Title.id.in_([entry.title_id for entry in watched]))
        )
    }
    items = [
        Entry(
            kind="movie" if titles[entry.title_id].kind is TitleKind.MOVIE else "series",
            title=titles[entry.title_id].name[:MAX_TITLE],
            year=titles[entry.title_id].year,
            state=_state(entry.items, entry.finished, titles[entry.title_id].kind),
            at=entry.last_at,
        )
        for entry in watched
        if entry.title_id in titles and titles[entry.title_id].name
    ]
    return "found", items


def lines(entries: Sequence[Entry]) -> str:
    """The audiobooks (or films) as the model gets them, one per line."""
    out: list[str] = []
    for entry in entries:
        by = f" by {entry.creator}" if entry.creator else ""
        when = f", last on {entry.at:%Y-%m-%d}" if entry.at else ""
        year = f" ({entry.year})" if entry.year else ""
        out.append(f'"{entry.title}"{year}{by}: {entry.state}{when}')
    return "; ".join(out)
