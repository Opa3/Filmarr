"""What the demo world answers when somebody looks into an intervention (``demo/troubles.py``)."""

from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest

from filmarr.core.problems import replace
from filmarr.core.problems.detect import from_services
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.db.models.problems import ProblemKind
from filmarr.demo import DemoWorld, demo_base_url
from filmarr.demo.adapters import DemoRadarr, DemoSonarr, adapter_for
from filmarr.demo.troubles import ZONE_DOWNLOAD
from filmarr.integrations.base import ConnectionConfig, IntegrationResponseError, ServiceKind
from tests.sync.support import START


class DemoServices:
    """Every connection of the demo, as ``from_services`` asks for them."""

    def __init__(self, world: DemoWorld) -> None:
        self.world = world

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        number = list(ServiceKind).index(kind) + 1
        return ConnectionConfig(
            id=number, kind=kind, name=f"{kind.value} (Demo)", base_url=demo_base_url(kind)
        )

    def build(self, config: ConnectionConfig) -> AbstractAsyncContextManager[Any]:
        return adapter_for(config.kind, self.world, config.name)


async def test_the_demo_services_report_a_full_root_folder_and_a_blocked_indexer() -> None:
    findings = await from_services(DemoServices(DemoWorld.at(START)), ProblemSettings(), now=START)

    assert findings.errors == {}
    found = {
        candidate.data["subject"]: candidate
        for candidate in findings.candidates
        if candidate.kind is ProblemKind.SERVICE
    }
    assert set(found) == {"disk", "indexer"}
    assert found["disk"].data["path"] == "/tv"
    assert found["indexer"].data["indexer"] == "SlowNews"
    assert "429" in (found["indexer"].detail or "")


async def test_the_search_finds_hits_to_take_and_hits_rejected_with_a_reason() -> None:
    world = DemoWorld.at(START)

    films = await DemoRadarr(world).releases(6)
    season = await DemoSonarr(world).releases(series_id=1, season_number=2)

    assert [hit.approved for hit in films] == [True, True, False, False, False]
    assert all(hit.rejections for hit in films if not hit.approved)
    assert [hit.download_allowed for hit in films].count(False) == 1
    assert all(hit.title.startswith("The.Zone.of.Interest.2023.") for hit in films)
    assert all(hit.season_number == 2 and hit.full_season for hit in season)
    assert len({(hit.indexer_id, hit.guid) for hit in films}) == len(films)


async def test_the_stuck_import_holds_the_film_and_a_sample() -> None:
    world = DemoWorld.at(START)

    files = await DemoRadarr(world).import_candidates(ZONE_DOWNLOAD.lower())
    other = await DemoRadarr(world).import_candidates("SABnzbd_nzo_unknown")

    assert [file.size_bytes > 1024**3 for file in files] == [True, False]
    assert all(file.movie is not None and file.movie.id == 6 for file in files)
    assert other == []


async def test_a_decision_changes_nothing_in_the_demo() -> None:
    radarr = DemoRadarr(DemoWorld.at(START))

    with pytest.raises(IntegrationResponseError, match="not part of the demo world"):
        await radarr.grab("demo-release-1", 1)


async def test_the_reported_film_names_its_file_and_its_release() -> None:
    radarr = DemoRadarr(DemoWorld.at(START))

    found = replace.of_movie(await radarr.movie(8), await radarr.history_for_movie(8))

    assert found.file is not None and found.file.name == "Inception (2010).mkv"
    assert found.release == "Inception.2010.German.DL.1080p.BluRay.x264-DEMO"
    assert found.grab_id is not None


async def test_a_release_that_is_lifted_leaves_the_blocklist() -> None:
    world = DemoWorld.at(START)
    radarr, sonarr = DemoRadarr(world), DemoSonarr(world)

    assert [entry.id for entry in (await radarr.blocklist()).items] == [3, 2]
    await radarr.remove_from_blocklist([3])

    assert [entry.id for entry in (await radarr.blocklist()).items] == [2]
    assert (await sonarr.blocklist()).total == 1
