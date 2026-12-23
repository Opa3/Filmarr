"""Reading titles for the API and Hermes (FP-11.9).

Everything here reads Filmarr's own rows, never a service. The track of a single title is
worked out afresh (``compute_track``); lists filter by the stored status, which the sync keeps
up to date.
"""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.people.names import seerr_ids_of
from filmarr.db.models.events import Event
from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import (
    DownloadItem,
    LibraryItem,
    QueueItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
)

from .events import EVENT_TYPES
from .index import sort_name
from .refresh import load_rows
from .track import TitleRows, Track, compute_track

_IN_JELLYFIN = (TitleStatus.AVAILABLE, TitleStatus.COMPLETE)

# ---------------------------------------------------------------------------- titles


class TitleSort(StrEnum):
    NAME = "name"
    YEAR = "year"
    ADDED = "added"
    """When Filmarr first saw the title."""
    CHANGED = "changed"
    """When its status last changed."""


@dataclass(frozen=True)
class TitleQuery:
    text: str | None = None
    """Part of the name or the original name."""
    kind: TitleKind | None = None
    statuses: Collection[TitleStatus] = ()
    problem: bool | None = None
    """``True``: only titles with a problem, ``False``: only those without."""
    tmdb_id: int | None = None
    tvdb_id: int | None = None
    imdb_id: str | None = None
    include_removed: bool = False
    """Titles no service knows any more are left out unless asked for (or filtered by)."""
    sort: TitleSort = TitleSort.NAME
    descending: bool = False
    limit: int = 50
    offset: int = 0


def _named(text: str) -> ColumnElement[bool]:
    """Titles with ``text`` in their name or their original name."""
    return or_(
        Title.sort_name.contains(sort_name(text), autoescape=True),
        Title.name.icontains(text, autoescape=True),
        Title.original_name.icontains(text, autoescape=True),
    )


def _filtered(query: TitleQuery) -> Select[Title]:
    statement = select(Title)
    if query.text and query.text.strip():
        statement = statement.where(_named(query.text.strip()))
    if query.kind is not None:
        statement = statement.where(Title.kind == query.kind)
    if query.statuses:
        statement = statement.where(Title.status.in_(list(query.statuses)))
    elif not query.include_removed:
        statement = statement.where(Title.status != TitleStatus.REMOVED)
    if query.problem is True:
        statement = statement.where(Title.problem.is_not(None))
    elif query.problem is False:
        statement = statement.where(Title.problem.is_(None))
    if query.tmdb_id is not None:
        statement = statement.where(Title.tmdb_id == query.tmdb_id)
    if query.tvdb_id is not None:
        statement = statement.where(Title.tvdb_id == query.tvdb_id)
    if query.imdb_id:
        statement = statement.where(Title.imdb_id == query.imdb_id)
    return statement


async def find_titles(session: AsyncSession, query: TitleQuery) -> tuple[list[Title], int]:
    """One page of titles and how many there are in all."""
    statement = _filtered(query)
    total = await session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    column = {
        TitleSort.NAME: Title.sort_name,
        TitleSort.YEAR: Title.year,
        TitleSort.ADDED: Title.created_at,
        TitleSort.CHANGED: Title.status_changed_at,
    }[query.sort]
    order = column.desc() if query.descending else column.asc()
    statement = statement.order_by(order, Title.sort_name, Title.id)
    titles = (await session.scalars(statement.limit(query.limit).offset(query.offset))).all()
    return list(titles), total


async def jellyfin_links(session: AsyncSession, title_ids: Collection[int]) -> dict[int, str]:
    """The address of each title in Jellyfin, for those Jellyfin has."""
    if not title_ids:
        return {}
    rows = await session.execute(
        select(LibraryItem.title_id, LibraryItem.url).where(
            LibraryItem.title_id.in_(list(title_ids)), LibraryItem.url.is_not(None)
        )
    )
    return {title_id: url for title_id, url in rows if title_id is not None and url}


@dataclass(frozen=True)
class EpisodeCount:
    files: int
    """Episodes whose file is there."""
    episodes: int
    """Episodes that count: aired and monitored, or with a file (as Sonarr counts them)."""


async def episode_counts(
    session: AsyncSession, title_ids: Collection[int]
) -> dict[int, EpisodeCount]:
    """For series: how many of their episodes are there ("12 of 20 episodes")."""
    if not title_ids:
        return {}
    rows = await session.execute(
        select(
            TitleInstance.title_id,
            func.sum(TitleInstance.episode_file_count),
            func.sum(TitleInstance.episode_count),
        )
        .join(Title, Title.id == TitleInstance.title_id)
        .where(TitleInstance.title_id.in_(list(title_ids)), Title.kind == TitleKind.SERIES)
        .group_by(TitleInstance.title_id)
    )
    return {
        title_id: EpisodeCount(files=files or 0, episodes=episodes or 0)
        for title_id, files, episodes in rows
    }


@dataclass(frozen=True)
class TitleView:
    """A title with everything Filmarr holds about it."""

    title: Title
    rows: TitleRows
    track: Track
    timeline: list[Event]
    """Its history, newest first."""

    @property
    def jellyfin_url(self) -> str | None:
        return next((item.url for item in self.rows.library if item.url), None)


async def title_view(
    session: AsyncSession,
    title_id: int,
    *,
    now: datetime,
    subtitles_known: bool,
    timeline_limit: int = 100,
) -> TitleView | None:
    title = await session.get(Title, title_id)
    if title is None:
        return None
    rows = (await load_rows(session, [title_id])).get(title_id, TitleRows())
    track = compute_track(title, rows, now=now, subtitles_known=subtitles_known)
    timeline = (
        await session.scalars(
            select(Event)
            .where(Event.title_id == title_id)
            .order_by(Event.occurred_at.desc(), Event.id.desc())
            .limit(timeline_limit)
        )
    ).all()
    return TitleView(title, rows, track, list(timeline))


# --------------------------------------------------------------------------- requests


class RequestFilter(StrEnum):
    OPEN = "open"
    """Waiting for approval, or approved and not in Jellyfin yet (also failed ones)."""
    WAITING = "waiting"
    """Waiting for approval."""
    WORKING = "working"
    """Approved, not in Jellyfin yet, and nothing is stuck."""
    THERE = "there"
    """In Jellyfin (not declined)."""
    PROBLEM = "problem"
    """The request failed, or its title is stuck."""
    ALL = "all"


async def find_requests(
    session: AsyncSession,
    *,
    only: RequestFilter = RequestFilter.ALL,
    text: str | None = None,
    kind: TitleKind | None = None,
    requested_by: str | None = None,
    requested_by_ids: Sequence[int] | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[TitleRequest, Title]], int]:
    """Requests with their titles, newest first, and how many there are in all.

    ``text``: part of the name or the original name of the title.
    ``requested_by_ids``: only those of these Seerr accounts (none for an empty list)."""
    statement = select(TitleRequest, Title).join(Title, Title.id == TitleRequest.title_id)
    if only is RequestFilter.OPEN:
        statement = statement.where(
            TitleRequest.status.in_(("pending", "approved", "failed")),
            Title.status.not_in(_IN_JELLYFIN),
        )
    elif only is RequestFilter.WAITING:
        statement = statement.where(TitleRequest.status == "pending")
    elif only is RequestFilter.WORKING:
        statement = statement.where(
            TitleRequest.status == "approved",
            Title.status.not_in(_IN_JELLYFIN),
            Title.problem.is_(None),
        )
    elif only is RequestFilter.THERE:
        statement = statement.where(
            TitleRequest.status.not_in(("declined",)),
            or_(TitleRequest.status == "completed", Title.status.in_(_IN_JELLYFIN)),
        )
    elif only is RequestFilter.PROBLEM:
        statement = statement.where(
            or_(
                TitleRequest.status == "failed",
                (Title.problem.is_not(None)) & TitleRequest.status.not_in(("declined",)),
            )
        )
    if text and text.strip():
        statement = statement.where(_named(text.strip()))
    if kind is not None:
        statement = statement.where(Title.kind == kind)
    if requested_by:
        # The name of a person (FP-22) stands for all their Seerr accounts.
        accounts = await seerr_ids_of(session, requested_by)
        statement = statement.where(
            or_(
                TitleRequest.requested_by_name == requested_by,
                TitleRequest.requested_by_id.in_(accounts),
            )
            if accounts
            else TitleRequest.requested_by_name == requested_by
        )
    if requested_by_ids is not None:
        statement = statement.where(TitleRequest.requested_by_id.in_(requested_by_ids))
    total = await session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    statement = statement.order_by(TitleRequest.requested_at.desc(), TitleRequest.id.desc())
    rows = await session.execute(statement.limit(limit).offset(offset))
    return [(request, title) for request, title in rows], total


# --------------------------------------------------------------------------- activity


@dataclass(frozen=True)
class QueueGroup:
    """One download as Radarr or Sonarr see it: a season pack has an entry per episode."""

    key: str
    entries: list[QueueItem]
    download: DownloadItem | None
    title: Title | None

    @property
    def first(self) -> QueueItem:
        return self.entries[0]


def group_queue(
    entries: Sequence[QueueItem],
    downloads: Sequence[DownloadItem],
    titles: Mapping[int, Title] | None = None,
) -> list[QueueGroup]:
    """The entries of the queues, one group per download, in the order of the entries. An
    entry without a download ID (a release Radarr or Sonarr hold back) is a group of its own."""
    grouped: dict[str, list[QueueItem]] = defaultdict(list)
    for entry in entries:
        key = (
            f"{entry.connection_id}:{entry.download_id}"
            if entry.download_id
            else f"queue:{entry.id}"
        )
        grouped[key].append(entry)
    by_id: dict[str, DownloadItem] = {}
    for download in downloads:
        by_id.setdefault(download.download_id, download)
    titles = titles or {}
    return [
        QueueGroup(
            key=key,
            entries=group,
            download=by_id.get(group[0].download_id or ""),
            title=titles.get(group[0].title_id) if group[0].title_id is not None else None,
        )
        for key, group in grouped.items()
    ]


async def downloads_of(session: AsyncSession, entries: Sequence[QueueItem]) -> list[DownloadItem]:
    """The downloads in the clients that belong to these entries of the queues (both keep
    the download ID as ``download_key`` writes it)."""
    download_ids = {entry.download_id for entry in entries if entry.download_id}
    if not download_ids:
        return []
    found = await session.scalars(
        select(DownloadItem).where(DownloadItem.download_id.in_(download_ids))
    )
    return list(found.all())


async def queue_groups(session: AsyncSession) -> list[QueueGroup]:
    """Everything in the queues of Radarr and Sonarr, one entry per download, oldest first."""
    entries = (
        await session.scalars(select(QueueItem).order_by(QueueItem.added_at, QueueItem.id))
    ).all()
    titles = await titles_by_id(
        session, {entry.title_id for entry in entries if entry.title_id is not None}
    )
    return group_queue(entries, await downloads_of(session, entries), titles)


async def title_events(
    session: AsyncSession,
    *,
    event_types: Collection[str] = EVENT_TYPES,
    title_id: int | None = None,
    since: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Event]:
    """What happened to titles, newest first."""
    statement = select(Event).where(Event.event_type.in_(list(event_types)))
    if title_id is not None:
        statement = statement.where(Event.title_id == title_id)
    if since is not None:
        statement = statement.where(Event.occurred_at >= since)
    statement = statement.order_by(Event.occurred_at.desc(), Event.id.desc())
    return list((await session.scalars(statement.limit(limit).offset(offset))).all())


async def titles_by_id(session: AsyncSession, title_ids: Collection[int]) -> dict[int, Title]:
    if not title_ids:
        return {}
    found = await session.scalars(select(Title).where(Title.id.in_(list(title_ids))))
    return {title.id: title for title in found.all()}


@dataclass(frozen=True)
class Unmatched:
    """Rows Filmarr could not match to a title."""

    queue: Sequence[QueueItem]
    downloads: Sequence[DownloadItem]
    library: Sequence[LibraryItem]
    subtitles: Sequence[SubtitleState]


async def unmatched(session: AsyncSession) -> Unmatched:
    async def rows[M: (QueueItem, DownloadItem, LibraryItem, SubtitleState)](
        model: type[M],
    ) -> Sequence[M]:
        return (await session.scalars(select(model).where(model.title_id.is_(None)))).all()

    return Unmatched(
        queue=await rows(QueueItem),
        downloads=await rows(DownloadItem),
        library=await rows(LibraryItem),
        subtitles=await rows(SubtitleState),
    )


# --------------------------------------------------------------------------- overview


@dataclass(frozen=True)
class Overview:
    statuses: dict[TitleKind, dict[TitleStatus, int]]
    """Titles by kind and status, without removed ones."""
    problems: dict[str, int]
    """Titles with a problem, by problem."""
    requests_pending: int
    unmatched: dict[str, int]
    sources: list[SyncState]
    recent: list[Event]
    """The newest arrivals in Jellyfin."""


async def overview(session: AsyncSession, *, recent: int = 10) -> Overview:
    statuses: dict[TitleKind, dict[TitleStatus, int]] = {kind: {} for kind in TitleKind}
    counted = await session.execute(
        select(Title.kind, Title.status, func.count())
        .where(Title.status != TitleStatus.REMOVED)
        .group_by(Title.kind, Title.status)
    )
    for kind, status, count in counted:
        statuses[kind][status] = count
    problems = await session.execute(
        select(Title.problem, func.count())
        .where(Title.problem.is_not(None), Title.status != TitleStatus.REMOVED)
        .group_by(Title.problem)
    )
    pending = await session.scalar(
        select(func.count()).select_from(TitleRequest).where(TitleRequest.status == "pending")
    )
    found = await unmatched(session)
    sources = (await session.scalars(select(SyncState).order_by(SyncState.source))).all()
    return Overview(
        statuses=statuses,
        problems={problem: count for problem, count in problems if problem},
        requests_pending=pending or 0,
        unmatched={
            "queue": len(found.queue),
            "downloads": len(found.downloads),
            "library": len(found.library),
            "subtitles": len(found.subtitles),
        },
        sources=list(sources),
        recent=await title_events(session, event_types=("title.available",), limit=recent),
    )
