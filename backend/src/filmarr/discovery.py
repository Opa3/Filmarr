"""Find the modules of a package by themselves.

Several people build Filmarr at the same time. The places all of them would have to edit (the
list of API routers, of models, of job handlers, of settings sections) are packages instead of
lists: a new file in the package is picked up, and nobody has to touch a shared file.
"""

from importlib import import_module
from pkgutil import iter_modules
from types import ModuleType


def submodules(package: ModuleType) -> list[ModuleType]:
    """Import every module directly inside ``package`` and return them, sorted by name.

    Sub-packages count as modules. Names that start with an underscore are left out, for
    helpers that belong to the package but are not one of its entries.
    """
    names = sorted(
        info.name for info in iter_modules(package.__path__) if not info.name.startswith("_")
    )
    return [import_module(f"{package.__name__}.{name}") for name in names]
