"""How much room converting has gained (``core/stats/savings.py``)."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import ConnectionDraft, create_connection
from filmarr.core.crypto import SecretCipher
from filmarr.core.stats.periods import Period
from filmarr.core.stats.savings import Savings, savings_numbers
from filmarr.db.models.titles import Title, TitleInstance, TitleKind
from filmarr.db.models.transcoding import TranscodeExclusion, TranscodeItem, TranscodeState
from filmarr.integrations.base import ServiceKind

GB = 1024**3
BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
"""A Thursday."""


def _at(day: int, hour: int = 12, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


class Library:
    """The connections and one row per file, as the converting leaves them."""

    def __init__(self) -> None:
        self.connections: dict[TitleKind, int] = {}
        self.files = 0

    async def connect(self, session: AsyncSession, tmp_path: Path) -> None:
        cipher = SecretCipher.load_or_create(tmp_path / "secret.key")
        for kind, service in (
            (TitleKind.MOVIE, ServiceKind.RADARR),
            (TitleKind.SERIES, ServiceKind.SONARR),
        ):
            row = await create_connection(
                session,
                cipher,
                ConnectionDraft(
                    kind=service, base_url=f"http://{service.value}", api_key=SecretStr("k" * 20)
                ),
            )
            await session.flush()
            self.connections[kind] = row.id

    def add(
        self,
        session: AsyncSession,
        name: str,
        size: int,
        after: int | None = None,
        *,
        kind: TitleKind = TitleKind.MOVIE,
        state: TranscodeState = TranscodeState.DONE,
        finished: datetime | None = None,
        **values: Any,
    ) -> None:
        self.files += 1
        session.add(
            TranscodeItem(
                connection_id=self.connections[kind],
                kind=kind,
                service_id=values.pop("service_id", self.files),
                file_id=self.files,
                name=name,
                path=f"/data/{name}/{self.files}.mkv",
                size_bytes=size * GB,
                size_after=None if after is None else after * GB,
                state=state,
                finished_at=finished,
                before={},
                **values,
            )
        )


async def _numbers(session: AsyncSession, period: Period = Period.WEEKS) -> Savings:
    return await savings_numbers(session, period=period, zone=BERLIN, now=NOW)


async def test_films_and_episodes_add_up_per_week_with_what_was_saved_before(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    library = Library()
    async with session_factory() as session:
        await library.connect(session, tmp_path)
        library.add(session, "Nordlicht", 60, 8, finished=_at(15))
        library.add(session, "Der große Sprung", 40, 10, finished=_at(8))
        library.add(session, "Hafen", 6, 2, kind=TitleKind.SERIES, label="S01E02", finished=_at(9))
        # Sunday 23:30 UTC is Monday in Berlin: the week of 7 December.
        library.add(session, "Grenzland", 20, 5, finished=datetime(2026, 12, 6, 23, 30, tzinfo=UTC))
        # Older than the twelve weeks: not in a bucket, but in "saved before".
        library.add(session, "Alt", 30, 10, finished=_at(1, month=9))
        # Not finished, or finished without a result: nothing saved.
        library.add(session, "Offen", 50, state=TranscodeState.WAITING)
        library.add(session, "Gelassen", 50, 60, state=TranscodeState.SKIPPED, finished=_at(15))
        await session.commit()

        numbers = await _numbers(session)

    assert (numbers.films.files, numbers.films.before_bytes, numbers.films.after_bytes) == (
        4,
        150 * GB,
        33 * GB,
    )
    assert (numbers.episodes.files, numbers.episodes.saved_bytes) == (1, 4 * GB)
    weeks = {
        bucket.start: (bucket.files, bucket.films, bucket.episodes) for bucket in numbers.buckets
    }
    assert len(numbers.buckets) == 12
    assert weeks[date(2026, 12, 14)] == (1, 52 * GB, 0)
    assert weeks[date(2026, 12, 7)] == (3, 45 * GB, 4 * GB)
    assert weeks[date(2026, 11, 30)] == (0, 0, 0)
    assert (numbers.earlier_films, numbers.earlier_episodes) == (20 * GB, 0)
    assert [(entry.name, entry.saved_bytes) for entry in numbers.largest] == [
        ("Nordlicht", 52 * GB),
        ("Der große Sprung", 30 * GB),
        ("Alt", 20 * GB),
        ("Grenzland", 15 * GB),
        ("Hafen", 4 * GB),
    ]
    assert numbers.since == _at(1, month=9)


async def test_time_speed_and_encoder_count_only_where_they_are_known(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    library = Library()
    start = _at(15, 2)
    async with session_factory() as session:
        await library.connect(session, tmp_path)
        # Held for two hours after it was converted: the wait does not count.
        library.add(
            session,
            "Nordlicht",
            60,
            8,
            finished=_at(15),
            queued_at=start,
            converted_at=start + timedelta(minutes=40),
            replaced_at=start + timedelta(minutes=160),
            duration_seconds=9600.0,
            encoder="h264_qsv",
        )
        # From before the time of the conversion was kept: until it was taken over.
        library.add(
            session,
            "Grenzland",
            20,
            5,
            finished=_at(15),
            queued_at=start,
            replaced_at=start + timedelta(minutes=20),
            encoder="libx264",
        )
        library.add(session, "Ohne", 10, 4, finished=_at(15))
        await session.commit()

        numbers = await _numbers(session)

    assert (numbers.films.seconds, numbers.films.timed) == (60 * 60.0, 2)
    # 160 minutes of film in 40 minutes: four times as fast as playing it.
    assert numbers.speed == 4.0
    assert (numbers.gpu_files, numbers.cpu_files) == (1, 1)


async def test_what_the_open_files_may_still_gain_is_told_from_three_files_on(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    library = Library()
    async with session_factory() as session:
        await library.connect(session, tmp_path)
        library.add(session, "Offen", 40, state=TranscodeState.WAITING)
        library.add(session, "Seedet", 20, state=TranscodeState.SEEDING)
        library.add(session, "Nie", 90, state=TranscodeState.WAITING, service_id=99)
        title = Title(kind=TitleKind.MOVIE, tmdb_id=1, name="Nie")
        session.add(title)
        await session.flush()
        session.add(
            TitleInstance(
                title_id=title.id,
                connection_id=library.connections[TitleKind.MOVIE],
                service_id=99,
            )
        )
        session.add(TranscodeExclusion(title_id=title.id, created_at=NOW))
        library.add(session, "Eins", 30, 10, finished=_at(15))
        library.add(session, "Zwei", 30, 10, finished=_at(15))
        await session.commit()

        two = await _numbers(session)
        library.add(session, "Drei", 30, 10, finished=_at(15))
        await session.commit()
        three = await _numbers(session)

    assert (two.open_files, two.open_bytes, two.expected_bytes) == (2, 60 * GB, None)
    # Two thirds of the size went so far.
    assert (three.open_files, three.expected_bytes) == (2, 40 * GB)


async def test_nothing_converted_yet(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        numbers = await _numbers(session, Period.DAYS)

    assert (numbers.films.files, numbers.episodes.files, numbers.since) == (0, 0, None)
    assert numbers.speed is None
    assert (numbers.largest, numbers.expected_bytes) == ([], None)
    assert len(numbers.buckets) == 30
