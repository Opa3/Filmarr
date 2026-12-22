"""What the parts of the running application share.

One ``AppContext`` is built at start (``main.create_app``). Job handlers get it when they
register, API routes through ``api.deps.ContextDep``.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.config import Settings
from filmarr.core.crypto import SecretCipher
from filmarr.core.settings import SettingsStore
from filmarr.jobs.queue import JobQueue

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class AppContext:
    config: Settings
    """Process configuration from the environment (paths, port)."""
    session_factory: async_sessionmaker[AsyncSession]
    cipher: SecretCipher
    """Encrypts credentials that are stored outside the settings (connections)."""
    settings_store: SettingsStore
    """The settings edited in the web UI."""
    jobs: JobQueue

    _services: dict[Callable[..., Any], Any] = field(default_factory=dict, init=False, repr=False)

    def service[T](self, factory: Callable[["AppContext"], T]) -> T:
        """The one instance of what ``factory`` builds, created at the first call.

        For things that must exist once per application and are needed in several places (a
        cache, a client that keeps connections open)::

            def build_poster_cache(context: AppContext) -> PosterCache: ...

            cache = context.service(build_poster_cache)

        A part of Filmarr adds such a service without touching the start of the application.
        If the instance has ``aclose()``, it is awaited when Filmarr stops.
        """
        if factory not in self._services:
            self._services[factory] = factory(self)
        return cast(T, self._services[factory])

    async def aclose(self) -> None:
        """Close the services, newest first. One that fails does not keep the others open."""
        while self._services:
            factory, instance = self._services.popitem()
            close = getattr(instance, "aclose", None)
            if close is None:
                continue
            try:
                await close()
            except Exception:
                logger.exception("Could not close %s", getattr(factory, "__name__", factory))
