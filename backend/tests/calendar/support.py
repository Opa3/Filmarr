"""Radarr and Sonarr of the demo world as the calendar opens them, counting the calls."""

from collections import Counter
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, cast

from filmarr.demo import DemoWorld
from filmarr.demo.adapters import adapter_for
from filmarr.integrations.base import IntegrationUnavailableError, ServiceKind
from filmarr.integrations.managers.base import MovieManager, SeriesManager


@dataclass
class WorldManagers:
    """Kinds in ``off`` have no connection, kinds in ``down`` refuse."""

    world: DemoWorld
    off: set[ServiceKind] = field(default_factory=set)
    down: set[ServiceKind] = field(default_factory=set)
    asked: Counter[ServiceKind] = field(default_factory=Counter)

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]:
        return cast(AbstractAsyncContextManager[MovieManager], self._open(ServiceKind.RADARR))

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]:
        return cast(AbstractAsyncContextManager[SeriesManager], self._open(ServiceKind.SONARR))

    @asynccontextmanager
    async def _open(self, kind: ServiceKind) -> AsyncIterator[Any]:
        if kind in self.off:
            raise LookupError(kind.value)
        self.asked[kind] += 1
        if kind in self.down:
            raise IntegrationUnavailableError(f"{kind.value}: connection refused")
        async with adapter_for(kind, self.world) as adapter:
            yield adapter
