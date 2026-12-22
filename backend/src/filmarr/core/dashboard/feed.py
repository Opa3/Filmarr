"""What this app tells the shared overview (``docs/gesamtuebersicht.md``).

The models are the contract with the other app and read the same there (AudioARR:
``audioarr/core/dashboard/feed.py``). A new field has a default, so an older version of the
other app still understands the feed.

- **stuck**: what waits for a person: the open interventions (``core/problems``), the
  longest waiting first.
- **loading**: films and series that are being loaded or imported and are not stuck, the
  furthest first.
- **recent**: what arrived in Jellyfin in the last days, the newest first.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr import __version__
from filmarr.core.problems import store, texts
from filmarr.core.problems.store import ProblemQuery
from filmarr.core.titles.queries import titles_by_id
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemState
from filmarr.db.models.titles import Title, TitleKind, TitleStatus

type Language = Literal["de", "en"]

APP = "filmarr"
SHOWN = 10
"""Items per section. ``total`` says how many there are."""
MAX_ITEMS = 100
"""The most items a section of the other app's feed may have. The apps send ``SHOWN``."""
MAX_TOTAL = 1_000_000
EARLIEST = datetime(1970, 1, 1, tzinfo=UTC)
LATEST = datetime(2100, 1, 1, tzinfo=UTC)


def _shortened(limit: int) -> BeforeValidator:
    """Cut a longer text instead of refusing it: the feed of the other app is read, not
    trusted, and one long title must not cost its whole part of the page."""

    def cut(value: object) -> object:
        return value[:limit] if isinstance(value, str) else value

    return BeforeValidator(cut)


Short = Annotated[str, _shortened(120)]
Name = Annotated[str, _shortened(300)]
Sentence = Annotated[str, _shortened(600)]


class FeedItem(BaseModel):
    id: Short
    """Unique in this section (the page drops a repeated one)."""
    media: Literal["book", "movie", "series"] | None = None
    kind: Short
    """What it is, as a code the other app words itself: ``approval``, ``import_blocked``,
    ``downloading``, ``available``, ..."""
    title: Name
    subtitle: Name | None = None
    """The author of a book, the year of a film."""
    text: Sentence | None = None
    """One sentence about it, in the language asked for."""
    progress: float | None = None
    """0 to 1 while it loads."""
    at: datetime
    """Since when it waits, since when it loads, when it arrived."""
    path: str
    """Where it is in the app that serves the feed, with a slash at the start."""

    @field_validator("progress")
    @classmethod
    def _a_share(cls, value: float | None) -> float | None:
        return None if value is None else min(1.0, max(0.0, value))

    @field_validator("at")
    @classmethod
    def _a_sensible_time(cls, value: datetime) -> datetime:
        # A time without a zone is UTC; one far outside the years of this software cannot be
        # sorted everywhere and is a mistake of the sender.
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        if not EARLIEST <= value < LATEST:
            raise ValueError("a time between 1970 and 2100")
        return value

    @field_validator("path")
    @classmethod
    def _inside_the_app(cls, value: str) -> str:
        # The page puts the address of the other app before it for a link. Anything but a
        # path would move the link elsewhere (``@host`` or ``.host`` change the host).
        if not value.startswith("/") or value.startswith("//") or "\\" in value:
            raise ValueError("a path of the app starts with one slash")
        return value


class FeedSection(BaseModel):
    total: int = Field(ge=0, le=MAX_TOTAL)
    items: list[FeedItem] = Field(max_length=MAX_ITEMS)


class Feed(BaseModel):
    app: Literal["audioarr", "filmarr"]
    version: Short
    stuck: FeedSection
    loading: FeedSection
    recent: FeedSection


_LOADING = (TitleStatus.DOWNLOADING, TitleStatus.IMPORTING)


async def build_feed(
    session: AsyncSession, *, now: datetime, language: Language = "de", days: int = 7
) -> Feed:
    return Feed(
        app=APP,
        version=__version__,
        stuck=await _stuck(session, now, language),
        loading=await _loading(session),
        recent=await _recent(session, now - timedelta(days=days)),
    )


def _media(title: Title | None) -> Literal["movie", "series"] | None:
    if title is None:
        return None
    return "movie" if title.kind is TitleKind.MOVIE else "series"


def _year(title: Title | None) -> str | None:
    return str(title.year) if title is not None and title.year else None


async def _stuck(session: AsyncSession, now: datetime, language: Language) -> FeedSection:
    rows, total = await store.find(session, ProblemQuery(states=(ProblemState.OPEN,), limit=SHOWN))
    titles = await titles_by_id(session, {row.title_id for row in rows if row.title_id})
    return FeedSection(total=total, items=[_problem(row, titles, now, language) for row in rows])


def _problem(row: Problem, titles: dict[int, Title], now: datetime, language: Language) -> FeedItem:
    title = titles.get(row.title_id) if row.title_id is not None else None
    name = title.name if title else None
    sentence = texts.reason(
        language,
        row.kind,
        row.data,
        name=name,
        year=title.year if title else None,
        detail=row.detail,
        since=row.since,
        now=now,
    )
    shown = name or str(row.data.get("release") or row.data.get("name") or row.kind.value)
    return FeedItem(
        id=f"problem:{row.id}",
        media=_media(title),
        kind=row.kind.value,
        title=shown,
        subtitle=_year(title),
        text=sentence,
        at=row.since,
        path="/problems",
    )


async def _loading(session: AsyncSession) -> FeedSection:
    # What "stuck" lists is not listed again here: the open interventions, by the same source.
    # (``Title.problem`` is the title's own reading of the queue and does not always have an
    # intervention behind it, nor the other way round.)
    open_problem = select(Problem.title_id).where(
        Problem.state == ProblemState.OPEN, Problem.title_id.is_not(None)
    )
    where = (Title.status.in_(_LOADING), Title.id.not_in(open_problem))
    total = await session.scalar(select(func.count()).select_from(Title).where(*where)) or 0
    found = await session.scalars(
        select(Title)
        .where(*where)
        .order_by(Title.progress.desc().nulls_last(), Title.id)
        .limit(SHOWN)
    )
    return FeedSection(
        total=total,
        items=[
            FeedItem(
                id=f"title:{title.id}",
                media=_media(title),
                kind=title.status.value,
                title=title.name or "?",
                subtitle=_year(title),
                progress=title.progress,
                at=title.status_changed_at,
                path=f"/titles/{title.id}",
            )
            for title in found
        ],
    )


async def _recent(session: AsyncSession, since: datetime) -> FeedSection:
    where = (
        Event.event_type == "title.available",
        Event.occurred_at >= since,
        Event.title_id.is_not(None),
    )
    total = await session.scalar(select(func.count(func.distinct(Event.title_id))).where(*where))
    # A title that arrived twice (a new season) counts once, at its latest arrival.
    events = (
        await session.scalars(
            select(Event)
            .where(*where)
            .order_by(Event.occurred_at.desc(), Event.id.desc())
            .limit(SHOWN * 3)
        )
    ).all()
    titles = await titles_by_id(
        session, {event.title_id for event in events if event.title_id is not None}
    )
    items: dict[int, FeedItem] = {}
    for event in events:
        title = titles.get(event.title_id) if event.title_id is not None else None
        if title is None or title.id in items:
            continue
        items[title.id] = FeedItem(
            id=f"title:{title.id}",
            media=_media(title),
            kind="available",
            title=title.name or "?",
            subtitle=_year(title),
            at=event.occurred_at,
            path=f"/titles/{title.id}",
        )
    return FeedSection(total=total or 0, items=list(items.values())[:SHOWN])
