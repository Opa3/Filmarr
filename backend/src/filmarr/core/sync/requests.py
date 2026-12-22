"""Sync with Seerr: the requests and the titles that exist only as a request."""

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.titles import events
from filmarr.core.titles.index import TitleFacts, TitleIndex
from filmarr.db.models.titles import Title, TitleKind, TitleRequest
from filmarr.integrations.portal.base import MediaRequest, RequestSort
from filmarr.integrations.portal.base import TitleKind as PortalKind

from .run import Run
from .sources import RequestSource

logger = logging.getLogger(__name__)

PAGE_SIZE = 50
MAX_PAGES_RECENT = 5
"""The frequent run reads the most recently changed requests until it reaches ones it has seen,
at most this many pages. The full run (slow) reads everything and notices deleted ones."""
MAX_PAGES_ALL = 200
MAX_DETAILS = 20
"""Titles a run asks Seerr for by name, because they exist only as a request so far."""


def _kind(kind: PortalKind) -> TitleKind:
    return TitleKind.MOVIE if kind is PortalKind.MOVIE else TitleKind.SERIES


def _values(request: MediaRequest) -> dict[str, Any]:
    return {
        "status": request.status.value,
        "media_status": request.state.status.value,
        "is_4k": request.is_4k,
        "seasons": sorted(season.season_number for season in request.seasons),
        "requested_by_id": request.requested_by.id if request.requested_by else None,
        "requested_by_name": request.requested_by.display_name if request.requested_by else None,
        "decided_by_name": request.decided_by.display_name if request.decided_by else None,
        "is_auto_request": request.is_auto_request,
        "requested_at": request.created_at,
        "changed_at": request.updated_at,
    }


def take_request(row: TitleRequest, request: MediaRequest) -> bool:
    """Take what Seerr says about a request into its row. Returns whether anything changed.

    The sync does this for every request it reads; a decision made on Filmarr's pages does it
    with Seerr's answer, so the page shows the new state at once (api/v1/request_decisions.py).
    """
    values = _values(request)
    changed = any(getattr(row, name) != value for name, value in values.items())
    for name, value in values.items():
        setattr(row, name, value)
    return changed


async def _read(
    portal: RequestSource, *, since: datetime | None, max_pages: int
) -> tuple[list[MediaRequest], bool]:
    """Requests, most recently changed first. With ``since``, stops at older ones.

    Returns the requests and whether all of them were read.
    """
    found: list[MediaRequest] = []
    for number in range(max_pages):
        page = await portal.list_requests(
            sort=RequestSort.MODIFIED, descending=True, take=PAGE_SIZE, skip=number * PAGE_SIZE
        )
        for request in page.items:
            if since is not None and request.updated_at < since:
                return found, False
            found.append(request)
        if not page.items or not page.has_more:
            return found, True
    return found, False


def _message(event_type: str, title: Title, row: TitleRequest) -> str:
    name = events.display_name(title)
    seasons = f" ({events.episodes_text(row.seasons, 0)})" if row.seasons else ""
    person = row.requested_by_name or "Jemand"
    if event_type == events.REQUEST_CREATED:
        return f"{person} hat „{name}“{seasons} angefragt"
    if event_type == events.REQUEST_APPROVED:
        by = f" von {row.decided_by_name}" if row.decided_by_name else ""
        return f"Anfrage für „{name}“{seasons} freigegeben{by}"
    if event_type == events.REQUEST_DECLINED:
        by = f" von {row.decided_by_name}" if row.decided_by_name else ""
        return f"Anfrage für „{name}“{seasons} abgelehnt{by}"
    return f"Anfrage für „{name}“{seasons} ist in Seerr fehlgeschlagen"


_STATUS_EVENTS = {
    "approved": events.REQUEST_APPROVED,
    "declined": events.REQUEST_DECLINED,
    "failed": events.REQUEST_FAILED,
}


def _write(
    session: AsyncSession,
    run: Run,
    title: Title,
    row: TitleRequest,
    event_type: str,
    at: datetime | None,
) -> None:
    events.write(
        session,
        title,
        event_type,
        _message(event_type, title, row),
        data={
            "request_id": row.service_id,
            "status": row.status,
            "is_4k": row.is_4k,
            "seasons": row.seasons,
            "requested_by": row.requested_by_name,
            "requested_by_id": row.requested_by_id,
            "decided_by": row.decided_by_name,
        },
        connection_id=run.connection_id,
        occurred_at=at or run.now,
    )


async def sync_requests(portal: RequestSource, run: Run, *, full: bool) -> dict[str, int]:
    """The requests of Seerr. ``full`` reads all of them and removes those deleted in Seerr;
    otherwise only those changed since the last run are read."""
    since = None
    if not full and not run.baseline and run.cursor.get("changed_at"):
        since = datetime.fromisoformat(run.cursor["changed_at"])
    requests, complete = await _read(
        portal, since=since, max_pages=MAX_PAGES_ALL if full or since is None else MAX_PAGES_RECENT
    )
    written = 0
    async with run.session() as session:
        index = await TitleIndex.load(session)
        rows = {
            row.service_id: row
            for row in (
                await session.scalars(
                    select(TitleRequest).where(TitleRequest.connection_id == run.connection_id)
                )
            ).all()
        }
        for request in requests:
            facts = TitleFacts(
                kind=_kind(request.kind),
                tmdb_id=request.tmdb_id,
                tvdb_id=request.tvdb_id,
                imdb_id=request.media.imdb_id,
            )
            title = await index.resolve(facts)
            if title is None:
                continue
            row = rows.get(request.id)
            before = row.status if row is not None else None
            if row is None:
                row = TitleRequest(
                    connection_id=run.connection_id,
                    service_id=request.id,
                    title_id=title.id,
                    **_values(request),
                )
                session.add(row)
                rows[request.id] = row
                changed = True
            else:
                changed = take_request(row, request)
            if row.title_id != title.id:
                run.touched.add(row.title_id)
                row.title_id = title.id
                changed = True
            row.synced_at = run.now
            if changed:
                run.touched.add(title.id)
            if run.baseline or before == row.status:
                continue
            if before is None:
                _write(session, run, title, row, events.REQUEST_CREATED, row.requested_at)
                written += 1
            event_type = _STATUS_EVENTS.get(row.status)
            if event_type is not None and (before is not None or row.status != "pending"):
                _write(
                    session,
                    run,
                    title,
                    row,
                    event_type,
                    row.changed_at if before is not None else row.requested_at,
                )
                written += 1
        if full and complete:
            seen = {request.id for request in requests}
            for service_id, row in list(rows.items()):
                if service_id not in seen:
                    run.touched.add(row.title_id)
                    await session.delete(row)
        await session.commit()
        nameless = [title.id for title in await _nameless(session)]
    if requests:
        newest = max(request.updated_at for request in requests)
        if since is None or newest > since:
            run.cursor = {"changed_at": newest.isoformat()}
    named = await _name_titles(portal, run, nameless)
    return {"requests": len(requests), "events": written, "named": named}


async def _nameless(session: AsyncSession) -> list[Title]:
    """Titles that exist only as a request so far: Seerr names no title in a request."""
    return list(
        (
            await session.scalars(
                select(Title).where(Title.name == "", Title.tmdb_id.is_not(None)).limit(MAX_DETAILS)
            )
        ).all()
    )


async def _name_titles(portal: RequestSource, run: Run, title_ids: list[int]) -> int:
    """Ask Seerr for name, year and poster of titles that have none yet."""
    if not title_ids:
        return 0
    found: dict[int, TitleFacts] = {}
    async with run.session() as session:
        titles = {
            title.id: (title.kind, title.tmdb_id)
            for title in (await session.scalars(select(Title).where(Title.id.in_(title_ids)))).all()
        }
    for title_id, (kind, tmdb_id) in titles.items():
        if tmdb_id is None:
            continue
        try:
            details = (
                await portal.get_movie(tmdb_id)
                if kind is TitleKind.MOVIE
                else await portal.get_series(tmdb_id)
            )
        except Exception:
            logger.info("Seerr could not name %s %d", kind, tmdb_id, exc_info=True)
            continue
        found[title_id] = TitleFacts(
            kind=kind,
            tmdb_id=details.tmdb_id,
            tvdb_id=details.tvdb_id,
            imdb_id=details.imdb_id,
            name=details.title,
            original_name=details.original_title,
            year=details.year,
            poster_url=details.poster_url,
        )
    if not found:
        return 0
    async with run.session() as session:
        index = await TitleIndex.load(session)
        for title_id, facts in found.items():
            await index.resolve(facts, create=False)
            run.touched.add(title_id)
        await session.commit()
    return len(found)
