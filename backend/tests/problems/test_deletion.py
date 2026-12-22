"""Deleting a film or a series: nothing goes without the code of a plan that said what goes."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems.deletion import (
    SEASONS_DELETED,
    TITLE_DELETED,
    DeletionError,
    Deletions,
)
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleInstance, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import EpisodeFile, Movie, Season, Series
from tests.problems.fakes import NOW, FakeServices

GB = 1024**3


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def services() -> FakeServices:
    services = FakeServices()
    services.radarr_fake.films[21] = Movie(
        id=21,
        title="Anatomy of a Fall",
        year=2023,
        has_file=True,
        size_on_disk_bytes=8 * GB,
        path="/movies/Anatomy of a Fall (2023)",
    )
    services.sonarr_fake.shows[5] = Series(
        id=5,
        title="Severance",
        year=2022,
        seasons=(
            Season(season_number=1, episode_file_count=9, size_on_disk_bytes=54 * GB),
            Season(season_number=2, episode_file_count=10, size_on_disk_bytes=66 * GB),
        ),
        episode_file_count=19,
        size_on_disk_bytes=120 * GB,
        path="/tv/Severance",
    )
    services.sonarr_fake.files = [
        EpisodeFile(id=100 + episode, series_id=5, season_number=1, size_bytes=6 * GB)
        for episode in range(1, 10)
    ] + [
        EpisodeFile(id=200 + episode, series_id=5, season_number=2, size_bytes=6 * GB)
        for episode in range(1, 11)
    ]
    return services


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def deletions(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices, clock: Clock
) -> Deletions:
    return Deletions(session_factory, services, clock=clock)


async def add_title(
    session_factory: async_sessionmaker[AsyncSession],
    name: str,
    kind: TitleKind,
    service_id: int | None,
) -> int:
    service = ServiceKind.RADARR if kind is TitleKind.MOVIE else ServiceKind.SONARR
    async with session_factory() as session:
        connection = await session.scalar(select(Connection).where(Connection.kind == service))
        if connection is None:
            connection = Connection(
                kind=service, name=service.value, base_url="http://x", webhook_secret="unused"
            )
            session.add(connection)
            await session.flush()
        title = Title(kind=kind, name=name, sort_name=name.lower(), status=TitleStatus.COMPLETE)
        session.add(title)
        await session.flush()
        if service_id is not None:
            session.add(
                TitleInstance(title_id=title.id, connection_id=connection.id, service_id=service_id)
            )
        await session.commit()
        return title.id


async def deleted_events(
    session_factory: async_sessionmaker[AsyncSession], event_type: str = TITLE_DELETED
) -> list[Event]:
    async with session_factory() as session:
        found = await session.scalars(select(Event).where(Event.event_type == event_type))
        return list(found.all())


async def test_a_film_is_deleted_with_its_files_only_with_the_code_of_the_plan(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Anatomy of a Fall", TitleKind.MOVIE, 21)

    plan = await deletions.plan(title_id, files=True)

    assert (plan.service, plan.item_id, plan.files) == (ServiceKind.RADARR, 21, True)
    assert (plan.path, plan.size_bytes, plan.file_count) == (
        "/movies/Anatomy of a Fall (2023)",
        8 * GB,
        1,
    )
    assert services.radarr_fake.made("delete_movie") == []  # a plan deletes nothing

    with pytest.raises(DeletionError) as wrong:
        await deletions.delete(title_id, files=True, confirm="guessed", actor="user:alex", who="A")
    with pytest.raises(DeletionError) as other_choice:
        await deletions.delete(
            title_id, files=False, confirm=plan.confirm, actor="user:alex", who="Alex"
        )
    deleted = await deletions.delete(
        title_id, files=True, confirm=plan.confirm, actor="user:alex", who="Alex"
    )
    with pytest.raises(DeletionError) as again:
        await deletions.delete(
            title_id, files=True, confirm=plan.confirm, actor="user:alex", who="Alex"
        )

    assert wrong.value.code == other_choice.value.code == again.value.code == "confirm"
    assert services.radarr_fake.made("delete_movie") == [(21, True, False)]
    assert deleted.sources == ("radarr.titles", "radarr.queue")
    [event] = await deleted_events(session_factory)
    assert event.actor == "user:alex"
    assert event.title_id == title_id
    assert event.message == "Alex hat „Anatomy of a Fall“ aus Radarr gelöscht, samt Dateien"
    assert event.data["files"] is True
    assert event.data["size_bytes"] == 8 * GB


async def test_a_series_can_go_and_leave_its_files(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)

    plan = await deletions.plan(title_id, files=False)
    await deletions.delete(
        title_id, files=False, confirm=plan.confirm, actor="hermes", who="Hermes"
    )

    assert plan.file_count == 19
    assert services.sonarr_fake.made("delete_series") == [(5, False, False)]
    [event] = await deleted_events(session_factory)
    assert event.message == "Hermes hat „Severance“ aus Sonarr entfernt, die Dateien blieben"


async def test_a_plan_is_valid_for_ten_minutes(
    deletions: Deletions,
    services: FakeServices,
    clock: Clock,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Anatomy of a Fall", TitleKind.MOVIE, 21)
    plan = await deletions.plan(title_id, files=True)

    clock.now = NOW + timedelta(minutes=10)

    with pytest.raises(DeletionError) as late:
        await deletions.delete(title_id, files=True, confirm=plan.confirm, actor="hermes", who="H")
    assert late.value.code == "confirm"
    assert services.radarr_fake.made("delete_movie") == []


async def test_a_title_that_changed_since_the_plan_is_asked_about_again(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)
    plan = await deletions.plan(title_id, files=True)
    services.sonarr_fake.shows[5] = services.sonarr_fake.shows[5].model_copy(
        update={"episode_file_count": 20, "size_on_disk_bytes": 126 * GB}
    )

    with pytest.raises(DeletionError) as changed:
        await deletions.delete(title_id, files=True, confirm=plan.confirm, actor="hermes", who="H")

    assert changed.value.code == "changed"
    assert services.sonarr_fake.made("delete_series") == []


async def test_only_what_radarr_or_sonarr_hold_can_be_deleted(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    unmanaged = await add_title(session_factory, "Past Lives", TitleKind.MOVIE, None)
    gone = await add_title(session_factory, "Aftersun", TitleKind.MOVIE, 99)

    with pytest.raises(DeletionError) as not_managed:
        await deletions.plan(unmanaged, files=True)
    with pytest.raises(DeletionError) as unknown:
        await deletions.plan(12345, files=True)
    with pytest.raises(DeletionError) as lost:
        await deletions.plan(gone, files=True)
    services.missing.add(ServiceKind.RADARR)
    with pytest.raises(DeletionError) as no_radarr:
        await deletions.plan(gone, files=True)

    assert not_managed.value.code == "not_managed"
    assert unknown.value.code == "unknown_title"
    assert lost.value.code == "gone"
    assert no_radarr.value.code == "no_connection"


# -------------------------------------------------------------------------------- seasons


async def test_a_season_goes_with_its_files_and_sonarr_stops_monitoring_it(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)
    sonarr = services.sonarr_fake

    plan = await deletions.plan(title_id, files=True, seasons=[1])

    assert (plan.seasons, plan.size_bytes, plan.file_count) == ((1,), 54 * GB, 9)
    assert sonarr.calls == []  # a plan changes nothing
    with pytest.raises(DeletionError) as whole:
        await deletions.delete(title_id, files=True, confirm=plan.confirm, actor="a", who="A")
    with pytest.raises(DeletionError) as other_season:
        await deletions.delete(
            title_id, files=True, confirm=plan.confirm, actor="a", who="A", seasons=[2]
        )
    assert whole.value.code == other_season.value.code == "confirm"

    plan = await deletions.plan(title_id, files=True, seasons=[1])
    deleted = await deletions.delete(
        title_id, files=True, confirm=plan.confirm, actor="user:alex", who="Alex", seasons=[1]
    )

    assert [name for name, _ in sonarr.calls] == ["set_season_monitored", "delete_episode_files"]
    assert sonarr.made("set_season_monitored") == [(5, 1, False)]
    assert sonarr.made("delete_episode_files") == [list(range(101, 110))]
    assert sonarr.made("delete_series") == []
    assert {file.season_number for file in sonarr.files} == {2}
    assert deleted.sources == ("sonarr.titles",)
    assert await deleted_events(session_factory) == []
    [event] = await deleted_events(session_factory, SEASONS_DELETED)
    assert (event.actor, event.title_id) == ("user:alex", title_id)
    assert event.message == (
        "Alex hat Staffel 1 von „Severance“ gelöscht, samt Dateien; Sonarr überwacht sie nicht mehr"
    )
    assert (event.data["seasons"], event.data["files"], event.data["size_bytes"]) == (
        [1],
        True,
        54 * GB,
    )


async def test_several_seasons_are_named_in_one_sentence(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)

    plan = await deletions.plan(title_id, files=True, seasons=[2, 1, 2])
    await deletions.delete(
        title_id, files=True, confirm=plan.confirm, actor="hermes", who="Hermes", seasons=[1, 2]
    )

    assert plan.seasons == (1, 2)
    assert (plan.size_bytes, plan.file_count) == (120 * GB, 19)
    assert services.sonarr_fake.made("set_season_monitored") == [(5, 1, False), (5, 2, False)]
    assert services.sonarr_fake.files == []
    [event] = await deleted_events(session_factory, SEASONS_DELETED)
    assert (event.message or "").startswith("Hermes hat Staffeln 1 und 2 von „Severance“ gelöscht")


async def test_seasons_go_only_from_series_that_have_them(
    deletions: Deletions,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    series = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)
    film = await add_title(session_factory, "Anatomy of a Fall", TitleKind.MOVIE, 21)

    with pytest.raises(DeletionError) as no_such_season:
        await deletions.plan(series, files=True, seasons=[3])
    with pytest.raises(DeletionError) as a_film:
        await deletions.plan(film, files=True, seasons=[1])
    with pytest.raises(ValueError, match="only with their files"):
        await deletions.plan(series, files=False, seasons=[1])

    assert no_such_season.value.code == a_film.value.code == "unknown_season"


async def test_a_season_that_changed_since_the_plan_is_asked_about_again(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)
    plan = await deletions.plan(title_id, files=True, seasons=[2])
    show = services.sonarr_fake.shows[5]
    services.sonarr_fake.shows[5] = show.model_copy(
        update={
            "seasons": (
                show.seasons[0],
                show.seasons[1].model_copy(update={"size_on_disk_bytes": 70 * GB}),
            )
        }
    )

    with pytest.raises(DeletionError) as changed:
        await deletions.delete(
            title_id, files=True, confirm=plan.confirm, actor="a", who="A", seasons=[2]
        )

    assert changed.value.code == "changed"
    assert services.sonarr_fake.calls == []


async def test_what_was_changed_before_sonarr_refused_stays_in_the_history(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)
    services.sonarr_fake.refuse.add("delete_episode_files")
    plan = await deletions.plan(title_id, files=True, seasons=[1])

    with pytest.raises(DeletionError) as refused:
        await deletions.delete(
            title_id, files=True, confirm=plan.confirm, actor="user:alex", who="Alex", seasons=[1]
        )

    assert refused.value.code == "refused"
    assert len(services.sonarr_fake.files) == 19
    [event] = await deleted_events(session_factory, SEASONS_DELETED)
    assert event.message == (
        "Alex hat Staffel 1 von „Severance“ in Sonarr nicht mehr überwacht; "
        "die Dateien zu löschen schlug fehl"
    )
    assert (event.data["files"], event.data["unmonitored"]) == (False, [1])


async def test_nothing_is_written_down_when_sonarr_refuses_the_first_step(
    deletions: Deletions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Severance", TitleKind.SERIES, 5)
    services.sonarr_fake.refuse.add("set_season_monitored")
    plan = await deletions.plan(title_id, files=True, seasons=[1])

    with pytest.raises(DeletionError) as refused:
        await deletions.delete(
            title_id, files=True, confirm=plan.confirm, actor="a", who="A", seasons=[1]
        )

    assert refused.value.code == "refused"
    assert await deleted_events(session_factory, SEASONS_DELETED) == []
