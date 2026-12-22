"""Which titles the agent follows: it reports only about those (``reports/``).

The agent follows

- every title with a request of the Seerr account of the agent (``hermes.seerr_user_id``):
  what it requested itself,
- a title it asked about with ``get_status``, or tried to request when it was requested
  already (``request_media``): the history event ``hermes.follow`` is the whole memory, no
  table,
- with ``hermes_reports.all_requests`` every title somebody requested in Seerr.

A ``hermes.follow`` written before Filmarr knew the title (a request the sync has not seen yet)
carries ``kind`` and ``tmdb_id`` in ``data`` and is matched by those.
"""

from sqlalchemy import Exists, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.events import HERMES, record
from filmarr.core.settings.sections.hermes import HermesReportSettings, HermesSettings
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleKind, TitleRequest

FOLLOW_EVENT = "hermes.follow"


def _follow_events(title_id: int | None, kind: TitleKind, tmdb_id: int | None) -> Exists:
    conditions = []
    if title_id is not None:
        conditions.append(Event.title_id == title_id)
    if tmdb_id is not None:
        conditions.append(
            (func.json_extract(Event.data, "$.kind") == kind.value)
            & (func.json_extract(Event.data, "$.tmdb_id") == tmdb_id)
        )
    return exists().where(Event.event_type == FOLLOW_EVENT, or_(*conditions))


async def has_follow_event(
    session: AsyncSession, *, title_id: int | None, kind: TitleKind, tmdb_id: int | None
) -> bool:
    if title_id is None and tmdb_id is None:
        return False
    return bool(await session.scalar(select(_follow_events(title_id, kind, tmdb_id))))


async def follows(
    session: AsyncSession,
    title: Title,
    hermes: HermesSettings,
    reports: HermesReportSettings,
) -> bool:
    """Whether the agent hears about ``title``."""
    requests = select(TitleRequest.id).where(TitleRequest.title_id == title.id)
    if reports.all_requests and await session.scalar(select(requests.exists())):
        return True
    if hermes.seerr_user_id is not None:
        own = requests.where(TitleRequest.requested_by_id == hermes.seerr_user_id)
        if await session.scalar(select(own.exists())):
            return True
    return await has_follow_event(
        session, title_id=title.id, kind=title.kind, tmdb_id=title.tmdb_id
    )


async def follow(
    session: AsyncSession,
    *,
    kind: TitleKind,
    tmdb_id: int | None,
    name: str,
    reason: str,
) -> bool:
    """Let the agent follow a title from now on. Returns ``False`` if it did already.

    ``reason``: ``asked`` (``get_status``) or ``requested`` (``request_media``). The title is
    looked up by ``kind`` and ``tmdb_id``; Filmarr may not know it yet. Does not commit.
    """
    title = (
        await session.scalar(select(Title).where(Title.kind == kind, Title.tmdb_id == tmdb_id))
        if tmdb_id is not None
        else None
    )
    return await follow_title(session, title, kind=kind, tmdb_id=tmdb_id, name=name, reason=reason)


async def follow_title(
    session: AsyncSession,
    title: Title | None,
    *,
    kind: TitleKind,
    tmdb_id: int | None,
    name: str,
    reason: str,
) -> bool:
    """Like ``follow`` for a title that is looked up already (``None``: not known yet)."""
    title_id = title.id if title is not None else None
    if await has_follow_event(session, title_id=title_id, kind=kind, tmdb_id=tmdb_id):
        return False
    word = "Film" if kind is TitleKind.MOVIE else "Serie"
    record(
        session,
        FOLLOW_EVENT,
        f"Hermes meldet, was aus „{name}“ ({word}) wird",
        actor=HERMES,
        title_id=title_id,
        data={"kind": kind.value, "tmdb_id": tmdb_id, "name": name, "reason": reason},
    )
    return True
