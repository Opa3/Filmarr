"""Carrying out the options of an intervention, against services that remember what they were
asked to do."""

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.problems.actions import (
    DOWNLOAD_REMOVED,
    RELEASE_GRABBED,
    WAIT_FOR,
    ActionError,
    Actions,
    Choice,
)
from filmarr.core.problems.options import Option
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.base import IntegrationResponseError, ServiceKind
from filmarr.integrations.indexers.base import IndexerInfo, IndexerProtocol
from filmarr.integrations.managers.base import (
    Episode,
    ImportCandidate,
    MediaFile,
    Movie,
    Quality,
    QueueItem,
    Rejection,
    Release,
)
from filmarr.integrations.subtitles.base import SubtitleCandidate, SubtitleLanguage
from tests.problems.fakes import NOW, FakeServices

GUID = "https://indexer.example/download/123?passkey=SECRETPASSKEY"
"""A guid as some indexers hand it out: it must never leave the server."""

QUALITY = Quality(id=7, name="Bluray-1080p")


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


@pytest.fixture
def actions(session_factory: async_sessionmaker[AsyncSession], services: FakeServices) -> Actions:
    return Actions(session_factory, services, clock=lambda: NOW)


async def add_title(
    session_factory: async_sessionmaker[AsyncSession],
    name: str,
    kind: TitleKind = TitleKind.MOVIE,
) -> int:
    async with session_factory() as session:
        title = Title(
            kind=kind,
            name=name,
            sort_name=name.lower(),
            year=2023,
            status=TitleStatus.DOWNLOADING,
        )
        session.add(title)
        await session.commit()
        return title.id


async def add_problem(
    session_factory: async_sessionmaker[AsyncSession],
    kind: ProblemKind,
    data: dict[str, Any],
    *,
    title_id: int | None = None,
    download_id: str | None = None,
    request_id: int | None = None,
    state: ProblemState = ProblemState.OPEN,
) -> int:
    async with session_factory() as session:
        row = Problem(
            key=f"{kind.value}:{download_id or title_id}",
            kind=kind,
            state=state,
            title_id=title_id,
            download_id=download_id,
            request_id=request_id,
            data=data,
            since=NOW,
            opened_at=NOW,
            seen_at=NOW,
        )
        session.add(row)
        await session.commit()
        return row.id


async def load(session_factory: async_sessionmaker[AsyncSession], problem_id: int) -> Problem:
    async with session_factory() as session:
        row = await session.get(Problem, problem_id)
        assert row is not None
        return row


async def action_events(session_factory: async_sessionmaker[AsyncSession]) -> list[Event]:
    async with session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type.like("action.%")).order_by(Event.id)
        )
        return list(found.all())


def queue_entry(entry_id: int, download_id: str, **fields: Any) -> QueueItem:
    return QueueItem(
        id=entry_id,
        download_id=download_id,
        title=fields.pop("title", "Old.Release.2023.1080p-OLD"),
        quality=QUALITY,
        **fields,
    )


def hit(title: str, *, guid: str = GUID, **fields: Any) -> Release:
    return Release(guid=guid, indexer_id=4, indexer="Indexer", title=title, **fields)


async def stuck_film(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices
) -> int:
    """ "Anatomy of a Fall" failed in Radarr; its download is still in the queue, under the
    upper-case ID SABnzbd gave it."""
    title_id = await add_title(session_factory, "Anatomy of a Fall")
    services.radarr_fake.entries = [
        queue_entry(312, "SABnzbd_nzo_ANATOMY", movie_id=21),
        queue_entry(313, "other", movie_id=99, title="Some.Other.Film"),
    ]
    return await add_problem(
        session_factory,
        ProblemKind.DOWNLOAD_FAILED,
        {"service": "radarr", "item_id": 21, "release": "Old.Release.2023.1080p-OLD"},
        title_id=title_id,
        download_id="sabnzbd_nzo_anatomy",
    )


# ------------------------------------------------------------------ another release


async def test_another_release_replaces_the_download_that_hangs(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)
    services.radarr_fake.hits = [
        hit("New.Release.2023.1080p-NEW", approved=True, quality=QUALITY, movie_id=21),
        hit(
            "Rejected.Release.2023.720p",
            guid=GUID.replace("123", "124"),
            rejections=("Not wanted in profile",),
            movie_id=21,
        ),
    ]

    offered = await actions.releases(problem_id)

    # Said before anyone chooses: what goes first.
    assert offered.replaces == ("Old.Release.2023.1080p-OLD",)
    assert [r.title for r in offered.releases] == [
        "New.Release.2023.1080p-NEW",
        "Rejected.Release.2023.720p",
    ]
    assert offered.releases[1].rejections == ("Not wanted in profile",)
    assert all(GUID not in repr(release) for release in offered.releases)

    outcome = await actions.run(
        problem_id,
        Option.OTHER_RELEASE,
        actor="user:alex",
        who="alex",
        choice=Choice(release_id=offered.releases[0].id),
    )

    # First the old download goes, with its release blocked and no search of its own ...
    assert services.radarr_fake.calls[-2:] == [
        ("remove", (312, True, True, True)),
        ("grab", (GUID, 4, None, None)),
    ]
    # ... then the new one is loaded. The other film's download stays.
    assert [entry.id for entry in services.radarr_fake.entries] == [313]
    assert outcome.sources == ("radarr.queue", "radarr.history")
    assert outcome.items == {ServiceKind.RADARR: (21,)}

    (event,) = await action_events(session_factory)
    assert (event.event_type, event.actor) == (RELEASE_GRABBED, "user:alex")
    assert event.message == (
        "alex hat für „Anatomy of a Fall“ das Release „New.Release.2023.1080p-NEW“ geladen; "
        "den Download „Old.Release.2023.1080p-OLD“ entfernt und gesperrt"
    )
    assert event.data["replaced"] == ["Old.Release.2023.1080p-OLD"]
    assert event.data["problem_id"] == problem_id
    assert GUID not in repr(event.data) and "SECRETPASSKEY" not in (event.message or "")

    row = await load(session_factory, problem_id)
    assert (row.action, row.decided_by, row.action_error) == ("other_release", "user:alex", None)


async def test_a_release_the_service_cannot_match_is_given_the_film(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)
    services.radarr_fake.hits = [hit("Unmatched.Release")]
    offered = await actions.releases(problem_id)

    await actions.run(
        problem_id,
        Option.OTHER_RELEASE,
        actor="user:alex",
        who="alex",
        choice=Choice(release_id=offered.releases[0].id),
    )

    assert services.radarr_fake.made("grab") == [(GUID, 4, 21, None)]


async def test_when_the_new_release_fails_the_removal_is_still_told(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)
    services.radarr_fake.hits = [hit("New.Release")]
    services.radarr_fake.grab_error = IntegrationResponseError(
        "Radarr: indexer refused the download", status_code=500
    )
    offered = await actions.releases(problem_id)

    with pytest.raises(ActionError) as error:
        await actions.run(
            problem_id,
            Option.OTHER_RELEASE,
            actor="user:alex",
            who="alex",
            choice=Choice(release_id=offered.releases[0].id),
        )

    assert (error.value.code, error.value.done) == ("refused", "removed")
    (event,) = await action_events(session_factory)
    assert event.event_type == DOWNLOAD_REMOVED
    assert event.message == (
        "alex hat den Download „Old.Release.2023.1080p-OLD“ von „Anatomy of a Fall“ entfernt "
        "und gesperrt; das neue Release ließ sich nicht laden"
    )
    row = await load(session_factory, problem_id)
    assert row.action == "other_release"
    assert row.action_error == "Radarr: indexer refused the download"


async def test_a_release_is_only_known_for_a_while(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)

    with pytest.raises(ActionError) as error:
        await actions.run(
            problem_id,
            Option.OTHER_RELEASE,
            actor="user:alex",
            who="alex",
            choice=Choice(release_id="0123456789abcdef"),
        )

    assert error.value.code == "expired"
    assert services.radarr_fake.made("remove") == []
    assert (await load(session_factory, problem_id)).action is None


async def test_the_service_forgetting_its_hits_means_search_again(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Past Lives")
    problem_id = await add_problem(
        session_factory,
        ProblemKind.NOT_FOUND,
        {"service": "radarr", "item_id": 30},
        title_id=title_id,
    )
    services.radarr_fake.hits = [hit("Past.Lives.2023")]
    services.radarr_fake.grab_error = IntegrationResponseError("Not found", status_code=404)
    offered = await actions.releases(problem_id)

    with pytest.raises(ActionError) as error:
        await actions.run(
            problem_id,
            Option.PICK_RELEASE,
            actor="user:alex",
            who="alex",
            choice=Choice(release_id=offered.releases[0].id),
        )

    assert (error.value.code, error.value.done) == ("expired", None)
    assert offered.replaces == ()


async def test_a_release_the_service_refuses_outright_is_not_tried(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)
    services.radarr_fake.hits = [hit("Blocked.Release", download_allowed=False)]
    offered = await actions.releases(problem_id)

    with pytest.raises(ActionError) as error:
        await actions.run(
            problem_id,
            Option.OTHER_RELEASE,
            actor="user:alex",
            who="alex",
            choice=Choice(release_id=offered.releases[0].id),
        )

    assert error.value.code == "not_allowed"
    assert services.radarr_fake.made("remove") == []


async def test_a_series_is_searched_by_season(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Shōgun", TitleKind.SERIES)
    problem_id = await add_problem(
        session_factory,
        ProblemKind.STALLED,
        {"service": "sonarr", "item_id": 7, "seasons": [2, 1]},
        title_id=title_id,
        download_id="pack",
    )

    offered = await actions.releases(problem_id)
    again = await actions.releases(problem_id, season=2)

    assert (offered.season, offered.seasons) == (1, (1, 2))
    assert again.season == 2
    assert services.sonarr_fake.made("releases") == [(None, 7, 1), (None, 7, 2)]


# ------------------------------------------------------------------------ the download


async def test_blocking_and_searching_takes_each_download_out_once(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Shōgun", TitleKind.SERIES)
    # Sonarr lists a season pack once per episode.
    services.sonarr_fake.entries = [
        queue_entry(1, "HASH", series_id=7, season_number=1),
        queue_entry(2, "HASH", series_id=7, season_number=1),
    ]
    problem_id = await add_problem(
        session_factory,
        ProblemKind.DOWNLOAD_FAILED,
        {"service": "sonarr", "item_id": 7, "seasons": [1]},
        title_id=title_id,
        download_id="hash",
    )

    await actions.run(problem_id, Option.BLOCKLIST_SEARCH, actor="hermes", who="Hermes")

    assert services.sonarr_fake.made("remove") == [(1, True, True, False)]
    (event,) = await action_events(session_factory)
    assert event.actor == "hermes"
    assert event.data["blocklisted"] is True and event.data["search"] is True
    assert event.message == (
        "Hermes hat den Download „Old.Release.2023.1080p-OLD“ von „Shōgun“ entfernt und "
        "gesperrt, Sonarr sucht ein anderes Release"
    )


async def test_removing_neither_blocks_nor_searches(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)

    await actions.run(problem_id, Option.REMOVE, actor="user:alex", who="alex")

    assert services.radarr_fake.made("remove") == [(312, True, False, True)]


async def test_a_download_that_is_gone_is_said_and_noted(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)
    services.radarr_fake.entries = []

    with pytest.raises(ActionError) as error:
        await actions.run(problem_id, Option.REMOVE, actor="user:alex", who="alex")

    assert error.value.code == "gone"
    row = await load(session_factory, problem_id)
    assert row.action_error == "the download is no longer in the queue"
    assert await action_events(session_factory) == []


async def test_without_a_connection_nothing_is_tried(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)
    services.missing.add(ServiceKind.RADARR)

    with pytest.raises(ActionError) as error:
        await actions.run(problem_id, Option.REMOVE, actor="user:alex", who="alex")

    assert error.value.code == "no_connection"
    assert (await load(session_factory, problem_id)).action_error is None


async def test_only_the_options_of_an_open_intervention_are_carried_out(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    unmatched = await add_problem(
        session_factory,
        ProblemKind.IMPORT_BLOCKED,
        {"service": "radarr", "release": "Some.Unknown.Film"},
        download_id="unknown",
    )
    resolved = await add_problem(
        session_factory,
        ProblemKind.IMPORT_BLOCKED,
        {"service": "radarr", "item_id": 3},
        download_id="done",
        state=ProblemState.RESOLVED,
    )

    with pytest.raises(ActionError) as not_offered:
        await actions.run(unmatched, Option.IMPORT, actor="user:alex", who="alex")
    with pytest.raises(ActionError) as closed:
        await actions.run(resolved, Option.REMOVE, actor="user:alex", who="alex")
    with pytest.raises(ActionError) as unknown:
        await actions.run(4711, Option.REMOVE, actor="user:alex", who="alex")

    assert (not_offered.value.code, closed.value.code, unknown.value.code) == (
        "not_offered",
        "closed",
        "unknown_problem",
    )
    assert services.radarr_fake.calls == []


# --------------------------------------------------------------------------- import


def candidate(path: str, size: int, **fields: Any) -> ImportCandidate:
    return ImportCandidate(
        id=size,
        path=path,
        relative_path=path.rsplit("/", 1)[-1],
        size_bytes=size,
        download_id="SABnzbd_nzo_ZONE",
        **fields,
    )


async def test_import_takes_the_film_and_leaves_the_sample(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "The Zone of Interest")
    services.radarr_fake.entries = [queue_entry(306, "SABnzbd_nzo_ZONE", movie_id=5)]
    better = MediaFile(id=9, size_bytes=30_000_000_000, quality=Quality(id=19, name="Bluray-2160p"))
    services.radarr_fake.films[5] = Movie(
        id=5, title="The Zone of Interest", has_file=True, file=better
    )
    services.radarr_fake.candidates = [
        candidate(
            "/downloads/zone/zone.mkv",
            8_000_000_000,
            quality=QUALITY,
            movie=Movie(id=5, title="The Zone of Interest"),
            rejections=(Rejection(reason="Not an upgrade for existing movie file"),),
        ),
        candidate("/downloads/zone/sample.mkv", 50_000_000, quality=QUALITY),
    ]
    problem_id = await add_problem(
        session_factory,
        ProblemKind.IMPORT_BLOCKED,
        {"service": "radarr", "item_id": 5, "release": "The.Zone.of.Interest"},
        title_id=title_id,
        download_id="sabnzbd_nzo_zone",
    )

    preview = await actions.import_preview(problem_id)
    await actions.run(problem_id, Option.IMPORT, actor="user:alex", who="alex")

    assert [(file.name, file.chosen) for file in preview] == [
        ("zone.mkv", True),
        ("sample.mkv", False),
    ]
    assert preview[0].rejections == ("Not an upgrade for existing movie file",)
    assert preview[0].target == "The Zone of Interest"
    assert [(old.quality, old.size_bytes) for old in preview[0].replaces] == [
        ("Bluray-2160p", 30_000_000_000)
    ]
    assert preview[1].replaces == ()
    assert services.radarr_fake.made("candidates") == ["SABnzbd_nzo_ZONE"] * 2
    ((choice,),) = services.radarr_fake.made("import")
    assert (choice.path, choice.movie_id, choice.quality) == (
        "/downloads/zone/zone.mkv",
        5,
        QUALITY,
    )
    (event,) = await action_events(session_factory)
    assert event.message == "alex hat den Import von „The Zone of Interest“ in Radarr angestoßen"


async def test_import_of_a_season_takes_one_file_per_episode(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Shōgun", TitleKind.SERIES)
    services.sonarr_fake.entries = [queue_entry(1, "PACK", series_id=7, season_number=1)]

    def episode(number: int) -> Episode:
        return Episode(id=100 + number, series_id=7, season_number=1, episode_number=number)

    old = MediaFile(id=4, size_bytes=1_000)
    services.sonarr_fake.listed_episodes = [
        episode(1).model_copy(update={"has_file": True, "file": old}),
        episode(2),
    ]
    services.sonarr_fake.candidates = [
        candidate("/d/s01e01.mkv", 2_000, episodes=(episode(1),)),
        candidate("/d/s01e01.sample.mkv", 20, episodes=(episode(1),)),
        candidate("/d/s01e02.mkv", 2_100, episodes=(episode(2),), quality=QUALITY),
        candidate("/d/extras.mkv", 900),
    ]
    problem_id = await add_problem(
        session_factory,
        ProblemKind.IMPORT_BLOCKED,
        {"service": "sonarr", "item_id": 7, "seasons": [1]},
        title_id=title_id,
        download_id="pack",
    )

    preview = await actions.import_preview(problem_id)
    await actions.run(problem_id, Option.IMPORT, actor="user:alex", who="alex")

    assert [(file.target, file.chosen) for file in preview] == [
        ("S01E01", True),
        ("S01E01", False),
        ("S01E02", True),
        (None, False),
    ]
    assert [len(file.replaces) for file in preview] == [1, 0, 0, 0]
    (choices,) = services.sonarr_fake.made("import")
    assert [(c.path, c.series_id, c.episode_ids) for c in choices] == [
        ("/d/s01e01.mkv", 7, (101,)),
        ("/d/s01e02.mkv", 7, (102,)),
    ]
    # The quality of the queue entry stands in where the file says none.
    assert {c.quality for c in choices} == {QUALITY}


async def test_retrying_the_import_asks_the_service_to_look_again(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await stuck_film(session_factory, services)
    async with session_factory() as session:
        row = await session.get(Problem, problem_id)
        assert row is not None
        row.kind = ProblemKind.IMPORT_BLOCKED
        await session.commit()

    outcome = await actions.run(problem_id, Option.RETRY_IMPORT, actor="user:alex", who="alex")

    assert services.radarr_fake.made("refresh") == [None]
    assert outcome.sources == ("radarr.queue", "radarr.history")


# ------------------------------------------------------------------- everything else


async def test_waiting_puts_it_off_for_an_hour(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Perfect Days")
    problem_id = await add_problem(
        session_factory,
        ProblemKind.STALLED,
        {"service": "radarr", "item_id": 9, "reason": "no_data"},
        title_id=title_id,
        download_id="7c6b",
    )

    await actions.run(problem_id, Option.WAIT, actor="user:alex", who="alex")

    row = await load(session_factory, problem_id)
    assert (row.state, row.snoozed_until, row.action) == (
        ProblemState.SNOOZED,
        NOW + WAIT_FOR,
        None,
    )
    assert services.radarr_fake.calls == []


async def test_searching_again(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    film = await add_title(session_factory, "Past Lives")
    series = await add_title(session_factory, "Shōgun", TitleKind.SERIES)
    film_problem = await add_problem(
        session_factory, ProblemKind.NOT_FOUND, {"service": "radarr", "item_id": 30}, title_id=film
    )
    series_problem = await add_problem(
        session_factory,
        ProblemKind.NOT_FOUND,
        {"service": "sonarr", "item_id": 7, "seasons": [1, 2]},
        title_id=series,
    )

    await actions.run(film_problem, Option.SEARCH, actor="user:alex", who="alex")
    await actions.run(series_problem, Option.SEARCH, actor="user:alex", who="alex")

    assert services.radarr_fake.made("search_movies") == [[30]]
    assert services.sonarr_fake.made("search_season") == [(7, 1), (7, 2)]
    messages = [event.message for event in await action_events(session_factory)]
    assert messages == [
        "alex hat Radarr erneut nach „Past Lives“ suchen lassen",
        "alex hat Sonarr erneut nach „Shōgun“ suchen lassen",
    ]


async def test_jellyfin_scans_and_bazarr_searches(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Fallen Leaves")
    scan = await add_problem(
        session_factory,
        ProblemKind.NOT_IN_JELLYFIN,
        {"service": "jellyfin", "title_kind": "movie"},
        title_id=title_id,
    )
    subtitles = await add_problem(
        session_factory,
        ProblemKind.SUBTITLES_MISSING,
        {"service": "bazarr", "item_id": 41, "title_kind": "movie", "languages": ["de"]},
        title_id=title_id,
    )

    await actions.run(scan, Option.SCAN_LIBRARY, actor="user:alex", who="alex")
    outcome = await actions.run(subtitles, Option.SEARCH_SUBTITLES, actor="user:alex", who="alex")

    assert services.jellyfin_fake.scans == 1
    assert services.bazarr_fake.calls == [("search_movie", 41)]
    assert outcome.sources == ("bazarr.subtitles",)
    assert [e.event_type for e in await action_events(session_factory)] == [
        "action.library_scanned",
        "action.subtitles_searched",
    ]


async def test_a_subtitle_is_picked_by_hand(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    title_id = await add_title(session_factory, "Fallen Leaves")
    problem_id = await add_problem(
        session_factory,
        ProblemKind.SUBTITLES_MISSING,
        {"service": "bazarr", "item_id": 41, "title_kind": "movie", "languages": ["de"]},
        title_id=title_id,
    )
    services.bazarr_fake.found = [
        SubtitleCandidate(
            provider="opensubtitlescom",
            language=SubtitleLanguage(code="de", forced=True),
            score=0.93,
            handle="short-lived-handle",
        )
    ]

    (offered,) = await actions.subtitles(problem_id)
    await actions.run(
        problem_id,
        Option.PICK_SUBTITLES,
        actor="user:alex",
        who="alex",
        choice=Choice(subtitle_id=offered.id),
    )

    assert offered.language == "de:forced"
    assert "short-lived-handle" not in repr(offered)
    assert services.bazarr_fake.calls == [("download", (41, "short-lived-handle"))]
    (event,) = await action_events(session_factory)
    assert event.message == (
        "alex hat für „Fallen Leaves“ Untertitel (de:forced) von opensubtitlescom geladen"
    )


async def test_checking_a_service_again_changes_nothing_by_itself(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        radarr = Connection(
            kind=ServiceKind.RADARR,
            name="Radarr",
            base_url="http://radarr",
            webhook_secret="unused",
            state=ConnectionState.DOWN,
        )
        session.add(radarr)
        await session.commit()
    problem_id = await add_problem(
        session_factory,
        ProblemKind.SERVICE,
        {"subject": "connection", "service": "radarr", "name": "Radarr", "state": "down"},
    )
    async with session_factory() as session:
        row = await session.get(Problem, problem_id)
        assert row is not None
        row.connection_id = radarr.id
        await session.commit()
    services.check_state = ConnectionState.DOWN

    outcome = await actions.run(problem_id, Option.CHECK_SERVICE, actor="user:alex", who="alex")

    assert (outcome.ok, outcome.message) == (False, "still failing: refused")
    assert services.checks == [radarr.id]
    # The check writes connection.up or connection.down itself; nothing is "being done".
    assert await action_events(session_factory) == []
    row = await load(session_factory, problem_id)
    assert (row.action, row.decided_by) == (None, "user:alex")


async def test_a_blocked_indexer_is_tested_again(
    actions: Actions,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    problem_id = await add_problem(
        session_factory,
        ProblemKind.SERVICE,
        {"subject": "indexer", "service": "prowlarr", "indexer_id": 3, "indexer": "Usenet Indexer"},
    )
    services.prowlarr_fake.listed = [
        IndexerInfo(id=3, name="Usenet Indexer", protocol=IndexerProtocol.USENET, enabled=True)
    ]
    services.prowlarr_fake.passes = False

    outcome = await actions.run(problem_id, Option.TEST_INDEXER, actor="user:alex", who="alex")

    assert (outcome.ok, outcome.ask_services) == (False, True)
    assert services.prowlarr_fake.tested == [3]
    (event,) = await action_events(session_factory)
    assert event.message == (
        "alex hat den Indexer „Usenet Indexer“ in Prowlarr testen lassen: nicht bestanden"
    )
    assert event.data["messages"] == ["Unable to connect to indexer"]
