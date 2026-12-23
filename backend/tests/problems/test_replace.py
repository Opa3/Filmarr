""" "Delete and search again" (``core/problems/replace.py`` and its option in ``actions.py``):
the file goes first, then its release is blocked, then another one is searched."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems.actions import FILE_REPLACED, ActionError, Actions, Choice
from filmarr.core.problems.options import Option
from filmarr.core.problems.replace import Replacement
from filmarr.db.models.problems import ProblemKind
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import (
    Episode,
    HistoryEvent,
    HistoryRecord,
    MediaFile,
    Movie,
    Quality,
)
from tests.problems.fakes import NOW, FakeServices
from tests.problems.test_actions import action_events, add_problem, add_title, load

QUALITY = Quality(id=7, name="Bluray-1080p")
BAD = "Arrival.2016.1080p.BluRay.x264-BAD"


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def actions(session_factory: async_sessionmaker[AsyncSession], services: FakeServices) -> Actions:
    return Actions(session_factory, services, clock=lambda: NOW)


def entry(
    number: int, event: HistoryEvent, *, days: int, download: str | None = "ABC", **fields: Any
) -> HistoryRecord:
    """An entry of the history, ``days`` ago."""
    return HistoryRecord(
        id=number,
        event=event,
        date=NOW - timedelta(days=days),
        download_id=download,
        source_title=fields.pop("source_title", BAD),
        **({"movie_id": 21} | fields),
    )


def film(file_id: int | None = 40) -> Movie:
    return Movie(
        id=21,
        title="Arrival",
        has_file=file_id is not None,
        file=MediaFile(
            id=file_id,
            relative_path="Arrival (2016)/Arrival (2016) Bluray-1080p.mkv",
            size_bytes=9_000,
            quality=QUALITY,
        )
        if file_id is not None
        else None,
    )


async def reported_film(session_factory: async_sessionmaker[AsyncSession]) -> int:
    return await add_problem(
        session_factory,
        ProblemKind.REPORT,
        {
            "service": "radarr",
            "item_id": 21,
            "issue": 1,
            "issue_type": "audio",
            "title_kind": "movie",
            "has_file": True,
        },
        title_id=await add_title(session_factory, "Arrival"),
    )


async def reported_episode(session_factory: async_sessionmaker[AsyncSession]) -> int:
    return await add_problem(
        session_factory,
        ProblemKind.REPORT,
        {
            "service": "sonarr",
            "item_id": 5,
            "issue": 2,
            "issue_type": "video",
            "title_kind": "series",
            "season": 1,
            "seasons": [1],
            "episode": 2,
        },
        title_id=await add_title(session_factory, "Dark", TitleKind.SERIES),
    )


GRAB = entry(10, HistoryEvent.GRABBED, days=9)
IMPORT = entry(11, HistoryEvent.IMPORTED, days=8, file_id=40)


async def test_a_film_loses_its_file_and_its_release(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices, actions: Actions
) -> None:
    problem = await reported_film(session_factory)
    radarr = services.radarr_fake
    radarr.films = {21: film()}
    radarr.past = [IMPORT, GRAB]

    found = await actions.replacement(problem)
    assert found.file is not None
    assert (found.file.id, found.file.name) == (40, "Arrival (2016) Bluray-1080p.mkv")
    assert (found.release, found.grab_id, found.blocked) == (BAD, 10, False)
    assert radarr.calls == []  # looking changes nothing

    outcome = await actions.run(
        problem, Option.REPLACE_FILE, actor="user:alex", who="Alex", choice=Choice(file_id=40)
    )

    # In this order: with the file still there, neither search would take anything.
    assert radarr.calls == [
        ("delete_movie_file", 40),
        ("mark_failed", 10),
        ("search_movies", [21]),
    ]
    assert outcome.items == {ServiceKind.RADARR: (21,)}
    (event,) = await action_events(session_factory)
    assert (event.event_type, event.actor) == (FILE_REPLACED, "user:alex")
    assert event.message == (
        f"Alex hat die Datei von „Arrival“ gelöscht, das Release „{BAD}“ gesperrt und "
        "Radarr nach einem anderen suchen lassen"
    )
    assert event.data["blocklisted"] is True
    assert event.data["quality"] == "Bluray-1080p"
    row = await load(session_factory, problem)
    assert (row.action, row.action_error) == ("replace_file", None)


@pytest.mark.parametrize("looked_at", [None, 39])
async def test_a_file_nobody_looked_at_stays(
    session_factory: async_sessionmaker[AsyncSession],
    services: FakeServices,
    actions: Actions,
    looked_at: int | None,
) -> None:
    problem = await reported_film(session_factory)
    services.radarr_fake.films = {21: film()}
    services.radarr_fake.past = [IMPORT, GRAB]

    with pytest.raises(ActionError) as error:
        await actions.run(
            problem,
            Option.REPLACE_FILE,
            actor="user:alex",
            who="Alex",
            choice=Choice(file_id=looked_at),
        )

    assert error.value.code == "changed"
    assert services.radarr_fake.calls == []
    assert await action_events(session_factory) == []


async def test_a_failure_after_the_deletion_says_that_the_file_is_gone(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices, actions: Actions
) -> None:
    problem = await reported_film(session_factory)
    radarr = services.radarr_fake
    radarr.films = {21: film()}
    radarr.past = [IMPORT, GRAB]
    radarr.refuse = {"mark_failed"}

    with pytest.raises(ActionError) as error:
        await actions.run(
            problem, Option.REPLACE_FILE, actor="user:alex", who="Alex", choice=Choice(file_id=40)
        )

    assert (error.value.code, error.value.done) == ("refused", "file_deleted")
    # The same release would be the first hit of a search: without the block, none is started.
    assert radarr.calls == [("delete_movie_file", 40)]
    (event,) = await action_events(session_factory)
    assert event.message == (
        "Alex hat die Datei von „Arrival“ gelöscht; das Release ließ sich nicht sperren, "
        "gesucht wurde nicht"
    )
    assert (event.data["blocklisted"], event.data["search"]) == (False, False)
    assert (await load(session_factory, problem)).action_error is not None

    # The second try finds no file, and still knows what to block.
    radarr.films = {21: film(None)}
    radarr.refuse = set()
    radarr.calls.clear()
    await actions.run(problem, Option.REPLACE_FILE, actor="user:alex", who="Alex")
    assert radarr.calls == [("mark_failed", 10), ("search_movies", [21])]
    event = (await action_events(session_factory))[-1]
    assert event.message == (
        f"Alex hat das Release „{BAD}“ gesperrt und Radarr nach einem anderen suchen lassen"
    )


async def test_nothing_goes_when_the_file_cannot_be_deleted(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices, actions: Actions
) -> None:
    problem = await reported_film(session_factory)
    services.radarr_fake.films = {21: film()}
    services.radarr_fake.past = [IMPORT, GRAB]
    services.radarr_fake.refuse = {"delete_movie_file"}

    with pytest.raises(ActionError) as error:
        await actions.run(
            problem, Option.REPLACE_FILE, actor="user:alex", who="Alex", choice=Choice(file_id=40)
        )

    assert (error.value.code, error.value.done) == ("refused", None)
    assert services.radarr_fake.calls == []
    assert await action_events(session_factory) == []


OTHER = "Arrival.2016.720p.WEB.h264-OLD"


@pytest.mark.parametrize(
    ("past", "expected"),
    [
        # An upgrade came later: the release of the file that is there now, not the first one.
        (
            [
                entry(1, HistoryEvent.GRABBED, days=30, download="OLD", source_title=OTHER),
                entry(2, HistoryEvent.IMPORTED, days=29, download="OLD", file_id=12),
                GRAB,
                IMPORT,
            ],
            (BAD, 10, False),
        ),
        # A file put there by hand: no import names it, so nothing is blocked for it.
        ([GRAB, entry(11, HistoryEvent.IMPORTED, days=8, file_id=12)], (None, None, False)),
        # An old import that names no file is taken for the one that brought it.
        ([GRAB, entry(11, HistoryEvent.IMPORTED, days=8)], (BAD, 10, False)),
        # Marked as failed before.
        ([GRAB, IMPORT, entry(12, HistoryEvent.FAILED, days=1)], (BAD, None, True)),
        # It failed once, was let go again and loaded again.
        ([entry(5, HistoryEvent.FAILED, days=20), GRAB, IMPORT], (BAD, 10, False)),
        # The history of the service was cleared, or never knew the download.
        ([], (None, None, False)),
        ([IMPORT], (None, None, False)),
        ([GRAB, entry(11, HistoryEvent.IMPORTED, days=8, download=None, file_id=40)], (None,) * 2),
    ],
)
async def test_which_release_the_file_came_from(
    session_factory: async_sessionmaker[AsyncSession],
    services: FakeServices,
    actions: Actions,
    past: list[HistoryRecord],
    expected: tuple[object, ...],
) -> None:
    problem = await reported_film(session_factory)
    services.radarr_fake.films = {21: film()}
    services.radarr_fake.past = past

    found = await actions.replacement(problem)

    assert (found.release, found.grab_id, found.blocked)[: len(expected)] == expected


def episode(number: int, file_id: int | None) -> Episode:
    return Episode(
        id=500 + number,
        series_id=5,
        season_number=1,
        episode_number=number,
        file=MediaFile(id=file_id, relative_path="Season 1\\dark.mkv", quality=QUALITY)
        if file_id is not None
        else None,
    )


def of_series(number: int, event: HistoryEvent, episode_id: int, **fields: Any) -> HistoryRecord:
    return entry(number, event, days=9, movie_id=None, series_id=5, episode_id=episode_id, **fields)


async def test_an_episode_takes_the_others_in_its_file_along(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices, actions: Actions
) -> None:
    problem = await reported_episode(session_factory)
    sonarr = services.sonarr_fake
    sonarr.listed_episodes = [episode(1, 70), episode(2, 71), episode(3, 71), episode(4, 72)]
    sonarr.past = [
        of_series(20, HistoryEvent.GRABBED, 502),
        of_series(21, HistoryEvent.GRABBED, 503),
        of_series(22, HistoryEvent.IMPORTED, 502, file_id=71),
        of_series(23, HistoryEvent.IMPORTED, 503, file_id=71),
        # Another episode of the season, from another download.
        of_series(24, HistoryEvent.GRABBED, 504, download="XYZ"),
        of_series(25, HistoryEvent.IMPORTED, 504, download="XYZ", file_id=72),
    ]

    found = await actions.replacement(problem)
    assert found.file is not None
    assert (found.file.name, found.file.episodes) == ("dark.mkv", ("S01E02", "S01E03"))

    await actions.run(
        problem, Option.REPLACE_FILE, actor="user:alex", who="Alex", choice=Choice(file_id=71)
    )

    assert sonarr.calls == [
        ("delete_episode_files", [71]),
        ("mark_failed", 20),
        ("search_episodes", [502, 503]),
    ]
    (event,) = await action_events(session_factory)
    assert (event.message or "").startswith(
        "Alex hat die Datei von „Dark“ (S01E02, S01E03) gelöscht, "
    )


async def test_an_episode_without_a_file_is_only_searched(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices, actions: Actions
) -> None:
    problem = await reported_episode(session_factory)
    services.sonarr_fake.listed_episodes = [episode(1, 70), episode(2, None)]

    assert await actions.replacement(problem) == Replacement(None, None, None, episode_ids=(502,))
    await actions.run(problem, Option.REPLACE_FILE, actor="user:alex", who="Alex")

    assert services.sonarr_fake.calls == [("search_episodes", [502])]
    (event,) = await action_events(session_factory)
    assert event.message == "Alex hat Sonarr erneut nach „Dark“ suchen lassen"


async def test_an_episode_sonarr_does_not_have(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices, actions: Actions
) -> None:
    problem = await reported_episode(session_factory)
    services.sonarr_fake.listed_episodes = [episode(1, 70)]

    with pytest.raises(ActionError) as error:
        await actions.replacement(problem)
    assert error.value.code == "gone"
