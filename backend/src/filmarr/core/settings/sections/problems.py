"""Interventions (FP-14): how long a cause has to last before Filmarr asks a person.

Edited in the web UI through the general settings API. See ``docs/eingriffe.md``.
"""

from typing import ClassVar

from pydantic import Field

from filmarr.core.settings.base import SettingsSection


class ProblemSettings(SettingsSection):
    section: ClassVar[str] = "problems"
    exposed: ClassVar[bool] = True

    stalled_after_minutes: int = Field(default=60, ge=5, le=7 * 24 * 60)
    """A download that gets no data, or makes no progress, waits for a person after this."""
    not_found_after_hours: int = Field(default=24, ge=1, le=90 * 24)
    """An approved request without a release waits for a person after this."""
    not_in_jellyfin_after_minutes: int = Field(default=30, ge=5, le=7 * 24 * 60)
    """An imported title that Jellyfin does not show waits for a person after this."""
    subtitles_after_hours: int = Field(default=48, ge=0, le=90 * 24)
    """Titles Bazarr finds no subtitle for wait for a person after this, all in one
    intervention. 0: never."""
    disk_free_min_gb: int = Field(default=50, ge=0, le=100_000)
    """A root folder of Radarr or Sonarr with less free space waits for a person. 0: never."""
    heal_stalled: bool = False
    """Let go of a stuck download by itself: remove it, block its release, let Radarr or Sonarr
    search for another one, and tell a person. Off until someone switches it on."""
    heal_after_hours: int = Field(default=48, ge=1, le=30 * 24)
    """A stuck download is let go of after it has been standing this long. The time starts again
    after a download client was out of reach or without network."""
