"""The settings sections. Every module in this package is loaded by itself.

To add a section, add a module here with a subclass of ``SettingsSection`` that sets
``section``. Nothing else has to change: the store, the API and the tests find it.
"""

import sys
from inspect import isclass

from filmarr.core.settings.base import SettingsSection
from filmarr.discovery import submodules


def section_classes() -> dict[str, type[SettingsSection]]:
    """All sections by name, in the order of their modules."""
    classes: dict[str, type[SettingsSection]] = {}
    for module in submodules(sys.modules[__name__]):
        for candidate in vars(module).values():
            if (
                not isclass(candidate)
                or not issubclass(candidate, SettingsSection)
                or candidate.__module__ != module.__name__
            ):
                continue
            name = getattr(candidate, "section", None)
            if not isinstance(name, str) or not name:
                raise TypeError(f"{candidate.__qualname__} in {module.__name__} sets no section")
            if name in classes:
                raise TypeError(
                    f"settings section {name!r} is defined twice: {classes[name].__module__} "
                    f"and {module.__name__}"
                )
            classes[name] = candidate
    return classes
