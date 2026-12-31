"""Per person: how long and how much they watched, whether Jellyfin had to convert it for
them, and how much room what they asked for takes. See ``docs/statistik.md``.

A person is what FP-22 says (``core/people``): the Jellyfin account they watch with and the
Seerr account they ask with. An account that belongs to nobody stands under its own name.

Watched time is what the sessions saw run (``playbacks.watched_seconds``). For playbacks they
did not see twice it is the time from start to stop, at most the length of the film. A playback
known only from what Jellyfin keeps per account has no start and counts no time.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.people.names import people_names
from filmarr.core.playback.queries import account_names
from filmarr.core.playback.unwatched import UnwatchedQuery, find_unwatched
from filmarr.core.stats.periods import Period, span
from filmarr.db.models.playback import Playback, PlaybackEnd
from filmarr.db.models.titles import TitleRequest

_EVERYTHING = 1_000_000
_CONVERTED = {"DirectStream": "audio", "Transcode": "video"}
"""What Jellyfin converts, by playback method; everything else is sent as it is (a remux only
changes the container)."""


@dataclass
class Methods:
    """Watched seconds of playbacks whose method is known."""

    direct: int = 0
    audio: int = 0
    """Only the sound is converted."""
    video: int = 0
    """The picture is converted: the part that costs the server."""

    def add(self, method: str, seconds: int) -> None:
        match _CONVERTED.get(method, "direct"):
            case "audio":
                self.audio += seconds
            case "video":
                self.video += seconds
            case _:
                self.direct += seconds


@dataclass
class Viewer:
    name: str | None
    movie_seconds: int = 0
    episode_seconds: int = 0
    plays: int = 0
    last_at: datetime | None = None
    bytes: int = 0
    remote_bytes: int = 0
    methods: Methods = field(default_factory=Methods)
    reasons: Counter[str] = field(default_factory=Counter)

    @property
    def seconds(self) -> int:
        return self.movie_seconds + self.episode_seconds


@dataclass
class Device:
    name: str | None
    device: str | None
    client: str | None
    methods: Methods = field(default_factory=Methods)
    reasons: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True)
class Room:
    """What the titles a person asked for take."""

    name: str | None
    titles: int
    size_bytes: int
    unwatched_titles: int
    """Of those, never watched by anybody."""
    unwatched_bytes: int


@dataclass(frozen=True)
class PeopleNumbers:
    period: Period
    start: datetime
    end: datetime
    viewers: list[Viewer]
    """Longest watching first."""
    devices: list[Device]
    """Those the server converted for, the most converted picture first."""
    methods: Methods
    reasons: Counter[str]
    bytes: int
    remote_bytes: int
    measured_since: datetime | None
    """Sent data and how it was sent are known from here."""
    room: list[Room]
    """Most room first; not bound to the span."""


def watched_seconds(row: Playback) -> int:
    if row.watched_seconds is not None:
        return row.watched_seconds
    if row.end not in (PlaybackEnd.STOPPED, PlaybackEnd.GONE) or row.ended_at is None:
        return 0
    seconds = max(0, int((row.ended_at - row.started_at).total_seconds()))
    return min(seconds, row.runtime_seconds) if row.runtime_seconds else seconds


async def people_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> PeopleNumbers:
    counted = span(period, zone, now)
    names = await people_names(session)
    accounts = await account_names(session)

    viewers: dict[str | None, Viewer] = {}
    devices: dict[tuple[str | None, str | None, str | None], Device] = {}
    methods = Methods()
    reasons: Counter[str] = Counter()
    rows = await session.scalars(
        select(Playback)
        .where(
            Playback.started_at >= counted.start.astimezone(UTC),
            Playback.started_at < counted.end.astimezone(UTC),
            Playback.item_kind.in_(("movie", "episode")),
        )
        .order_by(Playback.started_at, Playback.id)
    )
    for row in rows:
        who = names.jellyfin.get(row.user_id) or accounts.get(row.user_id) or row.user_name
        viewer = viewers.setdefault(who, Viewer(name=who))
        seconds = watched_seconds(row)
        viewer.plays += 1
        if row.item_kind == "movie":
            viewer.movie_seconds += seconds
        else:
            viewer.episode_seconds += seconds
        if viewer.last_at is None or row.last_seen_at > viewer.last_at:
            viewer.last_at = row.last_seen_at
        if row.sent_bytes:
            viewer.bytes += row.sent_bytes
            if row.remote:
                viewer.remote_bytes += row.sent_bytes
        if row.method is None or not seconds:
            continue
        key = (who, row.device, row.client)
        device = devices.setdefault(key, Device(name=who, device=row.device, client=row.client))
        for target in (methods, viewer.methods, device.methods):
            target.add(row.method, seconds)
        if row.method in _CONVERTED:
            for reason in row.transcode_reasons or ():
                for counter in (reasons, viewer.reasons, device.reasons):
                    counter[reason] += seconds

    measured_since = await session.scalar(
        select(Playback.started_at)
        .where(Playback.watched_seconds.is_not(None))
        .order_by(Playback.started_at)
        .limit(1)
    )
    converted = [d for d in devices.values() if d.methods.audio or d.methods.video]
    converted.sort(key=lambda d: (-d.methods.video, -d.methods.audio, d.device or ""))
    return PeopleNumbers(
        period=period,
        start=counted.start,
        end=counted.end,
        viewers=sorted(viewers.values(), key=lambda v: (-v.seconds, (v.name or "").casefold())),
        devices=converted,
        methods=methods,
        reasons=reasons,
        bytes=sum(v.bytes for v in viewers.values()),
        remote_bytes=sum(v.remote_bytes for v in viewers.values()),
        measured_since=measured_since,
        room=await _room(session),
    )


async def _room(session: AsyncSession) -> list[Room]:
    """What each person asked for in Seerr and is on the disk now. A title two people asked for
    counts for both; of a series only the seasons they asked for."""
    names = await people_names(session)
    wanted: dict[tuple[str | None, int], set[int] | None] = {}
    requests = await session.scalars(select(TitleRequest).where(TitleRequest.status != "declined"))
    for request in requests:
        who = names.requester(request.requested_by_id, request.requested_by_name)
        key = (who, request.title_id)
        seasons = set(request.seasons) or None
        if key not in wanted:
            wanted[key] = seasons
        elif (known := wanted[key]) is not None:
            wanted[key] = None if seasons is None else known | seasons

    on_disk = await find_unwatched(session, UnwatchedQuery(per_season=True, limit=_EVERYTHING))
    parts = defaultdict(list)
    for part in on_disk.items:
        parts[part.title.id].append(part)

    titles: Counter[str | None] = Counter()
    sizes: Counter[str | None] = Counter()
    unwatched_titles: Counter[str | None] = Counter()
    unwatched_sizes: Counter[str | None] = Counter()
    for (who, title_id), seasons in wanted.items():
        own = [
            part
            for part in parts.get(title_id, ())
            if seasons is None or part.season_number is None or part.season_number in seasons
        ]
        if not own:
            continue  # nothing of it is on the disk
        unwatched = [part for part in own if not part.watched and not part.unknown]
        titles[who] += 1
        sizes[who] += sum(part.size_bytes or 0 for part in own)
        if len(unwatched) == len(own):
            unwatched_titles[who] += 1
        unwatched_sizes[who] += sum(part.size_bytes or 0 for part in unwatched)
    return sorted(
        (
            Room(
                name=who,
                titles=titles[who],
                size_bytes=sizes[who],
                unwatched_titles=unwatched_titles[who],
                unwatched_bytes=unwatched_sizes[who],
            )
            for who in titles
        ),
        key=lambda room: (-room.size_bytes, (room.name or "").casefold()),
    )
