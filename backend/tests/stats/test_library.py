"""Films and series as Radarr and Sonarr hold them (``core/stats/library.py``)."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.stats.library import Group, library_stock
from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import Title, TitleInstance, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind

GB = 1024**3


def _connection(kind: ServiceKind, name: str) -> Connection:
    return Connection(kind=kind, name=name, base_url=f"http://{name}", webhook_secret="unused")


async def _library(session: AsyncSession) -> None:
    radarr = _connection(ServiceKind.RADARR, "radarr")
    sonarr = _connection(ServiceKind.SONARR, "sonarr")
    session.add_all([radarr, sonarr])
    await session.flush()
    number = 0

    def title(kind: TitleKind, status: TitleStatus = TitleStatus.AVAILABLE) -> Title:
        nonlocal number
        number += 1
        row = Title(kind=kind, name=f"Title {number}", sort_name=f"title {number}", status=status)
        session.add(row)
        return row

    async def instance(row: Title, connection: Connection, **values: Any) -> None:
        await session.flush()
        session.add(
            TitleInstance(
                title_id=row.id,
                connection_id=connection.id,
                service_id=row.id,
                **values,
            )
        )

    await instance(
        title(TitleKind.MOVIE), radarr, has_file=True, quality="Bluray-1080p", size_bytes=10 * GB
    )
    await instance(
        title(TitleKind.MOVIE), radarr, has_file=True, quality="Bluray-2160p", size_bytes=50 * GB
    )
    await instance(
        title(TitleKind.MOVIE), radarr, has_file=True, quality="Bluray-1080p", size_bytes=12 * GB
    )
    await instance(
        title(TitleKind.MOVIE), radarr, has_file=True, quality="WEBDL-1080p", size_bytes=6 * GB
    )
    await instance(title(TitleKind.MOVIE, TitleStatus.WANTED), radarr, has_file=False)
    await instance(
        title(TitleKind.MOVIE, TitleStatus.REMOVED),
        radarr,
        has_file=True,
        quality="Bluray-1080p",
        size_bytes=9 * GB,
    )
    await instance(
        title(TitleKind.SERIES),
        sonarr,
        has_file=True,
        quality_profile="HD-1080p",
        size_bytes=30 * GB,
        episode_file_count=10,
    )
    await instance(
        title(TitleKind.SERIES),
        sonarr,
        has_file=True,
        quality_profile="Ultra-HD",
        size_bytes=80 * GB,
        episode_file_count=8,
    )
    await instance(
        title(TitleKind.SERIES, TitleStatus.UPCOMING),
        sonarr,
        has_file=False,
        quality_profile="HD-1080p",
    )
    await session.commit()


async def test_films_count_by_the_quality_of_their_file(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        await _library(session)
        films, series = await library_stock(session)

    assert films.kind is TitleKind.MOVIE
    # The removed film is left out.
    assert films.titles == 5
    assert films.with_files == 4
    assert films.episode_files == 0
    assert films.size_bytes == (10 + 50 + 12 + 6) * GB
    assert films.groups == [
        Group(name="Bluray-1080p", titles=2, size_bytes=22 * GB),
        Group(name="Bluray-2160p", titles=1, size_bytes=50 * GB),
        Group(name="WEBDL-1080p", titles=1, size_bytes=6 * GB),
    ]
    assert series.kind is TitleKind.SERIES
    assert series.titles == 3
    assert series.with_files == 2
    assert series.episode_files == 18
    assert series.size_bytes == 110 * GB
    assert series.groups == [
        Group(name="Ultra-HD", titles=1, size_bytes=80 * GB),
        Group(name="HD-1080p", titles=1, size_bytes=30 * GB),
    ]


async def test_an_empty_library_has_both_kinds_with_nothing(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        stock = await library_stock(session)

    assert [(kind.kind, kind.titles, kind.size_bytes, kind.groups) for kind in stock] == [
        (TitleKind.MOVIE, 0, 0, []),
        (TitleKind.SERIES, 0, 0, []),
    ]
