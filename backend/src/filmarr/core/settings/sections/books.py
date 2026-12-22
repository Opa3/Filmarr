"""Books behind films and series.

Edited in the web UI through the general settings API. See ``docs/buchvorlagen.md``.
"""

from typing import ClassVar

from filmarr.core.settings.base import SettingsSection


class BookSourcesSettings(SettingsSection):
    section: ClassVar[str] = "book_sources"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """Show the book a film or series is based on on its page, and where the audiobook of it is
    found. Off: Filmarr asks nobody. Wikidata is asked only for titles somebody opens."""
