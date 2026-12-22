"""Playbacks (FP-25): whether Filmarr keeps a history of who watched what, and for how long.

Edited in the web UI through the general settings API. See ``docs/wiedergaben.md``.
"""

from typing import ClassVar

from pydantic import Field

from filmarr.core.settings.base import SettingsSection


class PlaybackSettings(SettingsSection):
    section: ClassVar[str] = "playback"
    exposed: ClassVar[bool] = True

    enabled: bool = True
    """Write down playbacks in Jellyfin. Off: nothing new is written, nothing is deleted."""
    keep_days: int = Field(default=365, ge=0, le=10 * 365)
    """Delete playbacks after this many days. 0 keeps them for ever. What the accounts last
    played (``watch_states``) is Jellyfin's own and stays."""
