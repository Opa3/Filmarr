"""The services as the tools of the agent see them: Seerr, Radarr, Sonarr and Jellyfin played by
the fakes of the adapter tests."""

import copy
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import httpx
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.connections.store import ConnectionDraft, create_connection
from filmarr.core.crypto import SecretCipher
from filmarr.db.models.connections import Connection
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.managers import radarr as radarr_adapter
from filmarr.integrations.managers import sonarr as sonarr_adapter
from filmarr.integrations.managers.base import MovieManager, SeriesManager
from filmarr.integrations.mediaserver import jellyfin as jellyfin_adapter
from filmarr.integrations.mediaserver.base import MediaServer
from filmarr.integrations.portal.base import RequestPortal
from tests.integrations.managers.support import FakeArr, connection
from tests.integrations.portal.fake_seerr import API_KEY as SEERR_KEY
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture

ACCOUNT = 7
"""The Seerr account of the agent: mara in the fixtures."""
OTHER = 8
JELLYFIN_WEB = "https://jellyfin.example.test/web/#/details"


class NotConnectedError(LookupError):
    """What ``Connections`` raises as ``NoConnectionError``."""


@asynccontextmanager
async def _missing[T]() -> AsyncIterator[T]:
    raise NotConnectedError
    yield  # pragma: no cover


def _nowhere(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"the test did not expect {request.method} {request.url}")


class FakeServices:
    """``core.hermes.Services`` with fakes. A service left out is not connected."""

    def __init__(
        self,
        *,
        seerr: FakeSeerr | None = None,
        radarr: FakeArr | None = None,
        sonarr: FakeArr | None = None,
        jellyfin: bool = False,
    ) -> None:
        self.fake_seerr = seerr
        self.fake_radarr = radarr
        self.fake_sonarr = sonarr
        self.with_jellyfin = jellyfin

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]:
        if self.fake_seerr is None:
            return _missing()
        return self.fake_seerr.portal()

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]:
        if self.fake_radarr is None:
            return _missing()
        config = connection(ServiceKind.RADARR)
        return radarr_adapter.build(config, transport=self.fake_radarr.transport)

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]:
        if self.fake_sonarr is None:
            return _missing()
        config = connection(ServiceKind.SONARR)
        return sonarr_adapter.build(config, transport=self.fake_sonarr.transport)

    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]:
        if not self.with_jellyfin:
            return _missing()
        config = ConnectionConfig(
            id=4,
            kind=ServiceKind.JELLYFIN,
            name="Jellyfin",
            base_url="http://jellyfin:8096",
            api_key=SecretStr("jellyfin-api-key-0123456789"),
            public_url="https://jellyfin.example.test",
        )
        return jellyfin_adapter.build(config, transport=httpx.MockTransport(_nowhere))


# ------------------------------------------------------------------------------ Seerr data


def movie(
    tmdb_id: int,
    title: str,
    *,
    status: int | None,
    requests: Any = (),
    released: str = "2024-02-27",
) -> Any:
    """Seerr's details of a film. ``status`` ``None``: nobody asked for it, it is not there."""
    data = copy.deepcopy(fixture("movie"))
    data.update({"id": tmdb_id, "title": title, "originalTitle": title, "releaseDate": released})
    if status is None:
        data.pop("mediaInfo")
        return data
    data["mediaInfo"].update(
        {"tmdbId": tmdb_id, "status": status, "requests": list(requests), "jellyfinMediaId": None}
    )
    return data


def request(base: str, request_id: int, *, by: int, status: int, media: int | None = None) -> Any:
    """A request as Seerr shows it, from ``request_movie`` or ``request_series``."""
    data = copy.deepcopy(fixture(base))
    data.update({"id": request_id, "status": status})
    data["requestedBy"] = {**data["requestedBy"], "id": by}
    if media is not None:
        data["media"]["status"] = media
    return data


def created(request_id: int) -> httpx.Response:
    """Seerr answers a new request with ``201`` and the request."""
    return httpx.Response(201, json={**fixture("request_movie"), "id": request_id})


# --------------------------------------------------------------------------- connections


async def store_connection(
    session_factory: async_sessionmaker[AsyncSession],
    cipher: SecretCipher,
    kind: ServiceKind,
    **values: Any,
) -> Connection:
    keys = {ServiceKind.SEERR: SEERR_KEY}
    async with session_factory() as session:
        row = await create_connection(
            session,
            cipher,
            ConnectionDraft(
                kind=kind,
                base_url=f"http://{kind.value}:1234",
                api_key=SecretStr(keys.get(kind, f"{kind.value}-api-key-0123456789")),
            ),
        )
        for name, value in values.items():
            setattr(row, name, value)
        await session.commit()
        await session.refresh(row)
        return row
