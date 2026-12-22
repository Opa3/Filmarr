"""Requests in Seerr per person, and how long they took until they were in Jellyfin.

The requests come from ``requests`` (Seerr's own list, also from before Filmarr ran). A request
counts in the span it was made in. When it arrived is the first ``title.available`` of its title
at or after the request: the sync writes it when Jellyfin first shows the title, or more
episodes of a series, with the time Jellyfin added them. For a series the arrival has to bring
one of the requested seasons, if Filmarr knows them.

Filmarr's history begins with its first sync: a request that arrived before has no duration.
It still counts as available if Seerr says so (request ``completed`` or the title
``available``).
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.people.names import people_names
from filmarr.core.stats.periods import Period, span
from filmarr.core.titles.events import TITLE_AVAILABLE, display_name
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleKind, TitleRequest

BANDS = (3_600, 6 * 3_600, 24 * 3_600, 3 * 86_400, 7 * 86_400)
"""Upper bounds of the bands of ``Requests.spread`` in seconds (not included). The last band
has none: 7 days and more."""


@dataclass(frozen=True)
class Person:
    name: str | None
    """The person the Seerr account belongs to (FP-22), else the name Seerr shows. ``None``:
    Seerr named nobody."""
    requests: int
    available: int
    declined: int
    median_seconds: int | None
    """From the request until it was in Jellyfin, over the requests with a known duration."""


@dataclass(frozen=True)
class Slowest:
    title_id: int
    name: str
    seconds: int


@dataclass(frozen=True)
class Requests:
    period: Period
    start: datetime
    end: datetime
    requests: int
    available: int
    pending: int
    """Waiting for a decision."""
    underway: int
    """Approved (or failed on the way to Radarr or Sonarr), not there yet."""
    declined: int
    measured: int
    """Available requests with a known duration."""
    median_seconds: int | None
    slowest: Slowest | None
    spread: list[int]
    """Requests with a known duration per band of ``BANDS``, the open band last."""
    people: list[Person]
    """Most requests first."""
    since: datetime | None
    """The first arrival in Filmarr's history: durations are known from there."""


@dataclass
class _Count:
    requests: int = 0
    available: int = 0
    declined: int = 0
    durations: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class _Arrival:
    at: datetime
    seasons: frozenset[int] | None
    """The seasons that came; ``None``: a film, or not known."""


def _arrival(data: dict[str, Any], at: datetime) -> _Arrival:
    seasons = data.get("new_seasons")
    return _Arrival(
        at=at,
        seasons=frozenset(int(s) for s in seasons) if isinstance(seasons, list) else None,
    )


def _arrived(
    request: TitleRequest, kind: TitleKind, arrivals: Sequence[_Arrival]
) -> datetime | None:
    """When the request was in Jellyfin: the first fitting arrival at or after it."""
    wanted = set(request.seasons) if kind is TitleKind.SERIES else set()
    for arrival in arrivals:
        if arrival.at < request.requested_at:
            continue
        if wanted and arrival.seasons is not None and not wanted & arrival.seasons:
            continue
        return arrival.at
    return None


def _band(seconds: int) -> int:
    for index, bound in enumerate(BANDS):
        if seconds < bound:
            return index
    return len(BANDS)


def _median(values: list[int]) -> int | None:
    return int(median(values)) if values else None


async def _arrivals(
    session: AsyncSession, title_ids: set[int], since: datetime
) -> dict[int, list[_Arrival]]:
    result: dict[int, list[_Arrival]] = defaultdict(list)
    if not title_ids:
        return result
    rows = await session.execute(
        select(Event.title_id, Event.occurred_at, Event.data)
        .where(
            Event.event_type == TITLE_AVAILABLE,
            Event.title_id.in_(title_ids),
            Event.occurred_at >= since,
        )
        .order_by(Event.occurred_at, Event.id)
    )
    for title_id, occurred_at, data in rows.all():
        if title_id is not None:
            result[title_id].append(_arrival(data or {}, occurred_at))
    return result


async def request_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> Requests:
    """The requests made in the last ``SPANS[period]`` days, weeks or months up to ``now``."""
    counted = span(period, zone, now)
    start = counted.start.astimezone(UTC)
    end = counted.end.astimezone(UTC)
    rows = (
        await session.execute(
            select(TitleRequest, Title)
            .join(Title, Title.id == TitleRequest.title_id)
            .where(TitleRequest.requested_at >= start, TitleRequest.requested_at < end)
            .order_by(TitleRequest.requested_at, TitleRequest.id)
        )
    ).all()
    arrivals = await _arrivals(session, {title.id for _, title in rows}, start)
    names = await people_names(session)

    available = pending = underway = declined = 0
    durations: list[int] = []
    slowest: Slowest | None = None
    spread = [0] * (len(BANDS) + 1)
    per_person: dict[str | None, _Count] = {}
    for request, title in rows:
        who = names.requester(request.requested_by_id, request.requested_by_name)
        person = per_person.setdefault(who, _Count())
        person.requests += 1
        if request.status == "declined":
            declined += 1
            person.declined += 1
            continue
        arrived = _arrived(request, title.kind, arrivals.get(title.id, ()))
        seerr_says = request.status == "completed" or request.media_status == "available"
        if arrived is None and not seerr_says:
            if request.status == "pending":
                pending += 1
            else:
                underway += 1
            continue
        available += 1
        person.available += 1
        if arrived is None:
            continue
        seconds = max(0, int((arrived - request.requested_at).total_seconds()))
        durations.append(seconds)
        person.durations.append(seconds)
        spread[_band(seconds)] += 1
        if slowest is None or seconds > slowest.seconds:
            slowest = Slowest(title_id=title.id, name=display_name(title), seconds=seconds)

    people = [
        Person(
            name=name,
            requests=count.requests,
            available=count.available,
            declined=count.declined,
            median_seconds=_median(count.durations),
        )
        for name, count in per_person.items()
    ]
    people.sort(key=lambda person: (-person.requests, person.name is None, person.name or ""))
    since = await session.scalar(
        select(func.min(Event.occurred_at)).where(Event.event_type == TITLE_AVAILABLE)
    )
    return Requests(
        period=period,
        start=counted.start,
        end=counted.end,
        requests=len(rows),
        available=available,
        pending=pending,
        underway=underway,
        declined=declined,
        measured=len(durations),
        median_seconds=_median(durations),
        slowest=slowest,
        spread=spread,
        people=people,
        since=since,
    )
