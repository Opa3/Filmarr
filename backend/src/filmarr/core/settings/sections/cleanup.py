"""Cleanup (FP-21.1): when Filmarr suggests deleting a film, a series or a season.

Edited in the web UI through the general settings API. The defaults are calm on purpose: a
title has to lie unwatched for a long time before it is suggested. See ``docs/aufraeumen.md``.
"""

from typing import ClassVar

from pydantic import Field

from filmarr.core.settings.base import SettingsSection


class CleanupSettings(SettingsSection):
    section: ClassVar[str] = "cleanup"
    exposed: ClassVar[bool] = True

    watched_months: int = Field(default=12, ge=1, le=120)
    """Watched, but not for this many months."""
    never_months: int = Field(default=6, ge=1, le=120)
    """Never watched, and there for this many months."""
    large_gb: int = Field(default=50, ge=1, le=100_000)
    """Takes at least this many GB (1 GB = 1024³ bytes) ..."""
    large_months: int = Field(default=4, ge=1, le=120)
    """... and nobody watched it for this many months."""
    seasons: bool = True
    """Also suggest single seasons of a series that stays."""
