"""Suggestions of films and series from the watch history and from a sentence (FP-23.1,
``docs/ki.md``): whether the page is there, and how much it asks of the model.

Edited in the web UI (Einstellungen → KI) through the general settings API. The provider, its
keys and the limits are the section ``ai``; without a provider this section does nothing.
"""

from typing import ClassVar

from pydantic import Field

from filmarr.core.settings.base import SettingsSection


class SuggestionsSettings(SettingsSection):
    section: ClassVar[str] = "suggestions"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """Show the page "Vorschläge" and take requests for suggestions. Off after the installation:
    new things start switched off."""
    count: int = Field(default=6, ge=1, le=12)
    """How many suggestions a run shows. The model is asked for twice as many, because some are
    left out afterwards (not found in Seerr, already there, already asked for)."""
    history_titles: int = Field(default=60, ge=10, le=200)
    """How many of the most recently watched titles go to the model as the taste. More makes
    the answer better and the call more expensive."""
