"""Matching: one title, whichever service names it and by whichever ID."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.events import record
from filmarr.core.titles.index import TitleFacts, TitleIndex, sort_name
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.events import Event
from filmarr.db.models.titles import LibraryItem, Title, TitleKind
from filmarr.integrations.base import ServiceKind
from tests.sync.support import START


async def _connection(session: AsyncSession) -> int:
    connection = Connection(
        kind=ServiceKind.JELLYFIN,
        name="Jellyfin",
        base_url="http://jellyfin.test",
        public_url="",
        username="",
        options={},
        enabled=True,
        webhook_secret="x",
        state=ConnectionState.UNKNOWN,
        failures=0,
    )
    session.add(connection)
    await session.flush()
    return connection.id


def test_lists_sort_without_the_article() -> None:
    assert sort_name("The Batman") == "batman"
    assert sort_name("Das Boot") == "boot"
    assert sort_name("Theater") == "theater"
    assert sort_name("  Arrival ") == "arrival"


async def test_a_title_is_found_by_any_of_its_ids(session: AsyncSession) -> None:
    index = await TitleIndex.load(session)
    dune = await index.resolve(
        TitleFacts(TitleKind.MOVIE, tmdb_id=693134, imdb_id="tt15239678", name="Dune: Part Two")
    )

    assert await index.resolve(TitleFacts(TitleKind.MOVIE, imdb_id="tt15239678")) is dune
    assert await index.resolve(TitleFacts(TitleKind.MOVIE, tmdb_id=693134)) is dune
    # The same number names another title for series.
    series = await index.resolve(TitleFacts(TitleKind.SERIES, tmdb_id=693134))
    assert series is not None and series is not dune
    assert index.created == [dune, series]


async def test_without_an_id_nothing_is_matched_or_created(session: AsyncSession) -> None:
    index = await TitleIndex.load(session)

    assert await index.resolve(TitleFacts(TitleKind.MOVIE, name="Sommerfest 2019")) is None
    assert await session.scalar(select(func.count()).select_from(Title)) == 0


async def test_only_radarr_and_sonarr_rename_a_title(session: AsyncSession) -> None:
    index = await TitleIndex.load(session)
    title = await index.resolve(TitleFacts(TitleKind.MOVIE, tmdb_id=1, name="Anatomie d'une chute"))
    assert title is not None

    await index.resolve(TitleFacts(TitleKind.MOVIE, tmdb_id=1, name="Anatomy", year=2023))
    assert (title.name, title.year) == ("Anatomie d'une chute", 2023)

    await index.resolve(
        TitleFacts(TitleKind.MOVIE, tmdb_id=1, name="Anatomy of a Fall"), authoritative=True
    )
    assert (title.name, title.sort_name) == ("Anatomy of a Fall", "anatomy of a fall")


async def test_two_titles_that_are_one_are_merged(session: AsyncSession) -> None:
    connection_id = await _connection(session)
    index = await TitleIndex.load(session)
    from_sonarr = await index.resolve(
        TitleFacts(TitleKind.SERIES, tvdb_id=328634, name="Babylon Berlin", year=2017)
    )
    from_jellyfin = await index.resolve(TitleFacts(TitleKind.SERIES, tmdb_id=70522))
    assert from_sonarr is not None and from_jellyfin is not None
    session.add(
        LibraryItem(
            connection_id=connection_id,
            item_id="abc",
            kind=TitleKind.SERIES,
            name="Babylon Berlin",
            title_id=from_jellyfin.id,
            first_seen_at=START,
            synced_at=START,
            episode_count=16,
            seasons={"1": 8, "2": 8},
        )
    )
    record(session, "title.available", "in Jellyfin", title_id=from_jellyfin.id)
    await session.flush()
    jellyfin_id = from_jellyfin.id

    # Seerr's request names both IDs.
    merged = await index.resolve(TitleFacts(TitleKind.SERIES, tmdb_id=70522, tvdb_id=328634))

    assert merged is from_jellyfin  # found by TMDB first
    assert (merged.tmdb_id, merged.tvdb_id, merged.name, merged.year) == (
        70522,
        328634,
        "Babylon Berlin",
        2017,
    )
    await session.commit()
    assert await session.scalar(select(func.count()).select_from(Title)) == 1
    item = (await session.scalars(select(LibraryItem))).one()
    assert item.title_id == jellyfin_id
    event = (
        await session.scalars(select(Event).where(Event.event_type == "title.available"))
    ).one()
    assert event.title_id == jellyfin_id
    # The index forgot the merged title: its TVDB ID now leads to the one that is left.
    assert await index.resolve(TitleFacts(TitleKind.SERIES, tvdb_id=328634)) is merged
