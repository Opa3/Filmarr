"""The blocklists of Radarr and Sonarr through the API."""

from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI

from filmarr.api.v1 import blocklist as blocklist_api
from filmarr.core.problems.blocklist import BlockedReleases
from filmarr.integrations.managers.base import BlocklistEntry, DownloadProtocol, Quality
from tests.problems.fakes import NOW, FakeServices

BLOCKLIST = "/api/v1/blocklist"


@pytest.fixture
def services(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeServices:
    fake = FakeServices()
    blocked = BlockedReleases(app.state.session_factory, fake)
    monkeypatch.setattr(blocklist_api, "_releases", lambda context: blocked)
    return fake


async def test_without_a_connection_nothing_is_blocked(client: httpx.AsyncClient) -> None:
    listed = await client.get(BLOCKLIST)
    gone = await client.delete(f"{BLOCKLIST}/radarr/1")
    other = await client.delete(f"{BLOCKLIST}/bazarr/1")

    assert listed.json() == {"items": [], "failed": [], "more": []}
    assert (gone.status_code, gone.json()["detail"]["code"]) == (409, "no_connection")
    assert other.status_code == 422


async def test_a_blocked_release_is_let_go(
    client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.radarr_fake.blocked = [
        BlocklistEntry(
            id=12,
            source_title="Film.2023-BAD",
            date=NOW - timedelta(days=1),
            movie_id=21,
            protocol=DownloadProtocol.USENET,
            indexer="Indexer",
            message="Manually marked as failed",
            quality=Quality(id=3, name="WEBDL-1080p"),
        )
    ]
    services.sonarr_fake.refuse = {"blocklist"}

    listed = await client.get(BLOCKLIST)
    assert listed.json() == {
        "items": [
            {
                "service": "radarr",
                "id": 12,
                "release": "Film.2023-BAD",
                "title": None,
                "blocked_at": "2026-12-09T12:00:00Z",
                "message": "Manually marked as failed",
                "indexer": "Indexer",
                "protocol": "usenet",
                "quality": "WEBDL-1080p",
            }
        ],
        "failed": [{"service": "sonarr", "code": "unreachable"}],
        "more": [],
    }

    lifted = await client.delete(f"{BLOCKLIST}/radarr/12")
    assert (lifted.status_code, lifted.content) == (204, b"")
    again = await client.delete(f"{BLOCKLIST}/radarr/12")
    assert (again.status_code, again.json()["detail"]["code"]) == (404, "unknown_entry")
    away = await client.delete(f"{BLOCKLIST}/sonarr/1")
    assert (away.status_code, away.json()["detail"]["code"]) == (502, "unreachable")

    events = (await client.get("/api/v1/events", params={"event_type": "action."})).json()
    assert "Film.2023-BAD" in str(events)
