"""The shared overview of AudioARR and Filmarr (``docs/gesamtuebersicht.md``): whether this app
shows the page, and how far back "Neu" reaches.

Edited in the web UI (Einstellungen → Verbindungen) through the general settings API.
"""

from typing import ClassVar

from pydantic import Field

from filmarr.core.settings.base import SettingsSection


class DashboardSettings(SettingsSection):
    section: ClassVar[str] = "dashboard"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """Show the page "Gesamtübersicht" in the navigation. Off after the installation. The feed
    AudioARR reads (``/api/v1/dashboard/feed``) works either way."""
    new_days: int = Field(default=7, ge=1, le=60)
    """"Neu" shows what arrived in this many days."""
