"""The weekly summary over the channels of the admins (``docs/benachrichtigungen.md``,
section "Wochenübersicht"; ``core/notifications/summary.py``)."""

import re
from enum import StrEnum
from typing import Annotated, ClassVar

from pydantic import AfterValidator

from filmarr.core.settings.base import SettingsSection


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"

    @property
    def number(self) -> int:
        """As ``date.weekday()`` counts: Monday is 0."""
        return list(Weekday).index(self)


_TIME_OF_DAY = re.compile(r"(\d{1,2})[:.](\d{2})")


def time_of_day(value: str) -> tuple[int, int]:
    """Hour and minute of a time like ``08:00``. Raises ``ValueError`` for anything else."""
    match = _TIME_OF_DAY.fullmatch(value.strip())
    if match is None or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError("must be a time of day like 08:00")
    return int(match[1]), int(match[2])


def _time_of_day(value: str) -> str:
    hour, minute = time_of_day(value)
    return f"{hour:02d}:{minute:02d}"


TimeOfDay = Annotated[str, AfterValidator(_time_of_day)]
"""A time of day as ``HH:MM``, in the time zone of the server (``TZ``)."""


class SummarySettings(SettingsSection):
    """Once a week one message: what arrived in Jellyfin, what hangs, what waits for a
    decision. It goes over every channel of the admins that is on and has the group
    "Wochenübersicht" in its rules."""

    section: ClassVar[str] = "summary"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    day: Weekday = Weekday.MONDAY
    time: TimeOfDay = "08:00"
    """In the time zone of the server (``TZ``)."""
