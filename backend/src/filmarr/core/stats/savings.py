"""How much room converting with Tdarr has gained (docs/verkleinern.md): films and episodes,
week by week, the biggest ones, and what the files that are still open may gain.

It counts the finished rows of ``transcode_items``. Those stay when a file is deleted or
upgraded later, so what was gained once stays counted; only removing the Radarr or Sonarr
connection removes them.
"""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.stats.periods import Period, span
from filmarr.core.transcoding import queries
from filmarr.db.models.titles import TitleKind
from filmarr.db.models.transcoding import TranscodeItem, TranscodeState

LARGEST = 5
SAMPLE = 3
"""Converted files it takes before the gain of the open ones is estimated."""
GPU_ENCODERS = ("_qsv", "_vaapi", "_nvenc")


@dataclass
class Tally:
    files: int = 0
    before_bytes: int = 0
    after_bytes: int = 0
    seconds: float = 0.0
    """Converting time of the files it is known for (``timed`` of them)."""
    timed: int = 0

    @property
    def saved_bytes(self) -> int:
        return self.before_bytes - self.after_bytes


@dataclass
class Bucket:
    """One day, week (Monday to Sunday) or month."""

    start: date
    files: int = 0
    films: int = 0
    """Bytes saved on films finished in it."""
    episodes: int = 0


@dataclass(frozen=True)
class Largest:
    title_id: int | None
    kind: TitleKind
    name: str
    label: str
    before_bytes: int
    after_bytes: int

    @property
    def saved_bytes(self) -> int:
        return self.before_bytes - self.after_bytes


@dataclass(frozen=True)
class Savings:
    period: Period
    buckets: list[Bucket]
    films: Tally
    episodes: Tally
    earlier_films: int
    """Bytes saved on films finished before the first bucket, for a running total."""
    earlier_episodes: int
    speed: float | None
    """Playing time over converting time: 4 means four times as fast as watching it."""
    gpu_files: int
    cpu_files: int
    largest: list[Largest]
    open_files: int
    open_bytes: int
    expected_bytes: int | None
    """What the open files may gain if they shrink like the converted ones did."""
    since: datetime | None
    """When the first counted file was finished."""


def _seconds(queued: datetime | None, end: datetime | None) -> float | None:
    if queued is None or end is None or end <= queued:
        return None
    return (end - queued).total_seconds()


async def savings_numbers(
    session: AsyncSession, *, period: Period, zone: ZoneInfo, now: datetime
) -> Savings:
    counted = span(period, zone, now)
    buckets = {start: Bucket(start=start) for start in counted.starts}
    tallies = {TitleKind.MOVIE: Tally(), TitleKind.SERIES: Tally()}
    earlier = {TitleKind.MOVIE: 0, TitleKind.SERIES: 0}
    largest: list[Largest] = []
    playing = converting = 0.0
    gpu = cpu = 0
    since: datetime | None = None

    rows = await session.scalars(
        select(TranscodeItem).where(
            TranscodeItem.state == TranscodeState.DONE, TranscodeItem.size_after.is_not(None)
        )
    )
    for row in rows:
        after = row.size_after or 0
        saved = row.size_bytes - after
        tally = tallies[row.kind]
        tally.files += 1
        tally.before_bytes += row.size_bytes
        tally.after_bytes += after
        largest.append(Largest(row.title_id, row.kind, row.name, row.label, row.size_bytes, after))
        # Rows from before ``converted_at``: until the new file was taken over.
        seconds = _seconds(row.queued_at, row.converted_at or row.replaced_at)
        if seconds is not None:
            tally.seconds += seconds
            tally.timed += 1
            if row.duration_seconds:
                playing += row.duration_seconds
                converting += seconds
        if row.encoder:
            if row.encoder.endswith(GPU_ENCODERS):
                gpu += 1
            else:
                cpu += 1
        if row.finished_at is None:
            continue
        since = min(since or row.finished_at, row.finished_at)
        if row.finished_at < counted.start:
            earlier[row.kind] += saved
            continue
        start = counted.bucket_of(row.finished_at)
        if start is None:
            continue
        bucket = buckets[start]
        bucket.files += 1
        if row.kind is TitleKind.MOVIE:
            bucket.films += saved
        else:
            bucket.episodes += saved

    films, episodes = tallies[TitleKind.MOVIE], tallies[TitleKind.SERIES]
    overview = await queries.overview(session)
    open_files = overview.counts[TranscodeState.WAITING] + overview.counts[TranscodeState.SEEDING]
    before = films.before_bytes + episodes.before_bytes
    expected = None
    if open_files and before and films.files + episodes.files >= SAMPLE:
        saved_share = (films.saved_bytes + episodes.saved_bytes) / before
        expected = round(overview.open_bytes * saved_share)
    largest.sort(key=lambda entry: (-entry.saved_bytes, entry.name, entry.label))
    return Savings(
        period=period,
        buckets=list(buckets.values()),
        films=films,
        episodes=episodes,
        earlier_films=earlier[TitleKind.MOVIE],
        earlier_episodes=earlier[TitleKind.SERIES],
        speed=round(playing / converting, 1) if converting else None,
        gpu_files=gpu,
        cpu_files=cpu,
        largest=largest[:LARGEST],
        open_files=open_files,
        open_bytes=overview.open_bytes,
        expected_bytes=expected,
        since=since,
    )
