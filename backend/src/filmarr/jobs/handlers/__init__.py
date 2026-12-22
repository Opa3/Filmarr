"""The job handlers. Every module in this package registers its own jobs.

To add jobs, add a module here with::

    def register(registry: JobRegistry, context: AppContext) -> None:
        registry.register("sync.radarr", handler)
        registry.add_recurring("sync.radarr", "sync.radarr", every=timedelta(minutes=5))

Nothing else has to change. Kinds carry the prefix of their area (``sync.*``, ``hermes.*``).
"""

import sys

from filmarr.context import AppContext
from filmarr.discovery import submodules
from filmarr.jobs.registry import JobRegistry


def register_handlers(registry: JobRegistry, context: AppContext) -> list[str]:
    """Let every module of this package register its jobs. Returns the module names.

    Runs once while the application is assembled, before the worker starts.
    """
    registered = []
    for module in submodules(sys.modules[__name__]):
        register = getattr(module, "register", None)
        if not callable(register):
            raise TypeError(f"{module.__name__} offers no register(registry, context)")
        register(registry, context)
        registered.append(module.__name__)
    return registered
