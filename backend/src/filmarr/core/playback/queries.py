"""Reading the playbacks for pages and other areas (statistics, cleanup).

A title counts as watched as soon as anybody started it: a playback of it, or a watch state
from Jellyfin that says played or started. When it was watched last is the latest of both, so
what was played before Filmarr ran counts too. See ``docs/wiedergaben.md``.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.people.names import people_names
from filmarr.db.models.playback import MediaAccount, Playback, WatchStateRow


@dataclass(frozen=True)
class TitlePlays:
    """How often a title was played in a span of time, and by how many accounts."""

    title_id: int
    plays: int
    people: int
    last_at: datetime


def _played_state() -> ColumnElement[bool]:
    return or_(
        WatchStateRow.played.is_(True),
        WatchStateRow.play_count > 0,
        WatchStateRow.position_seconds > 0,
        WatchStateRow.last_played_at.is_not(None),
    )


async def plays_per_title(
    session: AsyncSession,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int | None = None,
) -> list[TitlePlays]:
    """Titles by number of playbacks that started in the span, most played first.

    Only playbacks Filmarr knows a title for; an episode counts for its series.
    """
    plays = func.count(Playback.id)
    query = (
        select(
            Playback.title_id,
            plays,
            func.count(func.distinct(Playback.user_id)),
            func.max(Playback.last_seen_at),
        )
        .where(Playback.title_id.is_not(None))
        .group_by(Playback.title_id)
        .order_by(plays.desc(), Playback.title_id)
    )
    if since is not None:
        query = query.where(Playback.started_at >= since)
    if until is not None:
        query = query.where(Playback.started_at < until)
    if limit is not None:
        query = query.limit(limit)
    rows = (await session.execute(query)).all()
    return [
        TitlePlays(title_id=title_id, plays=count, people=people, last_at=last_at)
        for title_id, count, people, last_at in rows
        if title_id is not None
    ]


async def last_watched(
    session: AsyncSession, title_ids: Collection[int] | None = None
) -> dict[int, datetime | None]:
    """When each watched title was watched last, from playbacks and watch states.

    A title that is missing was never watched. ``None`` means watched, but Jellyfin did not
    say when (a state that only says played).
    """
    from_playbacks = select(Playback.title_id, func.max(Playback.last_seen_at)).where(
        Playback.title_id.is_not(None)
    )
    from_states = select(WatchStateRow.title_id, func.max(WatchStateRow.last_played_at)).where(
        WatchStateRow.title_id.is_not(None), _played_state()
    )
    if title_ids is not None:
        wanted = list(title_ids)
        from_playbacks = from_playbacks.where(Playback.title_id.in_(wanted))
        from_states = from_states.where(WatchStateRow.title_id.in_(wanted))
    result: dict[int, datetime | None] = {}
    for query in (
        from_playbacks.group_by(Playback.title_id),
        from_states.group_by(WatchStateRow.title_id),
    ):
        for title_id, moment in (await session.execute(query)).all():
            if title_id is None:
                continue
            known = result.get(title_id)
            if title_id not in result or (moment is not None and (known is None or moment > known)):
                result[title_id] = moment
    return result


@dataclass(frozen=True)
class WatchedTitle:
    """A film or series somebody watched: how much of it, and when last."""

    title_id: int
    items: int
    """Films and episodes of it that were played at all (for a film: 1)."""
    finished: int
    """Of those, played to the end."""
    last_at: datetime | None
    """``None``: watched, but Jellyfin did not say when."""


async def watched_titles(
    session: AsyncSession,
    *,
    user_ids: Collection[str] | None = None,
    limit: int | None = None,
) -> list[WatchedTitle]:
    """What the accounts watched, from their states in Jellyfin: the latest first, what has no
    date last. ``user_ids`` ``None``: every account; an empty collection: none."""
    if user_ids is not None and not user_ids:
        return []
    last = func.max(WatchStateRow.last_played_at)
    query = (
        select(
            WatchStateRow.title_id,
            func.count(func.distinct(WatchStateRow.item_id)),
            func.count(
                func.distinct(case((WatchStateRow.played.is_(True), WatchStateRow.item_id)))
            ),
            last,
        )
        .where(WatchStateRow.title_id.is_not(None), _played_state())
        .group_by(WatchStateRow.title_id)
        .order_by(last.desc().nulls_last(), WatchStateRow.title_id)
    )
    if user_ids is not None:
        query = query.where(WatchStateRow.user_id.in_(list(user_ids)))
    if limit is not None:
        query = query.limit(limit)
    return [
        WatchedTitle(title_id=title_id, items=items, finished=finished, last_at=moment)
        for title_id, items, finished, moment in (await session.execute(query)).all()
        if title_id is not None
    ]


# ------------------------------------------------------------------------- the history


@dataclass(frozen=True)
class PlaybackQuery:
    """Which playbacks a list shows. Empty fields do not filter."""

    user_ids: tuple[str, ...] = ()
    item_kind: str | None = None
    """``movie`` or ``episode``."""
    title_id: int | None = None
    since: datetime | None = None
    """Started at or after."""
    until: datetime | None = None
    """Started before."""
    search: str = ""
    """Part of the name of the film, the episode, the series or the account."""
    running: bool | None = None
    limit: int = 50
    offset: int = 0


async def find_playbacks(session: AsyncSession, query: PlaybackQuery) -> tuple[list[Playback], int]:
    """Playbacks, the latest start first, and how many there are in all."""
    conditions: list[ColumnElement[bool]] = []
    if query.user_ids:
        conditions.append(Playback.user_id.in_(query.user_ids))
    if query.item_kind:
        conditions.append(Playback.item_kind == query.item_kind)
    if query.title_id is not None:
        conditions.append(Playback.title_id == query.title_id)
    if query.since is not None:
        conditions.append(Playback.started_at >= query.since)
    if query.until is not None:
        conditions.append(Playback.started_at < query.until)
    if query.running is not None:
        conditions.append(
            Playback.ended_at.is_(None) if query.running else Playback.ended_at.is_not(None)
        )
    words = query.search.strip()
    if words:
        pattern = f"%{words}%"
        conditions.append(
            or_(
                Playback.name.ilike(pattern),
                Playback.series_name.ilike(pattern),
                Playback.user_name.ilike(pattern),
            )
        )
    total = await session.scalar(select(func.count(Playback.id)).where(*conditions))
    rows = await session.scalars(
        select(Playback)
        .where(*conditions)
        .order_by(Playback.started_at.desc(), Playback.id.desc())
        .limit(query.limit)
        .offset(query.offset)
    )
    return list(rows.all()), total or 0


async def running_now(session: AsyncSession) -> list[Playback]:
    """What runs now, the latest start first."""
    rows = await session.scalars(
        select(Playback)
        .where(Playback.ended_at.is_(None))
        .order_by(Playback.started_at.desc(), Playback.id.desc())
    )
    return list(rows.all())


async def account_names(session: AsyncSession) -> dict[str, str]:
    """The current name of each account Filmarr knows, by its id in Jellyfin: the name of the
    person it belongs to (FP-22), else the account's own."""
    rows = await session.execute(select(MediaAccount.user_id, MediaAccount.name))
    names: dict[str, str] = dict(rows.all())
    for user_id, person in (await people_names(session)).jellyfin.items():
        names[user_id] = person
    return names


# --------------------------------------------------------------------------- the people


@dataclass(frozen=True)
class Person:
    """An account of Jellyfin with what it watched."""

    user_id: str
    name: str
    is_admin: bool
    is_disabled: bool
    gone: bool
    """Jellyfin no longer lists it."""
    plays: int
    """Playbacks in all."""
    recent_plays: int
    """Playbacks that started at or after ``since``."""
    last_played_at: datetime | None
    watching: int
    """Playbacks that run now."""


async def people(session: AsyncSession, *, since: datetime) -> list[Person]:
    """Every account, the one that watched last first; accounts that never watched at the end,
    by name. Accounts Jellyfin no longer lists stay while their playbacks do."""
    recent = func.sum(case((Playback.started_at >= since, 1), else_=0))
    running = func.sum(case((Playback.ended_at.is_(None), 1), else_=0))
    counted = await session.execute(
        select(
            Playback.user_id,
            func.count(Playback.id),
            recent,
            func.max(Playback.last_seen_at),
            running,
            func.max(Playback.user_name),
        ).group_by(Playback.user_id)
    )
    stats = {row[0]: tuple(row[1:]) for row in counted}
    accounts = {account.user_id: account for account in await session.scalars(select(MediaAccount))}
    persons = (await people_names(session)).jellyfin
    found: list[Person] = []
    for user_id in {*accounts, *stats}:
        account = accounts.get(user_id)
        plays, recent_plays, last_at, watching, stored_name = stats.get(
            user_id, (0, 0, None, 0, None)
        )
        found.append(
            Person(
                user_id=user_id,
                name=persons.get(user_id)
                or (account.name if account else (stored_name or user_id)),
                is_admin=account.is_admin if account else False,
                is_disabled=account.is_disabled if account else False,
                gone=account is None or account.gone_at is not None,
                plays=plays or 0,
                recent_plays=recent_plays or 0,
                last_played_at=last_at,
                watching=watching or 0,
            )
        )
    never = datetime.min.replace(tzinfo=UTC)
    found.sort(key=lambda person: person.name.casefold())
    found.sort(key=lambda person: person.last_played_at or never, reverse=True)
    return found


# ------------------------------------------------------------------- who watched a title


@dataclass(frozen=True)
class Watcher:
    """One account and one title: what it watched of it, for "Gesehen von"."""

    user_id: str
    name: str
    plays: int
    """Playbacks Filmarr wrote down (for a series: of all its episodes)."""
    last_at: datetime | None
    """Watched last, from the playbacks and from what Jellyfin keeps."""
    completed: bool
    """A film: watched to the end at least once."""
    episodes_played: int
    """A series: episodes this account watched to the end."""
    last_season: int | None
    last_episode: int | None
    """A series: the episode it watched last."""
    progress: float | None
    """How far the last playback got."""
    watching: bool
    """It runs now."""


async def title_watchers(session: AsyncSession, title_id: int) -> list[Watcher]:
    """Every account that watched something of a title, the latest first."""
    playbacks = (
        await session.scalars(
            select(Playback)
            .where(Playback.title_id == title_id)
            .order_by(Playback.last_seen_at, Playback.id)
        )
    ).all()
    states = (
        await session.scalars(
            select(WatchStateRow).where(WatchStateRow.title_id == title_id, _played_state())
        )
    ).all()
    names = await account_names(session)
    by_user: dict[str, list[Playback]] = {}
    for row in playbacks:
        by_user.setdefault(row.user_id, []).append(row)
    states_by_user: dict[str, list[WatchStateRow]] = {}
    for state in states:
        states_by_user.setdefault(state.user_id, []).append(state)

    found: list[Watcher] = []
    for user_id in {*by_user, *states_by_user}:
        rows = by_user.get(user_id, [])
        user_states = states_by_user.get(user_id, [])
        last = rows[-1] if rows else None
        moments = [row.last_seen_at for row in rows] + [
            state.last_played_at for state in user_states if state.last_played_at
        ]
        played_items = {state.item_id for state in user_states if state.played} | {
            row.item_id for row in rows if row.completed
        }
        episodes = {item_id for item_id in played_items if _is_episode(item_id, rows, user_states)}
        last_state = max(
            (state for state in user_states if state.last_played_at),
            key=lambda state: state.last_played_at or datetime.min.replace(tzinfo=UTC),
            default=None,
        )
        season, episode = _last_episode(last, last_state)
        found.append(
            Watcher(
                user_id=user_id,
                name=names.get(user_id) or (last.user_name if last else None) or user_id,
                plays=len(rows),
                last_at=max(moments) if moments else None,
                completed=bool(played_items - episodes),
                episodes_played=len(episodes),
                last_season=season,
                last_episode=episode,
                progress=last.progress if last else None,
                watching=any(row.ended_at is None for row in rows),
            )
        )
    never = datetime.min.replace(tzinfo=UTC)
    found.sort(key=lambda watcher: watcher.name.casefold())
    found.sort(key=lambda watcher: watcher.last_at or never, reverse=True)
    return found


def _is_episode(item_id: str, rows: Sequence[Playback], states: Sequence[WatchStateRow]) -> bool:
    kinds = {row.item_kind for row in rows if row.item_id == item_id} | {
        state.item_kind for state in states if state.item_id == item_id
    }
    return "episode" in kinds


def _last_episode(
    last: Playback | None, state: WatchStateRow | None
) -> tuple[int | None, int | None]:
    """The episode watched last: from the latest playback, or from what Jellyfin keeps if
    that is later."""
    state_later = (
        state is not None
        and state.last_played_at is not None
        and last is not None
        and state.last_played_at > last.last_seen_at
    )
    if last is not None and last.item_kind == "episode" and not state_later:
        return last.season_number, last.episode_number
    if state is not None and state.item_kind == "episode":
        return state.season_number, state.episode_number
    return None, None
