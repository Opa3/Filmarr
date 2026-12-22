"""What Filmarr suggests to delete, and why (FP-21.1).

Three rules, each a filter of "Nicht mehr angeschaut" (``find_unwatched``), so a suggestion
always matches what that view shows with the same filters:

- ``never``: nobody ever started it, and it has been there for ``never_months``.
- ``long_ago``: watched, but not for ``watched_months``.
- ``large``: takes at least ``large_bytes`` and nobody watched it for ``large_months`` (never
  watched only if it has been there that long).

A film or a series gets one suggestion with the first rule it meets, in that order. Seasons of a
series that is not suggested as a whole get their own, but only seasons somebody watched
(``long_ago`` and ``large``): a season nobody started may be the next one to watch, and Filmarr
does not know when a single season came.

Passed over ("übergehen") is kept in ``cleanup_dismissals`` with what the suggestion looked
like: size, episodes, when it was watched last. While that stays the same, the suggestion stays
away; once something changes, it is back. Nothing here deletes anything.

What Filmarr does not find in Jellyfin, and no playback names, is not suggested: nobody knows
whether it was watched (``Checked.unknown`` counts them, so the page can say so).

Titles only Jellyfin has are suggested too (``Unwatched.only_in_jellyfin``). They cannot be
deleted from here: Filmarr deletes through Radarr and Sonarr, never in Jellyfin.
"""

import calendar
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.playback.unwatched import Unwatched, UnwatchedQuery, find_unwatched
from filmarr.core.settings.sections.cleanup import CleanupSettings
from filmarr.db.models.cleanup import CleanupDismissal
from filmarr.db.models.titles import TitleKind

GB = 1024**3
_ALL = 1_000_000
"""``find_unwatched`` pages its answer; here every match counts."""


class Rule(StrEnum):
    """Why something is suggested."""

    NEVER = "never"
    LONG_AGO = "long_ago"
    LARGE = "large"


@dataclass(frozen=True)
class Rules:
    """The thresholds, from the settings section ``cleanup``."""

    watched_months: int = 12
    never_months: int = 6
    large_bytes: int = 50 * GB
    large_months: int = 4
    seasons: bool = True

    @classmethod
    def from_settings(cls, settings: CleanupSettings) -> "Rules":
        return cls(
            watched_months=settings.watched_months,
            never_months=settings.never_months,
            large_bytes=settings.large_gb * GB,
            large_months=settings.large_months,
            seasons=settings.seasons,
        )


@dataclass(frozen=True)
class Suggestion:
    """A film, a series or a season that could go, with the row of "Nicht mehr angeschaut"
    it comes from."""

    entry: Unwatched
    rule: Rule
    dismissed_at: datetime | None = None
    """Passed over at this moment, and nothing changed since."""

    @property
    def key(self) -> tuple[int, int | None]:
        return self.entry.title.id, self.entry.season_number


@dataclass(frozen=True)
class Checked:
    """What the rules looked at, so an empty page can say why it is empty. Films and series
    as a whole, of the kind asked for."""

    titles: int = 0
    """All with files."""
    watched_lately: int = 0
    """Not suggested: somebody watched them within ``watched_months``."""
    too_new: int = 0
    """Not suggested: nobody watched them, but they are not there for ``never_months`` yet."""
    unknown: int = 0
    """Not suggested: Filmarr does not find them in Jellyfin, so it does not know whether
    anybody watched them."""


@dataclass(frozen=True)
class SuggestionPage:
    items: list[Suggestion]
    total: int
    total_size_bytes: int
    """What all matches take together, not only this page."""
    dismissed: int
    """Matches passed over (and unchanged since)."""
    checked: Checked


class NotSuggestedError(Exception):
    """Passing over something that is not suggested (any more)."""


def months_before(moment: datetime, months: int) -> datetime:
    """The same day and time ``months`` calendar months earlier (the last day of a shorter
    month)."""
    count = moment.year * 12 + moment.month - 1 - months
    year, month = divmod(count, 12)
    day = min(moment.day, calendar.monthrange(year, month + 1)[1])
    return moment.replace(year=year, month=month + 1, day=day)


type _Keep = Callable[[Unwatched], bool]


def _whole_rules(rules: Rules, now: datetime) -> list[tuple[Rule, UnwatchedQuery, _Keep]]:
    never_since = months_before(now, rules.never_months)
    watched_since = months_before(now, rules.watched_months)
    large_since = months_before(now, rules.large_months)

    def large(row: Unwatched) -> bool:
        return row.watched or (row.added_at is not None and row.added_at < large_since)

    return [
        (
            Rule.NEVER,
            UnwatchedQuery(never=True, added_before=never_since, limit=_ALL),
            lambda row: True,
        ),
        (
            Rule.LONG_AGO,
            UnwatchedQuery(not_since=watched_since, known_only=True, limit=_ALL),
            lambda row: row.watched,
        ),
        (
            Rule.LARGE,
            UnwatchedQuery(
                not_since=large_since, min_size=rules.large_bytes, known_only=True, limit=_ALL
            ),
            large,
        ),
    ]


def _season_rules(rules: Rules, now: datetime) -> list[tuple[Rule, UnwatchedQuery, _Keep]]:
    def per_season(not_since: datetime, min_size: int | None = None) -> UnwatchedQuery:
        return UnwatchedQuery(
            not_since=not_since,
            min_size=min_size,
            kind=TitleKind.SERIES,
            per_season=True,
            known_only=True,
            limit=_ALL,
        )

    return [
        (
            Rule.LONG_AGO,
            per_season(months_before(now, rules.watched_months)),
            lambda row: row.watched,
        ),
        (
            Rule.LARGE,
            per_season(months_before(now, rules.large_months), rules.large_bytes),
            lambda row: row.watched,
        ),
    ]


async def _apply(
    session: AsyncSession, checks: list[tuple[Rule, UnwatchedQuery, _Keep]]
) -> dict[tuple[int, int | None], Suggestion]:
    """Each row once, with the first rule that keeps it."""
    found: dict[tuple[int, int | None], Suggestion] = {}
    for rule, query, keep in checks:
        page = await find_unwatched(session, query)
        for row in page.items:
            key = (row.title.id, row.season_number)
            if key not in found and keep(row):
                found[key] = Suggestion(row, rule)
    return found


async def suggestions(session: AsyncSession, rules: Rules, *, now: datetime) -> list[Suggestion]:
    """Every suggestion, those passed over included (with ``dismissed_at``)."""
    found = await _apply(session, _whole_rules(rules, now))
    if rules.seasons:
        whole = {title_id for title_id, _ in found}
        seasons = await _apply(session, _season_rules(rules, now))
        found.update({key: item for key, item in seasons.items() if key[0] not in whole})
    dismissals = await _dismissals(session)
    return [_passed_over(item, dismissals.get(key)) for key, item in found.items()]


async def find_suggestions(
    session: AsyncSession,
    rules: Rules,
    *,
    now: datetime,
    kind: TitleKind | None = None,
    rule: Rule | None = None,
    dismissed: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> SuggestionPage:
    """The suggestions the page lists, the biggest first. ``dismissed``: only those passed
    over instead of only the others."""
    every = await suggestions(session, rules, now=now)
    chosen = [
        item
        for item in every
        if (kind is None or item.entry.title.kind is kind) and (rule is None or item.rule is rule)
    ]
    passed = [item for item in chosen if item.dismissed_at is not None]
    shown = passed if dismissed else [item for item in chosen if item.dismissed_at is None]
    shown.sort(key=lambda item: (item.entry.title.sort_name, item.entry.season_number or 0))
    shown.sort(key=lambda item: item.entry.size_bytes or 0, reverse=True)
    return SuggestionPage(
        items=shown[offset : offset + limit],
        total=len(shown),
        total_size_bytes=sum(item.entry.size_bytes or 0 for item in shown),
        dismissed=len(passed),
        checked=await _checked(session, kind, every),
    )


async def _checked(
    session: AsyncSession, kind: TitleKind | None, every: list[Suggestion]
) -> Checked:
    whole = {item.entry.title.id for item in every if item.entry.season_number is None}
    rows = (await find_unwatched(session, UnwatchedQuery(kind=kind, limit=_ALL))).items
    kept = [row for row in rows if row.title.id not in whole]
    lately = sum(1 for row in kept if row.watched)
    unknown = sum(1 for row in kept if row.unknown)
    return Checked(
        titles=len(rows),
        watched_lately=lately,
        too_new=len(kept) - lately - unknown,
        unknown=unknown,
    )


async def dismiss(
    session: AsyncSession,
    rules: Rules,
    *,
    now: datetime,
    title_id: int,
    season_number: int | None,
    actor: str,
) -> Suggestion:
    """Pass a suggestion over: it stays away until something about it changes."""
    found = next(
        (
            item
            for item in await suggestions(session, rules, now=now)
            if item.key == (title_id, season_number)
        ),
        None,
    )
    if found is None:
        raise NotSuggestedError(f"title {title_id}, season {season_number} is not suggested")
    await session.execute(delete(CleanupDismissal).where(*_where(title_id, season_number)))
    entry = found.entry
    session.add(
        CleanupDismissal(
            title_id=title_id,
            season_number=season_number,
            size_bytes=entry.size_bytes,
            episodes=entry.episodes,
            watched=entry.watched,
            last_watched_at=entry.last_watched_at,
            dismissed_at=now,
            dismissed_by=actor,
        )
    )
    await session.commit()
    return replace(found, dismissed_at=now)


async def restore(session: AsyncSession, *, title_id: int, season_number: int | None) -> None:
    """Suggest it again. Nothing passed over: nothing happens."""
    await session.execute(delete(CleanupDismissal).where(*_where(title_id, season_number)))
    await session.commit()


def _where(title_id: int, season_number: int | None) -> tuple[ColumnElement[bool], ...]:
    season = (
        CleanupDismissal.season_number.is_(None)
        if season_number is None
        else CleanupDismissal.season_number == season_number
    )
    return CleanupDismissal.title_id == title_id, season


async def _dismissals(
    session: AsyncSession,
) -> dict[tuple[int, int | None], CleanupDismissal]:
    rows = await session.scalars(select(CleanupDismissal).order_by(CleanupDismissal.id))
    return {(row.title_id, row.season_number): row for row in rows}


def _passed_over(item: Suggestion, dismissal: CleanupDismissal | None) -> Suggestion:
    """Passed over, if the suggestion still looks as it did then."""
    if dismissal is None:
        return item
    entry = item.entry
    then = (dismissal.size_bytes, dismissal.episodes, dismissal.watched, dismissal.last_watched_at)
    if then != (entry.size_bytes, entry.episodes, entry.watched, entry.last_watched_at):
        return item
    return replace(item, dismissed_at=dismissal.dismissed_at)
