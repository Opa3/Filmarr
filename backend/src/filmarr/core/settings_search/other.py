"""What the page of the settings gets about the other app's settings (the answer models).

The reading itself is in ``api/v1/settings_search.py``, which may talk HTTP.
"""

from typing import Literal

from pydantic import BaseModel

from filmarr.core.settings_search.index import SearchEntry

type State = Literal["off", "ok", "not_set_up", "unreachable", "refused", "outdated", "invalid"]


class OtherEntry(SearchEntry):
    href: str
    """Where a click leads: the full address in the other app."""


class OtherSettings(BaseModel):
    enabled: bool
    """Whether the person switched the search in the other app on."""
    app: Literal["audioarr"] = "audioarr"
    name: str = "AudioARR"
    state: State
    """``off``: not switched on, the other app was not asked. ``refused``: the key is wrong.
    ``outdated``: it answers, but its version does not know this search yet. ``invalid``: it
    answers with something that is no index."""
    message: str | None = None
    """What went wrong, in English, from the connection."""
    version: str | None = None
    url: str | None = None
    """Its start page, for a link."""
    entries: list[OtherEntry] = []
