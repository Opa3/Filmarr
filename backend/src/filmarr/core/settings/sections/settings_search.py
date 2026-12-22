"""The search in the settings (``docs/einstellungen.md#suche-in-den-einstellungen``).

The search of this app's own settings is always there; this section only decides whether it
also looks into the settings of AudioARR. Edited in the web UI (Einstellungen → Verbindungen)
through the general settings API.
"""

from typing import ClassVar

from filmarr.core.settings.base import SettingsSection


class SettingsSearchSettings(SettingsSection):
    section: ClassVar[str] = "settings_search"
    exposed: ClassVar[bool] = True

    other_app: bool = False
    """Also search the settings of AudioARR, with a link to the hit there. Off after the
    installation (new features start off). Needs the connection to AudioARR.
    The index AudioARR reads (``/api/v1/settings-search/index``) works either way."""
