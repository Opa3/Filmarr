"""Who watches what in the demo world (FP-25).

Four accounts of Jellyfin and a few weeks of evenings in front of the TV, fixed relative to the
moment the world began, so the pages "Wiedergaben" and "Nicht mehr angeschaut" have something
to show:

- Alex works his way through "Dark" (season 1 five to six weeks ago, season 2 three weeks ago,
  season 3 now): episode 5 of season 3 runs on the TV in the living room when the world begins
  and ends after 50 minutes. He saw "Blade Runner 2049" five months ago and "Arrival" three.
- Anna watched season 1 of "Severance" a month ago and season 2 last week; episode 4 runs on her
  iPad when the world begins (it ends after 45 minutes). She saw "Slow Horses" season 1 in the
  summer and stopped "Inception" after half an hour two weeks ago.
- Ben saw "Inception" twelve days ago and the first three episodes of "Babylon Berlin" in the
  autumn.
- "Kinder" has never watched anything. Nobody has seen "Shōgun".

Jellyfin's activity log keeps 30 days (its default); everything older is only in what the
accounts last played. ``watching_users``, ``watching_sessions``, ``watched_states`` and
``activity_lines`` answer as Jellyfin would.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from filmarr.integrations.mediaserver.base import (
    ActivityEntry,
    ActivityKind,
    MediaItem,
    MediaUser,
    PlaybackSession,
    PlayMethod,
    WatchState,
)

from .asked import jellyfin_id

ACTIVITY_KEPT = timedelta(days=30)


@dataclass(frozen=True)
class DemoAccount:
    key: str
    name: str
    is_admin: bool = False

    @property
    def id(self) -> str:
        return jellyfin_id(f"user:{self.key}")


ALEX = DemoAccount("alex", "Alex", is_admin=True)
ANNA = DemoAccount("anna", "Anna")
BEN = DemoAccount("ben", "Ben")
KIDS = DemoAccount("kinder", "Kinder")
ACCOUNTS = (ALEX, ANNA, BEN, KIDS)

DEVICES = {
    "tv": ("Wohnzimmer TV", "Jellyfin Android TV", PlayMethod.DIRECT_PLAY),
    "ipad": ("iPad Anna", "Jellyfin iOS", PlayMethod.TRANSCODE),
    "phone": ("Pixel 8", "Jellyfin Android", PlayMethod.DIRECT_STREAM),
    "browser": ("Firefox", "Jellyfin Web", PlayMethod.REMUX),
}

DARK, SEVERANCE, SLOW_HORSES, BABYLON_BERLIN = 334824, 371980, 360990, 328634
ARRIVAL, BLADE_RUNNER, INCEPTION = 329865, 335984, 27205


def episode_id(tvdb_id: int, season: int, episode: int) -> str:
    return jellyfin_id(f"episode:{tvdb_id}:{season}:{episode}")


def movie_id(tmdb_id: int) -> str:
    return jellyfin_id(f"movie:{tmdb_id}")


@dataclass(frozen=True)
class DemoPlay:
    account: DemoAccount
    item_id: str
    start: timedelta
    """From the beginning of the world; negative is before."""
    watched: timedelta
    runtime: timedelta
    device: str

    @property
    def completed(self) -> bool:
        return self.watched >= self.runtime * 0.9


def _evening(days_ago: float, minute: int = 0) -> timedelta:
    """Around 20:30 on a day before the world began (counted from its beginning)."""
    return -timedelta(days=days_ago) + timedelta(minutes=minute)


def _plays() -> list[DemoPlay]:
    plays: list[DemoPlay] = []
    hour = timedelta(minutes=55)

    def series(
        account: DemoAccount,
        tvdb_id: int,
        season: int,
        episodes: range,
        first_day: float,
        device: str,
        *,
        per_evening: int = 2,
        runtime: timedelta = hour,
    ) -> None:
        for index, number in enumerate(episodes):
            day = first_day - index // per_evening
            minute = (index % per_evening) * 60
            plays.append(
                DemoPlay(
                    account,
                    episode_id(tvdb_id, season, number),
                    _evening(day, minute),
                    runtime,
                    runtime,
                    device,
                )
            )

    series(ALEX, DARK, 1, range(1, 11), 40, "tv")
    series(ALEX, DARK, 2, range(1, 9), 22, "tv")
    series(ALEX, DARK, 3, range(1, 5), 3, "tv")
    series(ANNA, SEVERANCE, 1, range(1, 10), 33, "ipad", runtime=timedelta(minutes=50))
    series(ANNA, SEVERANCE, 2, range(1, 4), 7, "ipad", per_evening=1, runtime=timedelta(minutes=50))
    series(
        ANNA, SLOW_HORSES, 1, range(1, 7), 160, "tv", per_evening=3, runtime=timedelta(minutes=45)
    )
    series(
        BEN,
        BABYLON_BERLIN,
        1,
        range(1, 4),
        70,
        "phone",
        per_evening=3,
        runtime=timedelta(minutes=45),
    )
    film = timedelta(minutes=148)
    plays += [
        DemoPlay(
            ALEX,
            movie_id(BLADE_RUNNER),
            _evening(150),
            timedelta(minutes=164),
            timedelta(minutes=164),
            "tv",
        ),
        DemoPlay(
            ALEX,
            movie_id(ARRIVAL),
            _evening(92),
            timedelta(minutes=116),
            timedelta(minutes=116),
            "browser",
        ),
        DemoPlay(ANNA, movie_id(INCEPTION), _evening(14), timedelta(minutes=31), film, "ipad"),
        DemoPlay(BEN, movie_id(INCEPTION), _evening(12, 15), film, film, "phone"),
        DemoPlay(
            ALEX,
            jellyfin_id("home:sommerfest"),
            _evening(200),
            timedelta(minutes=20),
            timedelta(minutes=20),
            "browser",
        ),
        # Running when the world begins.
        DemoPlay(
            ALEX,
            episode_id(DARK, 3, 5),
            -timedelta(minutes=10),
            hour + timedelta(minutes=5),
            hour + timedelta(minutes=5),
            "tv",
        ),
        DemoPlay(
            ANNA,
            episode_id(SEVERANCE, 2, 4),
            -timedelta(minutes=5),
            timedelta(minutes=50),
            timedelta(minutes=50),
            "ipad",
        ),
    ]
    return sorted(plays, key=lambda play: play.start)


PLAYS = _plays()


class Watching:
    """The playbacks of the demo world as Jellyfin answers about them."""

    def __init__(self, start: datetime, now: datetime, items: list[MediaItem]) -> None:
        self.start = start
        self.now = now
        runtimes = {play.item_id: play.runtime for play in PLAYS}
        self.items = {
            item.id: (
                item.model_copy(update={"runtime": runtimes[item.id]})
                if item.runtime is None and item.id in runtimes
                else item
            )
            for item in items
        }
        """The entries of Jellyfin; those someone played with their runtime."""

    def _begin(self, play: DemoPlay) -> datetime:
        return self.start + play.start

    def _end(self, play: DemoPlay) -> datetime:
        return self._begin(play) + play.watched

    def _seen(self) -> list[DemoPlay]:
        """Plays that have begun, of entries that are in Jellyfin."""
        return [
            play for play in PLAYS if self._begin(play) <= self.now and play.item_id in self.items
        ]

    def users(self) -> list[MediaUser]:
        return [
            MediaUser(id=account.id, name=account.name, is_admin=account.is_admin)
            for account in ACCOUNTS
        ]

    def sessions(self) -> list[PlaybackSession]:
        found: list[PlaybackSession] = []
        for play in self._seen():
            if self._end(play) <= self.now:
                continue
            position = self.now - self._begin(play)
            device, client, method = DEVICES[play.device]
            found.append(
                PlaybackSession(
                    id=jellyfin_id(f"session:{play.account.key}:{play.device}"),
                    user_id=play.account.id,
                    user_name=play.account.name,
                    item=self.items[play.item_id].model_copy(update={"runtime": play.runtime}),
                    device=device,
                    client=client,
                    position=position,
                    progress=min(position / play.runtime, 1.0),
                    method=method,
                    last_activity_at=self.now,
                )
            )
        return found

    def states(self, user_id: str) -> list[WatchState]:
        """What an account last played of each entry, last played first."""
        last: dict[str, DemoPlay] = {}
        counts: dict[str, int] = {}
        for play in self._seen():
            if play.account.id != user_id:
                continue
            last[play.item_id] = play
            counts[play.item_id] = counts.get(play.item_id, 0) + 1
        states: list[WatchState] = []
        for item_id, play in last.items():
            finished = self._end(play) <= self.now and play.completed
            position = min(self.now, self._end(play)) - self._begin(play)
            states.append(
                WatchState(
                    user_id=user_id,
                    item=self.items[item_id],
                    played=finished,
                    play_count=counts[item_id],
                    last_played_at=self._begin(play),
                    position=None if finished else position,
                )
            )
        return sorted(states, key=lambda state: state.last_played_at or self.start, reverse=True)

    def activity(self, since: datetime) -> list[ActivityEntry]:
        """The activity log from ``since`` on, newest first. It keeps 30 days."""
        kept = max(since, self.now - ACTIVITY_KEPT)
        lines: list[tuple[datetime, ActivityKind, DemoPlay]] = []
        for play in self._seen():
            lines.append((self._begin(play), ActivityKind.PLAYBACK_START, play))
            if self._end(play) <= self.now:
                lines.append((self._end(play), ActivityKind.PLAYBACK_STOP, play))
        lines.sort(key=lambda line: line[0])
        entries: list[ActivityEntry] = []
        for number, (at, kind, play) in enumerate(lines, start=1):
            if at < kept:
                continue
            device = DEVICES[play.device][0]
            name = self.items[play.item_id].name
            verb = "gestartet" if kind is ActivityKind.PLAYBACK_START else "beendet"
            entries.append(
                ActivityEntry(
                    id=number,
                    kind=kind,
                    type=kind.value,
                    at=at,
                    user_id=play.account.id,
                    item_id=play.item_id,
                    text=f"{play.account.name} hat die Wiedergabe von {name} auf {device} {verb}",
                )
            )
        return list(reversed(entries))
