"""An adapter as the contract describes it, playing "Radarr" for the tests of the registry.

It is also the smallest example of what an adapter module looks like: a ``build`` function, a
class with ``kind``, ``status()`` that never raises for an unreachable service or wrong
credentials, and HTTP only through ``filmarr.integrations.http``.
"""

from types import TracebackType
from typing import ClassVar, Self

import httpx

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.http import build_client, request_json


class FakeRadarr:
    kind: ClassVar[ServiceKind] = ServiceKind.RADARR

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        headers = {"X-Api-Key": config.api_key.get_secret_value()} if config.api_key else {}
        self._client = build_client(config.base_url, headers=headers, transport=transport)

    @property
    def closed(self) -> bool:
        return self._client.is_closed

    async def status(self) -> ServiceStatus:
        try:
            payload = await request_json(
                self._client, "GET", "/api/v3/system/status", system=self.config.name
            )
        except IntegrationError as exc:
            return ServiceStatus(ok=False, message=str(exc))
        return ServiceStatus(
            ok=True, version=payload.get("version"), instance_name=payload.get("instanceName")
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()


def build(
    config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> FakeRadarr:
    return FakeRadarr(config, transport=transport)
