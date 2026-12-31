"""``/api/v1/transcoding``: where converting stands and the choices for a title."""

from datetime import UTC, datetime

import httpx
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.core.settings.sections.transcoding import TranscodingSettings
from filmarr.db.models.connections import ConnectionState
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleInstance, TitleKind
from filmarr.db.models.transcoding import TranscodeItem, TranscodeState
from filmarr.integrations.base import ServiceKind
from tests.hermes.support import store_connection


async def _film(app: FastAPI) -> int:
    """A converted-to-be film with one file, as the job would find it."""
    factory, cipher = app.state.session_factory, app.state.cipher
    radarr = await store_connection(factory, cipher, ServiceKind.RADARR, state=ConnectionState.OK)
    async with factory() as session:
        title = Title(kind=TitleKind.MOVIE, tmdb_id=438631, name="Dune")
        session.add(title)
        await session.flush()
        session.add(TitleInstance(title_id=title.id, connection_id=radarr.id, service_id=1))
        session.add(
            TranscodeItem(
                connection_id=radarr.id,
                title_id=title.id,
                kind=TitleKind.MOVIE,
                service_id=1,
                file_id=10,
                name="Dune",
                path="/data/movies/Dune/Dune.mkv",
                size_bytes=60_000_000_000,
                width=3840,
                height=1600,
                state=TranscodeState.WAITING,
                before={},
            )
        )
        session.add(
            TranscodeItem(
                connection_id=radarr.id,
                kind=TitleKind.MOVIE,
                service_id=2,
                file_id=20,
                name="Old",
                path="/data/movies/Old/Old.mkv",
                size_bytes=40_000_000_000,
                size_after=10_000_000_000,
                state=TranscodeState.DONE,
                finished_at=datetime(2026, 12, 20, tzinfo=UTC),
                before={},
            )
        )
        await session.commit()
        return title.id


async def test_switched_off_it_says_so_and_converts_nothing(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    title_id = await _film(app)

    overview = (await client.get("/api/v1/transcoding")).json()
    refused = await client.post(f"/api/v1/transcoding/titles/{title_id}/convert")

    assert (overview["enabled"], overview["tdarr"], overview["waiting"]) == (False, False, None)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "disabled"


async def test_the_overview_counts_the_files_and_the_room_gained(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _film(app)
    await app.state.settings_store.update(TranscodingSettings, {"enabled": True})

    overview = (await client.get("/api/v1/transcoding")).json()

    assert overview["counts"]["waiting"] == 1
    assert overview["counts"]["done"] == 1
    assert overview["open_bytes"] == 60_000_000_000
    assert overview["saved_bytes"] == 30_000_000_000
    open_files = (await client.get("/api/v1/transcoding/items")).json()
    assert [item["name"] for item in open_files["items"]] == ["Dune"]
    done = (await client.get("/api/v1/transcoding/items", params={"group": "done"})).json()
    assert (done["total"], done["items"][0]["name"]) == (1, "Old")


async def test_the_statistics_tell_what_was_gained(app: FastAPI, client: httpx.AsyncClient) -> None:
    await _film(app)

    answer = await client.get(
        "/api/v1/transcoding/stats", params={"period": "months", "tz": "Europe/Berlin"}
    )
    unknown = await client.get("/api/v1/transcoding/stats", params={"tz": "Mars/Olympus"})

    assert unknown.status_code == 422
    stats = answer.json()
    assert (stats["period"], stats["zone"], len(stats["buckets"])) == (
        "months",
        "Europe/Berlin",
        12,
    )
    assert stats["films"] == {
        "files": 1,
        "before_bytes": 40_000_000_000,
        "after_bytes": 10_000_000_000,
        "seconds": 0.0,
        "timed": 0,
    }
    assert stats["largest"] == [
        {
            "title_id": None,
            "kind": "movie",
            "name": "Old",
            "label": "",
            "before_bytes": 40_000_000_000,
            "after_bytes": 10_000_000_000,
        }
    ]
    assert (stats["open_files"], stats["open_bytes"], stats["expected_bytes"]) == (
        1,
        60_000_000_000,
        None,
    )


async def test_a_title_can_be_excluded_and_asked_for_again(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    title_id = await _film(app)
    await app.state.settings_store.update(TranscodingSettings, {"enabled": True})
    address = f"/api/v1/transcoding/titles/{title_id}"

    excluded = (await client.put(f"{address}/exclusion")).json()
    overview = (await client.get("/api/v1/transcoding")).json()

    assert excluded["excluded"] is True
    assert [item["excluded"] for item in excluded["items"]] == [True]
    assert (overview["counts"]["waiting"], overview["excluded"], overview["open_bytes"]) == (
        0,
        1,
        0,
    )

    again = (await client.delete(f"{address}/exclusion")).json()
    assert again["excluded"] is False

    item = again["items"][0]["id"]
    asked = await client.post(f"/api/v1/transcoding/items/{item}/convert")
    assert asked.status_code == 204
    assert (await client.get(address)).json()["items"][0]["requested"] is True
    async with app.state.session_factory() as session:
        asked_for = select(Event).where(Event.event_type == "transcoding.requested")
        events = list(await session.scalars(asked_for))
    assert [event.title_id for event in events] == [title_id]
    assert events[0].actor.startswith("user:")


async def test_unknown_titles_and_files_are_404(app: FastAPI, client: httpx.AsyncClient) -> None:
    await app.state.settings_store.update(TranscodingSettings, {"enabled": True})

    assert (await client.get("/api/v1/transcoding/titles/99")).status_code == 404
    assert (await client.put("/api/v1/transcoding/titles/99/exclusion")).status_code == 404
    assert (await client.post("/api/v1/transcoding/items/99/convert")).status_code == 404


async def test_the_overview_tells_the_limit_for_large_files(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    off = (await client.get("/api/v1/transcoding")).json()
    await app.state.settings_store.update(TranscodingSettings, {"large_files": True})
    on = (await client.get("/api/v1/transcoding")).json()

    assert (off["large_gb_per_hour"], on["large_gb_per_hour"]) == (0, 5)
