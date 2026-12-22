"""Settings edited in the web UI: sections and storage. Details: ``docs/einstellungen.md``."""

from filmarr.core.settings.base import BaseUrl, SettingsSection, TrimmedStr
from filmarr.core.settings.sections import section_classes
from filmarr.core.settings.store import (
    InvalidSettingError,
    SettingsError,
    SettingsStore,
    UnknownSettingError,
)

__all__ = [
    "BaseUrl",
    "InvalidSettingError",
    "SettingsError",
    "SettingsSection",
    "SettingsStore",
    "TrimmedStr",
    "UnknownSettingError",
    "section_classes",
]
