"""From a sighting of a playback to one row in ``playbacks``.

Three ways report playbacks, and each sees a part of them:

- the webhook plugin: start and stop with their exact time, device and "to the end";
- the sessions, asked every half minute: what runs now, where it stands, on which device;
- the activity log: start and stop with their time, but neither device nor position.

Each report is a ``Sighting``. ``record`` finds the row it belongs to among the playbacks of the
same account and the same film or episode, or makes a new one, so that a playback reported by
two or three ways stands there once. The rules, in short:

- A start belongs to the playback that began within ``TOLERANCE`` of it. A playback first seen
  in the sessions began at an unknown moment before: a start up to ``LOOKBACK`` earlier moves
  its beginning.
- A running playback in the sessions belongs to the open playback of the account and entry, or
  to one that only vanished from the sessions a moment ago (it goes on).
- A stop closes the open playback, or makes the end of one that vanished from the sessions
  exact.

The sessions poll closes what it no longer sees (``close_vanished``) and a playback nobody has
confirmed for ``STALE`` is over (``close_stale``).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.playback import (
    MediaAccount,
    Playback,
    PlaybackEnd,
    PlaybackSource,
    WatchStateRow,
)
from filmarr.db.models.titles import LibraryItem
from filmarr.integrations.mediaserver.base import MediaItem, MediaKind

TOLERANCE = timedelta(minutes=2)
"""Two reports this close in time are about the same moment."""
GONE_GRACE = timedelta(minutes=3)
"""A playback that vanished from the sessions and shows up again this soon goes on."""
STALE = timedelta(minutes=15)
"""An open playback nobody has confirmed for this long is over."""
LOOKBACK = timedelta(hours=6)
"""How long before Filmarr first saw it a playback may have begun."""
COMPLETE_AT = 0.9
"""Watched this far counts as watched to the end (Jellyfin's "MaxResumePct", 90 by default)."""
MAX_STEP = timedelta(seconds=90)
"""The most one look at the sessions adds to the time watched: they are asked every half minute,
a longer gap means they were not."""

WATCHED_KINDS = (MediaKind.MOVIE, MediaKind.EPISODE)
"""Only films and episodes are recorded: no music, no trailers, no live TV."""


class SightingKind(StrEnum):
    START = "start"
    RUNNING = "running"
    STOP = "stop"


@dataclass(frozen=True)
class Sighting:
    """What one source says about one playback at one moment."""

    kind: SightingKind
    source: PlaybackSource
    at: datetime
    user_id: str
    item: MediaItem
    user_name: str | None = None
    device: str | None = None
    client: str | None = None
    method: str | None = None
    session_id: str | None = None
    position: timedelta | None = None
    progress: float | None = None
    paused: bool = False
    completed: bool | None = None
    """Only a stop: watched to the end. ``None``: the source does not say."""
    bitrate: int | None = None
    """Only the sessions: bits per second of what is sent now."""
    remote: bool | None = None
    reasons: tuple[str, ...] = ()
    """Only the sessions: why Jellyfin converts it."""


def _seconds(value: timedelta | None) -> int | None:
    return int(value.total_seconds()) if value is not None else None


def _compatible(row: Playback, sighting: Sighting) -> bool:
    """Two playbacks of the same entry by the same account at once are told apart by the
    session and the device, where both sides know them."""
    if sighting.session_id and row.session_id and sighting.session_id != row.session_id:
        return False
    return not (sighting.device and row.device and sighting.device != row.device)


def _end_of(row: Playback) -> datetime:
    return row.ended_at or row.last_seen_at


def _match(rows: Sequence[Playback], sighting: Sighting) -> Playback | None:
    """The row ``sighting`` belongs to. ``rows`` are the playbacks of the same account and
    entry, oldest first."""
    at = sighting.at
    candidates = [row for row in rows if _compatible(row, sighting)]
    open_rows = [row for row in candidates if row.ended_at is None]
    match sighting.kind:
        case SightingKind.START:
            later = [row for row in candidates if row.started_at >= at - TOLERANCE]
            if later:
                first = later[0]
                close = abs(first.started_at - at) <= TOLERANCE
                if close or (not first.start_known and first.started_at - at <= LOOKBACK):
                    return first
            # Started again while the last one still counts as running.
            return next(
                (
                    row
                    for row in reversed(open_rows)
                    if row.started_at <= at <= row.last_seen_at + STALE
                ),
                None,
            )
        case SightingKind.RUNNING:
            running = next(
                (row for row in reversed(open_rows) if row.started_at <= at + TOLERANCE), None
            )
            if running is not None:
                return running
            return next(
                (
                    row
                    for row in reversed(candidates)
                    if row.ended_at is not None
                    and (
                        (row.end is PlaybackEnd.GONE and at <= row.ended_at + GONE_GRACE)
                        or (row.end is PlaybackEnd.STOPPED and at <= row.ended_at + TOLERANCE)
                    )
                ),
                None,
            )
        case SightingKind.STOP:
            running = next(
                (row for row in reversed(open_rows) if row.started_at <= at + TOLERANCE), None
            )
            if running is not None:
                return running
            return next(
                (
                    row
                    for row in reversed(candidates)
                    if row.ended_at is not None
                    and row.started_at - TOLERANCE <= at
                    and (
                        (row.end is PlaybackEnd.GONE and at <= row.ended_at + STALE)
                        or abs(at - row.ended_at) <= TOLERANCE
                    )
                ),
                None,
            )


def _sample(row: Playback, sighting: Sighting) -> None:
    """Add what was watched since the sessions showed it last, for the statistics. Time in
    which it was paused at the last look does not count."""
    before = row.sampled_at
    row.sampled_at = sighting.at
    if sighting.remote is not None:
        row.remote = sighting.remote or bool(row.remote)
    if sighting.reasons:
        row.transcode_reasons = sorted({*(row.transcode_reasons or ()), *sighting.reasons})
    if before is None or sighting.at <= before:
        return
    seconds = 0 if row.paused else int(min(sighting.at - before, MAX_STEP).total_seconds())
    row.watched_seconds = (row.watched_seconds or 0) + seconds
    if sighting.bitrate:
        row.sent_bytes = (row.sent_bytes or 0) + sighting.bitrate * seconds // 8


def completed_from(progress: float | None) -> bool | None:
    return None if progress is None else progress >= COMPLETE_AT


class Recorder:
    """Writes sightings of one Jellyfin connection into ``playbacks``. Not thread-safe: the
    watcher holds one lock around every run."""

    def __init__(self, session: AsyncSession, connection_id: int) -> None:
        self.session = session
        self.connection_id = connection_id
        self.created = 0
        self.changed = 0
        self._names: dict[str, str] | None = None
        self._titles: dict[str, int | None] = {}

    async def record(self, sighting: Sighting, *, now: datetime) -> Playback | None:
        """The row of the playback after this sighting, ``None`` for what is not recorded
        (music, a trailer) or a stop that came after Filmarr saw it run on."""
        item = sighting.item
        if item.kind not in WATCHED_KINDS:
            return None
        rows = (
            await self.session.scalars(
                select(Playback)
                .where(
                    Playback.connection_id == self.connection_id,
                    Playback.user_id == sighting.user_id,
                    Playback.item_id == item.id,
                    Playback.started_at >= sighting.at - LOOKBACK - timedelta(days=1),
                    Playback.started_at <= sighting.at + LOOKBACK,
                )
                .order_by(Playback.started_at, Playback.id)
            )
        ).all()
        row = _match(rows, sighting)
        if row is None:
            if sighting.kind is SightingKind.STOP and any(
                row.ended_at is None and row.last_seen_at > sighting.at + TOLERANCE for row in rows
            ):
                # The sessions saw it run on after this stop: they know better.
                return None
            row = await self._create(sighting)
            self.created += 1
        else:
            self.changed += 1
        self._apply(row, sighting, now=now)
        return row

    async def _create(self, sighting: Sighting) -> Playback:
        item = sighting.item
        row = Playback(
            connection_id=self.connection_id,
            title_id=await self._title_of(item),
            user_id=sighting.user_id,
            user_name=sighting.user_name or (await self._account_names()).get(sighting.user_id),
            item_id=item.id,
            item_kind=item.kind.value,
            name=item.name,
            year=item.year,
            series_item_id=item.series_id,
            series_name=item.series_name,
            season_number=item.season_number,
            episode_number=item.episode_number,
            episode_number_end=item.episode_number_end,
            started_at=sighting.at,
            start_known=sighting.kind is SightingKind.START,
            last_seen_at=sighting.at,
            runtime_seconds=_seconds(item.runtime),
            sources=[],
            created_at=sighting.at,
        )
        if sighting.kind is SightingKind.STOP:
            row.ended_at = sighting.at
            row.end = PlaybackEnd.STOPPED
        self.session.add(row)
        return row

    def _apply(self, row: Playback, sighting: Sighting, *, now: datetime) -> None:
        at = sighting.at
        item = sighting.item
        if sighting.source is PlaybackSource.SESSIONS:
            _sample(row, sighting)  # before the row takes over what is paused now
        if sighting.source.value not in row.sources:
            row.sources = [*row.sources, sighting.source.value]
        for name, value in (
            ("user_name", sighting.user_name),
            ("device", sighting.device),
            ("client", sighting.client),
            ("method", sighting.method),
            ("session_id", sighting.session_id),
            ("series_item_id", item.series_id),
            ("series_name", item.series_name),
        ):
            if value and getattr(row, name) != value:
                setattr(row, name, value)
        if item.name and not row.name:
            row.name = item.name
        if item.runtime is not None:
            row.runtime_seconds = _seconds(item.runtime)
        if sighting.position is not None:
            row.position_seconds = _seconds(sighting.position)
        if sighting.progress is not None:
            row.progress = max(row.progress or 0.0, sighting.progress)

        match sighting.kind:
            case SightingKind.START:
                if not row.start_known or at < row.started_at:
                    row.started_at = min(row.started_at, at) if row.start_known else at
                row.start_known = True
                row.last_seen_at = max(row.last_seen_at, at)
            case SightingKind.RUNNING:
                if row.ended_at is not None and row.end is PlaybackEnd.GONE:
                    # It only vanished from one look at the sessions.
                    row.ended_at = None
                    row.end = None
                if row.ended_at is None:
                    row.paused = sighting.paused
                row.last_seen_at = max(row.last_seen_at, at)
            case SightingKind.STOP:
                if row.ended_at is None or row.end is not PlaybackEnd.STOPPED:
                    row.ended_at = max(at, row.started_at)
                    row.end = PlaybackEnd.STOPPED
                row.paused = False
                row.last_seen_at = max(row.last_seen_at, at)
        if sighting.completed is not None:
            row.completed = sighting.completed
        elif row.ended_at is not None and row.completed is None:
            row.completed = completed_from(row.progress)
        row.updated_at = now

    async def _account_names(self) -> dict[str, str]:
        if self._names is None:
            accounts = await self.session.scalars(
                select(MediaAccount).where(MediaAccount.connection_id == self.connection_id)
            )
            self._names = {account.user_id: account.name for account in accounts}
        return self._names

    async def _title_of(self, item: MediaItem) -> int | None:
        """The title of a film, or of the series of an episode, as the sync matched it."""
        key = item.series_id or item.id
        if key not in self._titles:
            self._titles[key] = await self.session.scalar(
                select(LibraryItem.title_id).where(
                    LibraryItem.connection_id == self.connection_id, LibraryItem.item_id == key
                )
            )
        return self._titles[key]


async def close_vanished(
    session: AsyncSession, connection_id: int, running: set[int], *, now: datetime
) -> int:
    """Close the open playbacks of a connection that the sessions no longer show. ``running``
    holds the rows the sessions just confirmed. The end is the last moment it was seen."""
    rows = (
        await session.scalars(
            select(Playback).where(
                Playback.connection_id == connection_id, Playback.ended_at.is_(None)
            )
        )
    ).all()
    closed = 0
    for row in rows:
        if row.id in running:
            continue
        row.ended_at = row.last_seen_at
        row.end = PlaybackEnd.GONE
        row.paused = False
        row.completed = completed_from(row.progress) if row.completed is None else row.completed
        row.updated_at = now
        closed += 1
    return closed


async def close_stale(session: AsyncSession, *, now: datetime) -> int:
    """Close open playbacks nobody has confirmed for ``STALE``: the sessions could not be asked
    (Jellyfin away, Filmarr stopped), and no stop came."""
    rows = (
        await session.scalars(
            select(Playback).where(Playback.ended_at.is_(None), Playback.last_seen_at < now - STALE)
        )
    ).all()
    for row in rows:
        row.ended_at = row.last_seen_at
        row.end = PlaybackEnd.GONE
        row.paused = False
        row.completed = completed_from(row.progress) if row.completed is None else row.completed
        row.updated_at = now
    return len(rows)


async def fill_from_states(session: AsyncSession, connection_id: int) -> int:
    """Tell ended playbacks that do not know how far they got what the last state of their
    account and entry says: the activity log knows start and stop, not the position. Only the
    latest playback of an account and entry, and only from a state not older than it."""
    candidates = (
        await session.scalars(
            select(Playback).where(
                Playback.connection_id == connection_id,
                Playback.ended_at.is_not(None),
                Playback.progress.is_(None),
            )
        )
    ).all()
    if not candidates:
        return 0
    items = list({row.item_id for row in candidates})
    latest = {
        (user_id, item_id): started_at
        for user_id, item_id, started_at in (
            await session.execute(
                select(Playback.user_id, Playback.item_id, func.max(Playback.started_at))
                .where(Playback.connection_id == connection_id, Playback.item_id.in_(items))
                .group_by(Playback.user_id, Playback.item_id)
            )
        )
    }
    states = {
        (state.user_id, state.item_id): state
        for state in await session.scalars(
            select(WatchStateRow).where(
                WatchStateRow.connection_id == connection_id, WatchStateRow.item_id.in_(items)
            )
        )
    }
    filled = 0
    for row in candidates:
        key = (row.user_id, row.item_id)
        state = states.get(key)
        if state is None or state.last_played_at is None or latest.get(key) != row.started_at:
            continue
        # A playback known only from its stop began up to LOOKBACK before.
        if state.last_played_at < row.started_at - (TOLERANCE if row.start_known else LOOKBACK):
            continue
        if state.position_seconds and row.runtime_seconds:
            row.position_seconds = state.position_seconds
            row.progress = min(state.position_seconds / row.runtime_seconds, 1.0)
        elif state.played:
            row.progress = 1.0
        else:
            continue
        if row.completed is None:
            row.completed = state.played if state.played else completed_from(row.progress)
        filled += 1
    return filled


async def link_titles(session: AsyncSession, connection_id: int) -> None:
    """Give playbacks and watch states without a title the one the sync has found since."""
    for table in (Playback, WatchStateRow):
        key = func.coalesce(table.series_item_id, table.item_id)
        await session.execute(
            update(table)
            .where(table.connection_id == connection_id, table.title_id.is_(None))
            .values(
                title_id=select(LibraryItem.title_id)
                .where(
                    LibraryItem.connection_id == table.connection_id,
                    LibraryItem.item_id == key,
                )
                .scalar_subquery()
            )
            .execution_options(synchronize_session=False)
        )
