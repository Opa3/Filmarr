"""``GET /api/v1/links/titles``: what Filmarr has of films and series, for AudioARR's links
(``docs/buchvorlagen.md``)."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.db.models.connections import Connection
from filmarr.db.models.titles import LibraryItem, Title, TitleKind, TitleStatus
from filmarr.integrations.base import ServiceKind
from tests.hermes.support import store_connection

URL = "/api/v1/links/titles"
DUNE = 438631
DUNE_TWO = 693134
GAME_OF_THRONES = 1399

type Sessions = async_sessionmaker[AsyncSession]


async def add_title(
    app: FastAPI,
    name: str,
    tmdb_id: int,
    *,
    kind: TitleKind = TitleKind.MOVIE,
    status: TitleStatus = TitleStatus.AVAILABLE,
    jellyfin: str | None = None,
) -> int:
    sessions: Sessions = app.state.session_factory
    async with sessions() as session:
        title = Title(kind=kind, name=name, tmdb_id=tmdb_id, status=status)
        session.add(title)
        await session.flush()
        if jellyfin is not None:
            server = await session.scalar(
                select(Connection).where(Connection.kind == ServiceKind.JELLYFIN)
            )
            if server is None:
                server = Connection(
                    kind=ServiceKind.JELLYFIN,
                    name="J",
                    base_url="http://j",
                    webhook_secret="unused",
                )
                session.add(server)
                await session.flush()
            session.add(
                LibraryItem(
                    title_id=title.id,
                    connection_id=server.id,
                    item_id=f"item-{tmdb_id}",
                    kind=kind,
                    name=name,
                    url=jellyfin,
                )
            )
        await session.commit()
        return title.id


async def ask(client: httpx.AsyncClient, *keys: str) -> list[dict[str, Any]]:
    response = await client.get(URL, params={"tmdb": list(keys)})
    assert response.status_code == 200, response.text
    titles: list[dict[str, Any]] = response.json()["titles"]
    return titles


async def test_what_filmarr_has_of_each_asked_title(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    dune = await add_title(app, "Dune", DUNE, jellyfin="https://jf.test/web/#/details?id=dune")
    series = await add_title(
        app,
        "Game of Thrones",
        GAME_OF_THRONES,
        kind=TitleKind.SERIES,
        status=TitleStatus.PARTIAL,
        jellyfin="https://jf.test/web/#/details?id=got",
    )

    titles = await ask(client, f"movie:{DUNE}", f"tv:{GAME_OF_THRONES}", f"movie:{DUNE_TWO}")

    assert titles == [
        {
            "key": f"movie:{DUNE}",
            "kind": "movie",
            "tmdb_id": DUNE,
            "known": True,
            "title_id": dune,
            "name": "Dune",
            "status": "available",
            "available": True,
            "path": f"/titles/{dune}",
            "watch_url": "https://jf.test/web/#/details?id=dune",
            "request_url": None,
        },
        {
            "key": f"tv:{GAME_OF_THRONES}",
            "kind": "series",
            "tmdb_id": GAME_OF_THRONES,
            "known": True,
            "title_id": series,
            "name": "Game of Thrones",
            "status": "partial",
            "available": True,
            "path": f"/titles/{series}",
            "watch_url": "https://jf.test/web/#/details?id=got",
            "request_url": None,
        },
        {
            "key": f"movie:{DUNE_TWO}",
            "kind": "movie",
            "tmdb_id": DUNE_TWO,
            "known": False,
            "title_id": None,
            "name": None,
            "status": None,
            "available": False,
            "path": None,
            "watch_url": None,
            "request_url": None,
        },
    ]


async def test_a_film_and_a_series_with_the_same_number_are_two_titles(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    film = await add_title(app, "Film", 77)
    series = await add_title(app, "Serie", 77, kind=TitleKind.SERIES)

    titles = await ask(client, "tv:77", "movie:77")

    assert [(title["name"], title["title_id"]) for title in titles] == [
        ("Serie", series),
        ("Film", film),
    ]


@pytest.mark.parametrize(
    ("status", "available"),
    [
        (TitleStatus.AVAILABLE, True),
        (TitleStatus.COMPLETE, True),
        (TitleStatus.PARTIAL, True),
        (TitleStatus.DOWNLOADING, False),
    ],
)
async def test_what_has_files_can_be_watched_even_before_jellyfin_tells_where(
    client: httpx.AsyncClient, app: FastAPI, status: TitleStatus, available: bool
) -> None:
    await add_title(app, "Dune", DUNE, status=status)

    [title] = await ask(client, f"movie:{DUNE}")

    assert title["known"] is True
    assert title["available"] is available
    assert title["watch_url"] is None, "Jellyfin has not told an address"


async def test_what_jellyfin_has_can_be_watched_whatever_else_is_going_on(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    # A series that is complete in Jellyfin while Sonarr grabs the newest episode.
    await add_title(
        app,
        "Game of Thrones",
        GAME_OF_THRONES,
        kind=TitleKind.SERIES,
        status=TitleStatus.DOWNLOADING,
        jellyfin="https://jf.test/web/#/details?id=got",
    )

    [title] = await ask(client, f"tv:{GAME_OF_THRONES}")

    assert title["status"] == "downloading"
    assert title["available"] is True
    assert title["watch_url"] == "https://jf.test/web/#/details?id=got"


async def test_a_removed_title_is_not_known(client: httpx.AsyncClient, app: FastAPI) -> None:
    await add_title(app, "Dune", DUNE, status=TitleStatus.REMOVED)

    [title] = await ask(client, f"movie:{DUNE}")

    assert title["known"] is False
    assert title["path"] is None


async def test_seerr_is_where_a_person_asks_for_it(client: httpx.AsyncClient, app: FastAPI) -> None:
    await store_connection(
        app.state.session_factory,
        app.state.context.cipher,
        ServiceKind.SEERR,
        public_url="https://seerr.test/",
    )
    await add_title(app, "Dune", DUNE)

    films = await ask(client, f"movie:{DUNE}", f"tv:{GAME_OF_THRONES}")

    assert [title["request_url"] for title in films] == [
        f"https://seerr.test/movie/{DUNE}",
        f"https://seerr.test/tv/{GAME_OF_THRONES}",
    ]


async def test_seerr_switched_off_gives_no_address(client: httpx.AsyncClient, app: FastAPI) -> None:
    await store_connection(
        app.state.session_factory, app.state.context.cipher, ServiceKind.SEERR, enabled=False
    )

    [title] = await ask(client, f"movie:{DUNE}")

    assert title["request_url"] is None


async def test_the_same_number_twice_is_answered_once(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    titles = await ask(client, f"movie:{DUNE}", f"movie:{DUNE}")

    assert [title["key"] for title in titles] == [f"movie:{DUNE}"]


@pytest.mark.parametrize(
    "key", ["dune", "movie:", "movie:0", "movie:abc", "film:1", "tv:12345678901"]
)
async def test_a_key_that_is_not_a_number_is_refused(client: httpx.AsyncClient, key: str) -> None:
    response = await client.get(URL, params={"tmdb": key})

    assert response.status_code == 422


async def test_none_and_too_many_are_refused(client: httpx.AsyncClient) -> None:
    assert (await client.get(URL)).status_code == 422
    twenty = [f"movie:{number}" for number in range(1, 21)]
    assert (await client.get(URL, params={"tmdb": twenty})).status_code == 200
    assert (await client.get(URL, params={"tmdb": [*twenty, "movie:21"]})).status_code == 422


async def test_without_a_login_nothing_is_told(anonymous_client: httpx.AsyncClient) -> None:
    response = await anonymous_client.get(URL, params={"tmdb": f"movie:{DUNE}"})

    assert response.status_code == 401
