"""The spans the statistics count in: 30 days, 12 weeks or 12 months, the current one included,
by the calendar of a time zone (the browser's)."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo


class Period(StrEnum):
    DAYS = "days"
    WEEKS = "weeks"
    MONTHS = "months"


SPANS = {Period.DAYS: 30, Period.WEEKS: 12, Period.MONTHS: 12}
"""How many days, weeks or months the numbers cover, the current one included."""


@dataclass(frozen=True)
class Span:
    period: Period
    zone: ZoneInfo
    starts: list[date]
    """First day of each day, week (Monday) or month, oldest first."""
    start: datetime
    """Midnight of the first day, in the zone."""
    end: datetime
    """Midnight after the last day, in the zone; not included."""

    def bucket_of(self, moment: datetime) -> date | None:
        """The bucket a moment falls into, ``None`` outside the span."""
        day = moment.astimezone(self.zone).date()
        if self.period is Period.DAYS:
            start = day
        elif self.period is Period.WEEKS:
            start = day - timedelta(days=day.weekday())
        else:
            start = day.replace(day=1)
        return start if self.starts[0] <= start <= self.starts[-1] else None


def _next(start: date, period: Period) -> date:
    if period is Period.DAYS:
        return start + timedelta(days=1)
    if period is Period.WEEKS:
        return start + timedelta(weeks=1)
    month = start.year * 12 + start.month
    return date(month // 12, month % 12 + 1, 1)


def _first(today: date, period: Period) -> date:
    count = SPANS[period]
    if period is Period.DAYS:
        return today - timedelta(days=count - 1)
    if period is Period.WEEKS:
        return today - timedelta(days=today.weekday(), weeks=count - 1)
    month = today.year * 12 + today.month - 1 - (count - 1)
    return date(month // 12, month % 12 + 1, 1)


def _starts(first: date, period: Period) -> Iterator[date]:
    start = first
    for _ in range(SPANS[period]):
        yield start
        start = _next(start, period)


def span(period: Period, zone: ZoneInfo, now: datetime) -> Span:
    """The last ``SPANS[period]`` days, weeks or months up to ``now``."""
    starts = list(_starts(_first(now.astimezone(zone).date(), period), period))
    return Span(
        period=period,
        zone=zone,
        starts=starts,
        start=datetime.combine(starts[0], time(), tzinfo=zone),
        end=datetime.combine(_next(starts[-1], period), time(), tzinfo=zone),
    )
