"""How much the chat agent may take away in an hour.

The yes of a person is only asked for in the agent's instructions. Should a text from outside
talk it into removing or cancelling, it stays with a few, and the person sees it in time.
"""

from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta

_HOUR = timedelta(hours=1)


class Hourly:
    """``most`` times within an hour, for each ``who``. Kept in memory: a new start counts from
    zero, and the agent cannot restart Filmarr."""

    def __init__(self, most: int, clock: Callable[[], datetime]) -> None:
        self._most = most
        self._clock = clock
        self._taken: dict[str, deque[datetime]] = {}

    def take(self, who: str = "") -> bool:
        """Count one more, or say that the limit is reached."""
        now = self._clock()
        taken = self._taken.setdefault(who, deque(maxlen=self._most))
        if len(taken) == self._most and now - taken[0] < _HOUR:
            return False
        taken.append(now)
        return True
