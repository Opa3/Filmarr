"""Deleting seasons over the API: ``/api/v1/deletions`` with ``seasons``."""

import httpx
import pytest
from fastapi import FastAPI

from filmarr.core.problems.deletion import Deletions
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.managers.base import EpisodeFile, Season, Series
from tests.problems.fakes import FakeServices
from tests.problems.test_deletion import GB, add_title

DELETIONS = "/api/v1/deletions"


@pytest.fixture
async def services(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeServices:
    await app.state.job_worker.stop()
    fake = FakeServices()
    fake.sonarr_fake.shows[5] = Series(
        id=5,
        title="Dark",
        seasons=(
            Season(season_number=1, episode_file_count=10, size_on_disk_bytes=36 * GB),
            Season(season_number=2, episode_file_count=8, size_on_disk_bytes=42 * GB),
        ),
        episode_file_count=18,
        size_on_disk_bytes=78 * GB,
        path="/tv/Dark",
    )
    fake.sonarr_fake.files = [
        EpisodeFile(id=season * 100 + episode, series_id=5, season_number=season)
        for season, episodes in ((1, 10), (2, 8))
        for episode in range(1, episodes + 1)
    ]
    deletions = Deletions(app.state.session_factory, fake)
    monkeypatch.setattr("filmarr.api.v1.deletions.get_deletions", lambda context: deletions)
    return fake


async def test_a_season_is_planned_and_deleted(
    app: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    title_id = await add_title(app.state.session_factory, "Dark", TitleKind.SERIES, 5)

    planned = await client.post(
        f"{DELETIONS}/plan", json={"title_id": title_id, "files": True, "seasons": [1]}
    )
    assert planned.status_code == 200, planned.text
    plan = planned.json()
    assert (plan["seasons"], plan["size_bytes"], plan["file_count"]) == ([1], 36 * GB, 10)

    done = await client.post(
        DELETIONS,
        json={"title_id": title_id, "files": True, "seasons": [1], "confirm": plan["confirm"]},
    )

    assert done.status_code == 200, done.text
    assert done.json() == {"title_id": title_id, "service": "sonarr", "files": True, "seasons": [1]}
    assert services.sonarr_fake.made("set_season_monitored") == [(5, 1, False)]
    assert {file.season_number for file in services.sonarr_fake.files} == {2}


async def test_a_whole_plan_still_has_no_seasons(
    app: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    title_id = await add_title(app.state.session_factory, "Dark", TitleKind.SERIES, 5)

    planned = await client.post(f"{DELETIONS}/plan", json={"title_id": title_id, "files": True})

    assert planned.status_code == 200, planned.text
    assert (planned.json()["seasons"], planned.json()["size_bytes"]) == ([], 78 * GB)


async def test_seasons_without_their_files_or_unknown_ones_are_refused(
    app: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    title_id = await add_title(app.state.session_factory, "Dark", TitleKind.SERIES, 5)

    without_files = await client.post(
        f"{DELETIONS}/plan", json={"title_id": title_id, "files": False, "seasons": [1]}
    )
    negative = await client.post(
        f"{DELETIONS}/plan", json={"title_id": title_id, "files": True, "seasons": [-1]}
    )
    unknown = await client.post(
        f"{DELETIONS}/plan", json={"title_id": title_id, "files": True, "seasons": [7]}
    )

    assert without_files.status_code == negative.status_code == 422
    assert unknown.status_code == 404
    assert unknown.json()["detail"]["code"] == "unknown_season"
    assert services.sonarr_fake.calls == []
