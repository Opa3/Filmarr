"""A series counts as there since its oldest file, not since Sonarr first heard of it."""

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.playback.unwatched import UnwatchedQuery, find_unwatched
from filmarr.db.models.titles import TitleInstance, TitleKind
from filmarr.demo.adapters import DemoSonarr
from filmarr.integrations.managers.base import EpisodeFile, Series
from tests.sync.support import START, SyncWorld, sync_world


@pytest.fixture
async def world(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SyncWorld:
    return await sync_world(session_factory, tmp_path)


async def instances(world: SyncWorld) -> list[TitleInstance]:
    async with world.session_factory() as session:
        found = await session.scalars(select(TitleInstance).where(TitleInstance.episode_count > 0))
        return list(found.all())


async def test_a_series_is_dated_by_its_oldest_file(
    world: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    yesterday = START - timedelta(days=1)

    async def files(self: DemoSonarr, series_id: int) -> list[EpisodeFile]:
        return [
            EpisodeFile(id=n, series_id=series_id, season_number=1, added_at=added)
            for n, added in enumerate((START, yesterday), start=1)
        ]

    monkeypatch.setattr(DemoSonarr, "episode_files", files)
    await world.all_beats()

    series = await instances(world)
    with_files = [instance for instance in series if instance.episode_file_count]
    assert with_files
    assert {instance.file_added_at for instance in with_files} == {yesterday}
    async with world.session_factory() as session:
        page = await find_unwatched(
            session,
            UnwatchedQuery(
                kind=TitleKind.SERIES, added_before=START - timedelta(days=30), limit=100
            ),
        )
    # Sonarr heard of them two months ago, their episodes came yesterday: they are new.
    assert page.total == 0


async def test_a_series_whose_files_went_is_dated_again_when_new_ones_come(
    world: SyncWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.all_beats()
    assert any(i.file_added_at for i in await instances(world))

    listed = DemoSonarr.all_series

    async def emptied(self: DemoSonarr) -> list[Series]:
        return [s.model_copy(update={"episode_file_count": 0}) for s in await listed(self)]

    monkeypatch.setattr(DemoSonarr, "all_series", emptied)
    await world.make_all_due()
    await world.all_beats()
    assert not any(i.file_added_at for i in await instances(world))

    monkeypatch.setattr(DemoSonarr, "all_series", listed)
    await world.make_all_due()
    await world.all_beats()
    assert any(i.file_added_at for i in await instances(world))
