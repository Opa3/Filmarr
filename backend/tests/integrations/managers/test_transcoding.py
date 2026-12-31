"""What converting big files needs of Radarr and Sonarr: a profile that stops at the target,
reading a folder again, the quality of a file and the monitoring of episodes."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers import radarr as radarr_module
from filmarr.integrations.managers import sonarr as sonarr_module
from filmarr.integrations.managers.base import Quality
from filmarr.integrations.managers.profiles import capped_profile
from filmarr.integrations.managers.radarr import Radarr
from filmarr.integrations.managers.sonarr import Sonarr
from tests.integrations.managers.support import FakeArr, connection, fixture


@pytest.fixture
def radarr_api() -> FakeArr:
    return FakeArr(ServiceKind.RADARR)


@pytest.fixture
async def radarr(radarr_api: FakeArr) -> AsyncIterator[Radarr]:
    config = connection(ServiceKind.RADARR)
    async with radarr_module.build(config, transport=radarr_api.transport) as adapter:
        yield adapter


@pytest.fixture
def sonarr_api() -> FakeArr:
    return FakeArr(ServiceKind.SONARR)


@pytest.fixture
async def sonarr(sonarr_api: FakeArr) -> AsyncIterator[Sonarr]:
    config = connection(ServiceKind.SONARR)
    async with sonarr_module.build(config, transport=sonarr_api.transport) as adapter:
        yield adapter


def everything(profile_id: int = 4, name: str = "Ultra-HD") -> dict[str, Any]:
    """A profile that allows every quality Radarr knows."""
    items = fixture(ServiceKind.RADARR, "qualityprofile_schema")["items"]
    for item in items:
        item["allowed"] = True
    top = items[-1]
    return {
        "id": profile_id,
        "name": name,
        "upgradeAllowed": True,
        "cutoff": top["quality"]["id"] if top.get("quality") else top["id"],
        "items": items,
    }


def allowed_lines(profile: dict[str, Any]) -> set[int]:
    lines = set()
    for item in profile["items"]:
        if not item["allowed"]:
            continue
        for entry in [item, *item.get("items", [])]:
            if entry.get("quality"):
                lines.add(entry["quality"].get("resolution", 0))
    return lines


def test_a_capped_copy_allows_nothing_above_the_target_and_keeps_the_order() -> None:
    profile = everything()

    capped = capped_profile(profile, 1080)

    assert capped is not None
    assert capped["name"] == "Ultra-HD (max 1080p)"
    assert "id" not in capped
    assert max(allowed_lines(capped)) == 1080
    qualities = [
        entry["quality"]["name"]
        for item in capped["items"]
        for entry in [item, *item.get("items", [])]
        if entry.get("quality")
    ]
    assert "Remux-2160p" in qualities  # still there: a file of it counts as better
    allowed = {
        item["quality"]["id"] if item.get("quality") else item["id"]
        for item in capped["items"]
        if item["allowed"]
    }
    assert capped["cutoff"] in allowed


def test_a_profile_that_stops_below_needs_no_copy() -> None:
    profile = everything()
    for item in profile["items"]:
        if any(
            entry.get("quality", {}).get("resolution", 0) > 1080
            for entry in [item, *item.get("items", [])]
        ):
            item["allowed"] = False

    assert capped_profile(profile, 1080) is None


async def test_the_copy_is_made_once_and_reused(radarr_api: FakeArr, radarr: Radarr) -> None:
    profile = everything()
    made: list[dict[str, Any]] = []

    def create(request: httpx.Request) -> httpx.Response:
        body = __import__("json").loads(request.content)
        made.append(body | {"id": 12})
        return httpx.Response(201, json=made[-1])

    radarr_api.on("GET", "/qualityprofile/4", profile)
    radarr_api.on("GET", "/qualityprofile", lambda _: httpx.Response(200, json=[profile, *made]))
    radarr_api.on("POST", "/qualityprofile", create)

    assert await radarr.cap_quality_profile(4, 1080) == 12
    assert await radarr.cap_quality_profile(4, 1080) == 12
    assert len(made) == 1
    assert made[0]["name"] == "Ultra-HD (max 1080p)"


async def test_the_files_are_read_again_and_get_their_quality_back(
    radarr_api: FakeArr, radarr: Radarr, sonarr_api: FakeArr, sonarr: Sonarr
) -> None:
    radarr_api.on("POST", "/command", {"id": 1, "name": "RescanMovie", "status": "queued"})
    sonarr_api.on("POST", "/command", {"id": 2, "name": "RescanSeries", "status": "queued"})

    await radarr.rescan(7)
    await sonarr.rescan(9)

    assert radarr_api.body() == {"name": "RescanMovie", "movieId": 7}
    assert sonarr_api.body() == {"name": "RescanSeries", "seriesId": 9}

    radarr_api.on("GET", "/moviefile/3", {"id": 3, "movieId": 7, "quality": {}})
    radarr_api.on("PUT", "/moviefile/3", status=202)
    quality = Quality(id=31, name="Remux-2160p", source="bluray", resolution=2160, modifier="remux")

    await radarr.set_file_quality(3, quality)

    sent = radarr_api.body()
    assert sent["movieId"] == 7
    assert sent["quality"]["quality"]["name"] == "Remux-2160p"


async def test_episodes_get_their_monitoring_back(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    sonarr_api.on("PUT", "/episode/monitor", status=202)

    await sonarr.set_episodes_monitored([4, 5], monitored=True)

    assert sonarr_api.body() == {"episodeIds": [4, 5], "monitored": True}
    with pytest.raises(ValueError, match="at least one"):
        await sonarr.set_episodes_monitored([], monitored=True)
