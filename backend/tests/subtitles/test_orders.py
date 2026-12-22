"""The orders of the page and of Hermes (FP-16): what goes to Bazarr, and what stays in the
history."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.subtitles.desk import SubtitleError, Target, parse_language
from filmarr.core.subtitles.orders import MAX_EPISODES, Search, Subtitles
from filmarr.db.models.events import Event
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.subtitles.base import SubtitleCandidate, SubtitleLanguage
from tests.subtitles.fakes import FORCED, GERMAN, NOW, FakeServices, episode
from tests.subtitles.support import Library, add_library


@pytest.fixture
async def library(session_factory: async_sessionmaker[AsyncSession]) -> Library:
    return await add_library(session_factory)


@pytest.fixture
def services(library: Library) -> FakeServices:
    return FakeServices(ids=library.ids)


@pytest.fixture
def subtitles(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices
) -> Subtitles:
    return Subtitles(session_factory, services, clock=lambda: NOW)


async def actions(session_factory: async_sessionmaker[AsyncSession]) -> list[Event]:
    async with session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type.like("action.%")).order_by(Event.id)
        )
        return list(found.all())


def hit(handle: str = "short-lived-handle", **fields: object) -> SubtitleCandidate:
    return SubtitleCandidate.model_validate(
        {"provider": "opensubtitlescom", "language": GERMAN, "score": 0.93, "handle": handle}
        | fields
    )


async def test_a_film_is_searched_as_a_whole(
    subtitles: Subtitles,
    services: FakeServices,
    library: Library,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    searched = await subtitles.search(Search(TitleKind.MOVIE, 41), actor="user:alex", who="alex")

    assert services.bazarr_fake.calls == [("search_movie", (41, None))]
    assert (searched.name, searched.title_id, searched.languages) == (
        "Fallen Leaves",
        library.film,
        ("de",),
    )
    (event,) = await actions(session_factory)
    assert event.event_type == "action.subtitles_searched"
    assert event.actor == "user:alex"
    assert event.title_id == library.film
    assert event.connection_id == library.bazarr
    assert (
        event.message
        == "alex hat Bazarr die fehlenden Untertitel für „Fallen Leaves“ suchen lassen"
    )
    assert event.data["service"] == "bazarr"
    assert event.data["languages"] == ["de"]
    assert "problem_id" not in event.data


async def test_a_film_can_be_searched_in_one_language(
    subtitles: Subtitles, services: FakeServices, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await subtitles.search(
        Search(TitleKind.MOVIE, 41, language="en:hi"), actor="hermes", who="Hermes"
    )

    [(_, (radarr_id, language))] = services.bazarr_fake.calls
    assert radarr_id == 41
    assert language == SubtitleLanguage(code="en", hearing_impaired=True)
    (event,) = await actions(session_factory)
    assert event.message == "Hermes hat Bazarr Untertitel (en:hi) für „Fallen Leaves“ suchen lassen"
    assert event.data["language"] == "en:hi"


async def test_a_whole_series_is_one_order(subtitles: Subtitles, services: FakeServices) -> None:
    searched = await subtitles.search(Search(TitleKind.SERIES, 3), actor="user:alex", who="alex")

    assert services.bazarr_fake.calls == [("search_series", 3)]
    assert searched.episodes == ()
    assert searched.languages == ("en:forced", "de")


async def test_a_season_is_searched_episode_by_episode_where_something_is_missing(
    subtitles: Subtitles,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    searched = await subtitles.search(
        Search(TitleKind.SERIES, 3, season=1), actor="user:alex", who="alex"
    )

    # Episode 4 misses nothing; season 2 is not part of it.
    assert services.bazarr_fake.calls == [
        ("search_episode", (30101, None)),
        ("search_episode", (30102, None)),
        ("search_episode", (30103, None)),
    ]
    assert searched.episodes == ((1, 1), (1, 2), (1, 3))
    assert searched.languages == ("en:forced", "de")
    (event,) = await actions(session_factory)
    assert event.message == (
        "alex hat Bazarr die fehlenden Untertitel für „Shōgun“ (Staffel 1, 3 Folgen) suchen lassen"
    )
    assert (event.data["seasons"], event.data["episodes"]) == ([1], 3)


async def test_a_language_narrows_the_episodes_of_a_series(
    subtitles: Subtitles, services: FakeServices
) -> None:
    searched = await subtitles.search(
        Search(TitleKind.SERIES, 3, language="de"), actor="user:alex", who="alex"
    )

    assert [args[0] for _, args in services.bazarr_fake.calls] == [30103, 30201]
    assert all(args[1] == GERMAN for _, args in services.bazarr_fake.calls)
    assert searched.episodes == ((1, 3), (2, 1))


async def test_an_episode_named_on_its_own_is_searched_whatever_it_misses(
    subtitles: Subtitles,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    by_number = await subtitles.search(
        Search(TitleKind.SERIES, 3, season=1, episode=4), actor="user:alex", who="alex"
    )
    by_id = await subtitles.search(
        Search(TitleKind.SERIES, 3, episode_id=30103, language="en:forced"),
        actor="user:alex",
        who="alex",
    )

    assert services.bazarr_fake.calls == [
        ("search_episode", (30104, None)),
        ("search_episode", (30103, FORCED)),
    ]
    assert (by_number.episodes, by_id.episodes) == (((1, 4),), ((1, 3),))
    first, second = await actions(session_factory)
    assert first.message == (
        "alex hat Bazarr die fehlenden Untertitel für „Shōgun“ S01E04 suchen lassen"
    )
    assert (first.data["season"], first.data["episode"]) == (1, 4)
    assert (
        second.message == "alex hat Bazarr Untertitel (en:forced) für „Shōgun“ S01E03 suchen lassen"
    )


async def test_what_cannot_be_searched_is_said_and_not_ordered(
    subtitles: Subtitles, services: FakeServices
) -> None:
    with pytest.raises(SubtitleError) as nothing:
        await subtitles.search(
            Search(TitleKind.SERIES, 3, season=2, language="en:forced"), actor="x", who="x"
        )
    with pytest.raises(SubtitleError) as unknown_episode:
        await subtitles.search(Search(TitleKind.SERIES, 3, season=1, episode=9), actor="x", who="x")
    with pytest.raises(SubtitleError) as unknown_series:
        await subtitles.search(Search(TitleKind.SERIES, 8, season=1), actor="x", who="x")
    with pytest.raises(SubtitleError) as bad_language:
        await subtitles.search(Search(TitleKind.MOVIE, 41, language="german"), actor="x", who="x")

    assert nothing.value.code == "nothing_missing"
    assert unknown_episode.value.code == "gone"
    assert unknown_series.value.code == "gone"
    assert bad_language.value.code == "invalid"
    assert services.bazarr_fake.calls == []


async def test_a_long_series_gets_at_most_fifty_orders(
    subtitles: Subtitles, services: FakeServices
) -> None:
    services.bazarr_fake.every_episode = [
        episode(number, 1, GERMAN) for number in range(1, MAX_EPISODES + 8)
    ]

    searched = await subtitles.search(
        Search(TitleKind.SERIES, 3, language="de"), actor="user:alex", who="alex"
    )

    assert len(services.bazarr_fake.calls) == MAX_EPISODES
    assert searched.left_out == 7


async def test_bazarr_saying_no_is_passed_on_with_its_words(
    subtitles: Subtitles,
    services: FakeServices,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.bazarr_fake.refuse = "All providers are throttled"

    with pytest.raises(SubtitleError) as refused:
        await subtitles.search(Search(TitleKind.MOVIE, 41), actor="user:alex", who="alex")

    assert refused.value.code == "refused"
    assert refused.value.reason == "All providers are throttled"
    assert await actions(session_factory) == []


async def test_without_bazarr_nothing_is_asked(
    subtitles: Subtitles, services: FakeServices
) -> None:
    services.missing.add(ServiceKind.BAZARR)

    with pytest.raises(SubtitleError) as missing:
        await subtitles.state()

    assert missing.value.code == "no_connection"


async def test_a_hit_for_an_episode_is_loaded_by_hand(
    subtitles: Subtitles,
    services: FakeServices,
    library: Library,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    services.bazarr_fake.found = [hit(language=FORCED)]

    (offered,) = await subtitles.candidates(Target.episode(30103))
    picked = await subtitles.pick(Target.episode(30103), offered.id, actor="user:alex", who="alex")

    assert "short-lived-handle" not in repr(offered)
    assert (offered.language, offered.forced, offered.hearing_impaired) == (
        "en:forced",
        True,
        False,
    )
    assert services.bazarr_fake.calls == [("download_episode", (30103, "short-lived-handle"))]
    assert (picked.name, picked.title_id, picked.episode) == ("Shōgun", library.series, (1, 3))
    (event,) = await actions(session_factory)
    assert event.event_type == "action.subtitle_downloaded"
    assert event.message == (
        "alex hat für „Shōgun“ S01E03 Untertitel (en:forced) von opensubtitlescom geladen"
    )
    assert event.data["provider"] == "opensubtitlescom"


async def test_a_hit_counts_only_for_what_it_was_offered_for(
    subtitles: Subtitles, services: FakeServices
) -> None:
    services.bazarr_fake.found = [hit()]
    (offered,) = await subtitles.candidates(Target.movie(41))

    with pytest.raises(SubtitleError) as elsewhere:
        await subtitles.pick(Target.episode(30103), offered.id, actor="x", who="x")
    with pytest.raises(SubtitleError) as from_an_intervention:
        await subtitles.desk.load("problem:1", Target.movie(41), offered.id)
    with pytest.raises(SubtitleError) as series:
        await subtitles.candidates(Target.series(3))

    assert elsewhere.value.code == "expired"
    assert from_an_intervention.value.code == "expired"
    assert series.value.code == "invalid"
    assert services.bazarr_fake.calls == []


async def test_a_hit_is_forgotten_after_thirty_minutes(
    session_factory: async_sessionmaker[AsyncSession], services: FakeServices
) -> None:
    now = [NOW]
    subtitles = Subtitles(session_factory, services, clock=lambda: now[0])
    services.bazarr_fake.found = [hit()]
    (offered,) = await subtitles.candidates(Target.movie(41))

    now[0] = NOW.replace(minute=31)
    with pytest.raises(SubtitleError) as late:
        await subtitles.pick(Target.movie(41), offered.id, actor="x", who="x")

    assert late.value.code == "expired"


async def test_lifting_the_blocks_names_the_providers_that_were_blocked(
    subtitles: Subtitles,
    services: FakeServices,
    library: Library,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    blocked = await subtitles.reset_providers(actor="user:alex", who="alex")

    assert blocked == ("addic7ed",)
    assert services.bazarr_fake.calls == [("reset_providers", None)]
    (event,) = await actions(session_factory)
    assert event.event_type == "action.subtitle_providers_reset"
    assert event.message == (
        "alex hat in Bazarr die Sperren der Untertitel-Anbieter aufgehoben (addic7ed)"
    )
    assert event.connection_id == library.bazarr


async def test_episodes_that_miss_something_come_first_season_first(
    subtitles: Subtitles,
) -> None:
    found = await subtitles.episodes(3)

    assert [(e.season, e.episode, e.missing) for e in found] == [
        (1, 1, ("en:forced",)),
        (1, 2, ("en:forced",)),
        (1, 3, ("de", "en:forced")),
        (2, 1, ("de",)),
    ]
    assert found[0].present == ("en",)


def test_languages_are_read_as_filmarr_writes_them() -> None:
    assert parse_language("DE") == SubtitleLanguage(code="de")
    assert parse_language("en:forced").forced
    assert parse_language("en:hi").hearing_impaired
    for wrong in ("", "de:sdh", "d", "deutsch", "1e"):
        with pytest.raises(SubtitleError):
            parse_language(wrong)
