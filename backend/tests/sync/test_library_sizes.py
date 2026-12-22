"""The full run of Jellyfin notes how much room things take, where Sonarr cannot tell."""

from datetime import UTC, datetime

import httpx
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.sync.library import sync_library
from filmarr.core.sync.run import Run
from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import LibraryItem, Title, TitleInstance, TitleKind
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.mediaserver import jellyfin
from tests.integrations.mediaserver.fake_jellyfin import (
    API_KEY,
    EPISODE_DARK_S01E01,
    EPISODE_SEVERANCE_S01E01,
    MOVIE_DUNE_2,
    SERIES_DARK,
    SERIES_SEVERANCE,
    FakeJellyfin,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
GB = 1024**3


async def _run(session_factory: async_sessionmaker[AsyncSession]) -> Run:
    async with session_factory() as session:
        if await session.get(Connection, 1) is None:
            session.add(
                Connection(
                    id=1,
                    kind=ServiceKind.JELLYFIN,
                    name="Jellyfin",
                    base_url="http://jellyfin:8096",
                    webhook_secret="secret",
                )
            )
            await session.commit()
    config = ConnectionConfig(
        id=1,
        kind=ServiceKind.JELLYFIN,
        name="Jellyfin",
        base_url="http://jellyfin:8096",
        api_key=SecretStr(API_KEY),
    )
    return Run(session_factory, config, NOW, baseline=True)


async def test_films_and_the_series_sonarr_has_no_files_of_get_a_size(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeJellyfin()
    fake.item(MOVIE_DUNE_2)["MediaSources"] = [{"Id": "a", "Size": 20 * GB}]
    fake.item(EPISODE_DARK_S01E01)["MediaSources"] = [{"Id": "b", "Size": 3 * GB}]
    fake.item(EPISODE_SEVERANCE_S01E01)["MediaSources"] = [{"Id": "c", "Size": 4 * GB}]
    run = await _run(session_factory)
    # Sonarr has Severance with files: Jellyfin need not be asked about its sizes.
    async with session_factory() as session:
        severance = Title(
            kind=TitleKind.SERIES,
            tmdb_id=int(fake.item(SERIES_SEVERANCE)["ProviderIds"]["Tmdb"]),
            name="Severance",
            sort_name="severance",
        )
        session.add_all(
            [
                severance,
                Connection(
                    id=2,
                    kind=ServiceKind.SONARR,
                    name="Sonarr",
                    base_url="http://sonarr:8989",
                    webhook_secret="secret",
                ),
            ]
        )
        await session.flush()
        session.add(
            TitleInstance(title_id=severance.id, connection_id=2, service_id=1, has_file=True)
        )
        await session.commit()

    async with jellyfin.build(run.connection, transport=httpx.MockTransport(fake)) as server:
        await sync_library(server, run)

    async with session_factory() as session:
        rows = {row.item_id: row for row in await session.scalars(select(LibraryItem))}
    assert rows[MOVIE_DUNE_2].size_bytes == 20 * GB
    assert rows[SERIES_DARK].size_bytes == 3 * GB
    assert rows[SERIES_DARK].season_sizes == {"1": 3 * GB}
    assert rows[SERIES_SEVERANCE].size_bytes is None
    assert not fake.queries(f"/Shows/{SERIES_SEVERANCE}/Episodes")
