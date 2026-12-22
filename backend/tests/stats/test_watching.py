"""Most watched and never watched (``core/stats/watching.py``)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.stats.periods import Period
from filmarr.core.stats.watching import watching_numbers
from filmarr.db.models.connections import Connection
from filmarr.db.models.playback import Playback
from filmarr.db.models.titles import LibraryItem, Title, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind
from tests.playback.support import demo_watch

BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
DAY = timedelta(days=1)


async def test_the_demo_world_most_and_never_watched(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    demo = await demo_watch(session_factory, tmp_path)
    await demo.watcher.tick()
    now = demo.clock()

    async with session_factory() as session:
        weeks = await watching_numbers(session, period=Period.WEEKS, zone=BERLIN, now=now)
        months = await watching_numbers(session, period=Period.MONTHS, zone=BERLIN, now=now)

    assert weeks.series[0].name == "Dark"
    assert weeks.series[0].plays >= 23
    assert weeks.series[0].people == 1
    inception = next(entry for entry in weeks.movies if entry.name == "Inception")
    assert inception.people == 2, "Anna and Ben"
    assert "Blade Runner 2049" not in {entry.name for entry in weeks.movies}
    assert "Blade Runner 2049" in {entry.name for entry in months.movies}
    assert weeks.accounts == 3, "Kinder never watched anything"
    assert weeks.episode_plays > weeks.movie_plays > 0
    assert weeks.since is not None
    # Not bound to the span.
    assert "Shōgun" in {entry.name for entry in weeks.never_longest}
    assert "Dark" not in {entry.name for entry in weeks.never_longest}
    assert weeks.never == months.never
    assert weeks.never[TitleKind.SERIES] >= 1
    for kind in TitleKind:
        assert weeks.in_library[kind] > weeks.never[kind]


async def test_counting_rules(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        jellyfin = Connection(
            kind=ServiceKind.JELLYFIN, name="J", base_url="http://j", webhook_secret="unused"
        )
        session.add(jellyfin)
        film = Title(kind=TitleKind.MOVIE, name="Heat", status=TitleStatus.AVAILABLE)
        old = Title(kind=TitleKind.MOVIE, name="Alien", status=TitleStatus.AVAILABLE)
        new = Title(kind=TitleKind.SERIES, name="Dark", status=TitleStatus.AVAILABLE)
        gone = Title(kind=TitleKind.MOVIE, name="Cars", status=TitleStatus.REMOVED)
        session.add_all([film, old, new, gone])
        await session.flush()
        for number, (title, added) in enumerate(
            [
                (film, NOW - 50 * DAY),
                (old, NOW - 400 * DAY),
                (new, None),
                (gone, NOW - 900 * DAY),
            ]
        ):
            session.add(
                LibraryItem(
                    title_id=title.id,
                    connection_id=jellyfin.id,
                    item_id=f"item-{number}",
                    kind=title.kind,
                    name=title.name,
                    added_at=added,
                    first_seen_at=NOW - 30 * DAY,
                )
            )

        def played(user: str, at: datetime, *, completed: bool | None, kind: str = "movie") -> None:
            session.add(
                Playback(
                    connection_id=jellyfin.id,
                    title_id=film.id if kind == "movie" else None,
                    user_id=user,
                    item_id="heat",
                    item_kind=kind,
                    started_at=at,
                    ended_at=at + timedelta(hours=2),
                    last_seen_at=at + timedelta(hours=2),
                    completed=completed,
                )
            )

        played("a", NOW - 2 * DAY, completed=True)
        played("a", NOW - DAY, completed=False)
        played("b", NOW - DAY, completed=None)
        played("c", NOW - DAY, completed=True, kind="other")
        played("d", NOW - 40 * DAY, completed=True)
        await session.commit()

        numbers = await watching_numbers(session, period=Period.DAYS, zone=BERLIN, now=NOW)

    assert (numbers.movie_plays, numbers.episode_plays) == (3, 0)
    assert numbers.accounts == 2
    assert numbers.completed == 1
    assert [(entry.name, entry.plays, entry.people) for entry in numbers.movies] == [("Heat", 3, 2)]
    assert numbers.series == []
    assert numbers.in_library == {TitleKind.MOVIE: 2, TitleKind.SERIES: 1}
    assert numbers.never == {TitleKind.MOVIE: 1, TitleKind.SERIES: 1}
    assert [(entry.name, entry.there_since) for entry in numbers.never_longest] == [
        ("Alien", NOW - 400 * DAY),
        ("Dark", NOW - 30 * DAY),
    ]
    assert numbers.since == NOW - 40 * DAY
