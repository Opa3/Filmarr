"""The tool ``search_subtitles`` of Hermes (core/hermes/subtitles.py), over the fake Bazarr."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.crypto import SecretCipher
from filmarr.core.hermes import HermesTools, ToolError
from filmarr.core.hermes.subtitles import SubtitleTools, language_name
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.hermes import HermesLanguage
from filmarr.core.subtitles.orders import Subtitles
from filmarr.db.models.events import Event
from filmarr.db.models.titles import SubtitleState
from filmarr.integrations.base import ServiceKind
from tests.subtitles.fakes import FORCED, GERMAN, NOW, FakeServices
from tests.subtitles.support import Library, add_library


class NoServices:
    """The search tool talks to Bazarr through the orders, nothing else."""

    def _none(self) -> AbstractAsyncContextManager[Any]:
        return _missing()

    seerr = radarr = sonarr = jellyfin = _none


@asynccontextmanager
async def _missing() -> AsyncIterator[Any]:
    raise LookupError("not connected")
    yield  # pragma: no cover


@pytest.fixture
async def library(session_factory: async_sessionmaker[AsyncSession]) -> Library:
    return await add_library(session_factory)


@pytest.fixture
def services(library: Library) -> FakeServices:
    return FakeServices(ids=library.ids)


@pytest.fixture
async def store(session_factory: async_sessionmaker[AsyncSession], tmp_path: Path) -> SettingsStore:
    store = SettingsStore(session_factory, SecretCipher.load_or_create(tmp_path / "secret.key"))
    await store.load()
    return store


@pytest.fixture
def rechecks() -> list[str]:
    return []


@pytest.fixture
def tools(
    session_factory: async_sessionmaker[AsyncSession],
    store: SettingsStore,
    services: FakeServices,
    rechecks: list[str],
) -> HermesTools:
    orders = Subtitles(session_factory, services, clock=lambda: NOW)

    async def after() -> None:
        rechecks.append("recheck")

    return HermesTools(
        session_factory=session_factory,
        settings_store=store,
        services=NoServices,
        subtitles=SubtitleTools(
            session_factory=session_factory,
            settings_store=store,
            services=NoServices,
            subtitles=lambda: orders,
            after=after,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    )


async def searched(session_factory: async_sessionmaker[AsyncSession]) -> list[Event]:
    async with session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type == "action.subtitles_searched")
        )
        return list(found.all())


async def test_the_tool_is_there_without_a_switch(tools: HermesTools) -> None:
    spec = next(spec for spec in tools.available() if spec.name == "search_subtitles")

    assert spec.switch is None
    assert spec.read_only is False
    assert spec.destructive is False


async def test_without_the_orders_the_tool_is_not_offered(
    session_factory: async_sessionmaker[AsyncSession], store: SettingsStore
) -> None:
    bare = HermesTools(session_factory=session_factory, settings_store=store, services=NoServices)

    assert "search_subtitles" not in {spec.name for spec in bare.available()}
    with pytest.raises(ToolError, match="Unknown tool"):
        await bare.call("search_subtitles", {"query": "Fallen Leaves"})


async def test_a_film_is_searched_by_its_name(
    tools: HermesTools,
    services: FakeServices,
    library: Library,
    rechecks: list[str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    answer = await tools.call("search_subtitles", {"query": "Fallen Leaves"})

    assert services.bazarr_fake.calls == [("search_movie", (41, None))]
    assert answer["result"] == "searching"
    assert answer["title_id"] == library.film
    assert answer["languages"] == ["de"]
    assert answer["text"] == (
        "Bazarr sucht für „Fallen Leaves“ (Film, 2023) Untertitel: Deutsch. Sie kommen meist "
        "in ein paar Minuten; Filmarr schaut in zwei Minuten wieder nach."
    )
    assert "episodes" not in answer
    assert rechecks == ["recheck"]
    [event] = await searched(session_factory)
    assert event.actor == "hermes"
    assert event.title_id == library.film
    assert event.message == (
        "Hermes hat Bazarr die fehlenden Untertitel für „Fallen Leaves“ suchen lassen"
    )


async def test_a_season_is_searched_episode_by_episode(
    tools: HermesTools, services: FakeServices, library: Library
) -> None:
    answer = await tools.call("search_subtitles", {"title_id": library.series, "season": 1})

    assert [call[0] for call in services.bazarr_fake.calls] == ["search_episode"] * 3
    assert answer["episodes"] == ["S01E01", "S01E02", "S01E03"]
    assert answer["languages"] == ["en:forced", "de"]
    assert answer["text"].startswith(
        "Bazarr sucht für 3 Folgen von „Shōgun“ (Serie, 2024) Untertitel: "
        "Englisch (erzwungen) und Deutsch."
    )


async def test_one_episode_in_one_language(
    tools: HermesTools, services: FakeServices, library: Library
) -> None:
    answer = await tools.call(
        "search_subtitles",
        {"title_id": library.series, "season": 1, "episode": 4, "language": "en:forced"},
    )

    assert services.bazarr_fake.calls == [("search_episode", (30_104, FORCED))]
    assert answer["episodes"] == ["S01E04"]
    assert answer["text"].startswith(
        "Bazarr sucht für „Shōgun“ (Serie, 2024) S01E04 Untertitel: Englisch (erzwungen)."
    )


async def test_a_language_is_searched_even_when_nothing_is_missing(
    tools: HermesTools,
    services: FakeServices,
    library: Library,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        state = await session.scalar(
            select(SubtitleState).where(SubtitleState.title_id == library.film)
        )
        assert state is not None
        state.missing = []
        await session.commit()

    nothing = await tools.call("search_subtitles", {"title_id": library.film})
    asked = await tools.call("search_subtitles", {"title_id": library.film, "language": "de"})

    assert nothing["result"] == "nothing_missing"
    assert nothing["text"].startswith("Laut Bazarr fehlen für „Fallen Leaves“ (Film, 2023)")
    assert services.bazarr_fake.calls == [("search_movie", (41, GERMAN))]
    assert asked["result"] == "searching"


async def test_a_season_without_gaps_is_not_searched(
    tools: HermesTools, services: FakeServices, library: Library, rechecks: list[str]
) -> None:
    answer = await tools.call(
        "search_subtitles", {"title_id": library.series, "season": 2, "language": "en:forced"}
    )

    assert answer == {
        "result": "nothing_missing",
        "text": "Dort fehlen für „Shōgun“ (Serie, 2024) keine Untertitel.",
        "title_id": library.series,
    }
    assert services.bazarr_fake.calls == []
    assert rechecks == []


async def test_a_film_has_no_seasons(tools: HermesTools, library: Library) -> None:
    with pytest.raises(ToolError, match="ist ein Film"):
        await tools.call("search_subtitles", {"title_id": library.film, "season": 1})


@pytest.mark.parametrize(
    "arguments",
    [
        {"title_id": 1, "episode": 3},
        {"title_id": 1, "language": "German"},
        {"season": 1},
    ],
)
async def test_odd_arguments_are_refused(tools: HermesTools, arguments: dict[str, Any]) -> None:
    with pytest.raises(ToolError, match="Invalid arguments"):
        await tools.call("search_subtitles", arguments)


async def test_an_unknown_title_is_answered_like_get_status(tools: HermesTools) -> None:
    answer = await tools.call("search_subtitles", {"title_id": 9999})

    assert answer["result"] == "unknown"


async def test_bazarrs_refusal_is_passed_on(
    tools: HermesTools, services: FakeServices, library: Library, rechecks: list[str]
) -> None:
    services.bazarr_fake.refuse = "All providers are throttled"

    with pytest.raises(ToolError, match="Bazarr lehnt das ab: All providers are throttled"):
        await tools.call("search_subtitles", {"title_id": library.film})
    assert rechecks == []


async def test_without_bazarr(tools: HermesTools, services: FakeServices, library: Library) -> None:
    services.missing.add(ServiceKind.BAZARR)

    with pytest.raises(ToolError, match="Bazarr ist in Filmarr nicht verbunden"):
        await tools.call("search_subtitles", {"title_id": library.film})


async def test_in_english(tools: HermesTools, store: SettingsStore, library: Library) -> None:
    await store.update("hermes", {"language": "en"})

    answer = await tools.call(
        "search_subtitles", {"title_id": library.series, "season": 1, "episode": 3}
    )

    assert answer["text"].startswith(
        "Bazarr is searching subtitles for “Shōgun” (series, 2024) S01E03: "
        "German and English (forced)."
    )


def test_languages_by_name() -> None:
    assert language_name(HermesLanguage.DE, "en:hi") == "Englisch (für Hörgeschädigte)"
    assert language_name(HermesLanguage.EN, "de") == "German"
    assert language_name(HermesLanguage.DE, "pb") == "pb"
