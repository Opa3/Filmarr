"""Bazarr of the demo world answers what the page "Untertitel" reads, and refuses changes."""

import pytest

from filmarr.demo import DemoWorld
from filmarr.demo.adapters import adapter_for
from filmarr.integrations.base import IntegrationResponseError, ServiceKind
from filmarr.integrations.subtitles.base import SubtitleManager


@pytest.fixture
def bazarr() -> SubtitleManager:
    return adapter_for(ServiceKind.BAZARR, DemoWorld())  # type: ignore[return-value]


async def test_one_provider_is_blocked(bazarr: SubtitleManager) -> None:
    providers = await bazarr.providers()

    assert [p.name for p in providers if not p.ok] == ["addic7ed"]
    assert all(p.blocked_until for p in providers if not p.ok)
    assert await bazarr.jobs()


async def test_the_episodes_of_shogun_agree_with_what_is_wanted(bazarr: SubtitleManager) -> None:
    wanted = (await bazarr.wanted_episodes(page_size=50)).items
    episodes = await bazarr.episodes(3)

    gaps = {e.sonarr_episode_id: e.missing for e in episodes if e.missing}
    assert gaps == {w.sonarr_episode_id: w.missing for w in wanted}
    assert len(episodes) == 10
    assert await bazarr.episode(30103) == next(e for e in episodes if e.episode == 3)


async def test_a_search_by_hand_finds_hits_but_loading_is_refused(
    bazarr: SubtitleManager,
) -> None:
    hits = await bazarr.find_episode_subtitles(30103)
    film = await bazarr.find_movie_subtitles(2)

    assert [hit.score for hit in hits] == sorted((hit.score for hit in hits), reverse=True)
    assert {hit.language.code for hit in hits} == {"de", "en"}
    assert film and film[0].release_names[0].startswith("Blade.Runner.2049")
    with pytest.raises(IntegrationResponseError):
        await bazarr.download_movie_subtitle(2, film[0])
    with pytest.raises(IntegrationResponseError):
        await bazarr.search_movie(2)
