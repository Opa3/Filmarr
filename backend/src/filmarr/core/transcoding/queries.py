"""What the pages show of the converting, and the choices a person makes there."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ColumnElement, case, delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.events import record
from filmarr.db.models.titles import TitleInstance
from filmarr.db.models.transcoding import (
    TranscodeExclusion,
    TranscodeItem,
    TranscodeState,
    TranscodeStatus,
)


class Group(StrEnum):
    OPEN = "open"
    """Still to convert, or being converted."""
    DONE = "done"
    LEFT = "left"
    """Skipped or failed."""


GROUP_STATES = {
    Group.OPEN: (
        TranscodeState.RUNNING,
        TranscodeState.REPLACING,
        TranscodeState.WAITING,
        TranscodeState.SEEDING,
    ),
    Group.DONE: (TranscodeState.DONE,),
    Group.LEFT: (TranscodeState.FAILED, TranscodeState.SKIPPED),
}
_ASKABLE = (
    TranscodeState.WAITING,
    TranscodeState.SEEDING,
    TranscodeState.SKIPPED,
    TranscodeState.FAILED,
)


@dataclass(frozen=True)
class Item:
    row: TranscodeItem
    excluded: bool


@dataclass(frozen=True)
class Overview:
    status: TranscodeStatus | None
    active: list[Item]
    counts: dict[TranscodeState, int]
    """Without the excluded titles."""
    open_bytes: int
    """Size of the files still to convert."""
    saved_bytes: int
    excluded: int
    """Files of excluded titles that would be converted otherwise."""


def _excluded() -> ColumnElement[bool]:
    return exists(
        select(TitleInstance.id)
        .join(TranscodeExclusion, TranscodeExclusion.title_id == TitleInstance.title_id)
        .where(
            TitleInstance.connection_id == TranscodeItem.connection_id,
            TitleInstance.service_id == TranscodeItem.service_id,
        )
    )


async def _with_exclusion(session: AsyncSession, *where: ColumnElement[bool]) -> list[Item]:
    query = select(TranscodeItem, _excluded().label("excluded")).where(*where)
    return [Item(row, bool(excluded)) for row, excluded in await session.execute(query)]


async def overview(session: AsyncSession) -> Overview:
    status = await session.get(TranscodeStatus, 1)
    active = await _with_exclusion(
        session,
        TranscodeItem.state.in_((TranscodeState.RUNNING, TranscodeState.REPLACING)),
    )
    excluded = _excluded()
    counts = dict.fromkeys(TranscodeState, 0)
    open_bytes = left_out = 0
    for state, is_excluded, number, size in await session.execute(
        select(
            TranscodeItem.state,
            excluded.label("excluded"),
            func.count(),
            func.coalesce(func.sum(TranscodeItem.size_bytes), 0),
        ).group_by(TranscodeItem.state, "excluded")
    ):
        if is_excluded and state in GROUP_STATES[Group.OPEN]:
            left_out += number
            continue
        counts[state] += number
        if state in (TranscodeState.WAITING, TranscodeState.SEEDING):
            open_bytes += size
    saved = await session.scalar(
        select(
            func.coalesce(func.sum(TranscodeItem.size_bytes - TranscodeItem.size_after), 0)
        ).where(TranscodeItem.state == TranscodeState.DONE, TranscodeItem.size_after.is_not(None))
    )
    return Overview(
        status=status,
        active=active,
        counts=counts,
        open_bytes=open_bytes,
        saved_bytes=max(int(saved or 0), 0),
        excluded=left_out,
    )


async def page(
    session: AsyncSession, group: Group, *, number: int = 1, size: int = 50
) -> tuple[list[Item], int]:
    """A page of the files of one group, and how many there are."""
    states = GROUP_STATES[group]
    where = TranscodeItem.state.in_(states)
    total = await session.scalar(select(func.count()).select_from(TranscodeItem).where(where))
    rank = case(
        (TranscodeItem.state == TranscodeState.RUNNING, 0),
        (TranscodeItem.state == TranscodeState.REPLACING, 1),
        (TranscodeItem.requested_at.is_not(None), 2),
        (TranscodeItem.state == TranscodeState.WAITING, 3),
        else_=4,
    )
    order = (
        (rank, TranscodeItem.size_bytes.desc())
        if group is Group.OPEN
        else (TranscodeItem.finished_at.desc(),)
    )
    query = (
        select(TranscodeItem, _excluded().label("excluded"))
        .where(where)
        .order_by(*order, TranscodeItem.id)
        .offset((number - 1) * size)
        .limit(size)
    )
    found = [Item(row, bool(excluded)) for row, excluded in await session.execute(query)]
    return found, int(total or 0)


async def of_title(session: AsyncSession, title_id: int) -> tuple[list[Item], bool]:
    """The files of a title, and whether the title is excluded."""
    items = await _with_exclusion(
        session,
        exists(
            select(TitleInstance.id).where(
                TitleInstance.title_id == title_id,
                TitleInstance.connection_id == TranscodeItem.connection_id,
                TitleInstance.service_id == TranscodeItem.service_id,
            )
        ),
    )
    items.sort(key=lambda item: (item.row.label, item.row.id))
    excluded = await session.get(TranscodeExclusion, title_id) is not None
    return items, excluded


async def ask(session: AsyncSession, ids: Sequence[int], now: datetime, *, actor: str) -> int:
    """Convert these files now (ignoring the night window and the seed time). Files that run or
    are done are left as they are. ``actor`` is who asks, for the history. Returns how many were
    asked for."""
    rows = list(
        await session.scalars(
            select(TranscodeItem).where(
                TranscodeItem.id.in_(ids), TranscodeItem.state.in_(_ASKABLE)
            )
        )
    )
    for row in rows:
        row.state = TranscodeState.WAITING
        row.requested_at = now
        row.reason = row.detail = None
        row.seed_until = row.finished_at = None
    for title_id, name in dict.fromkeys((row.title_id, row.name) for row in rows):
        record(
            session,
            "transcoding.requested",
            f"„{name}“ soll jetzt verkleinert werden",
            actor=actor,
            title_id=title_id,
        )
    return len(rows)


async def exclude(session: AsyncSession, title_id: int, now: datetime) -> None:
    """Never convert this title. A running conversion of it is stopped by the job."""
    if await session.get(TranscodeExclusion, title_id) is None:
        session.add(TranscodeExclusion(title_id=title_id, created_at=now))
    items, _ = await of_title(session, title_id)
    for item in items:
        item.row.requested_at = None


async def include(session: AsyncSession, title_id: int) -> None:
    await session.execute(delete(TranscodeExclusion).where(TranscodeExclusion.title_id == title_id))
