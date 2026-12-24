"""AudioARR, the sister app for audiobooks (``docs/audioarr.md``).

Edited in the web UI (Einstellungen → Verbindungen) through the general settings API. Filmarr
only reads from AudioARR, with AudioARR's API key: the shared overview of both apps and the
audiobook that belongs to a film. AudioARR is no service of Filmarr's stack, so it is no
``ServiceKind`` and has no row in the table of connections.
"""

from collections.abc import Mapping
from typing import ClassVar

from pydantic import SecretStr

from filmarr.core.settings.base import BaseUrl, SettingsSection


class AudioarrSettings(SettingsSection):
    section: ClassVar[str] = "audioarr"
    exposed: ClassVar[bool] = True
    secret_destinations: ClassVar[Mapping[str, tuple[str, ...]]] = {"api_key": ("url",)}

    url: BaseUrl = ""
    """How Filmarr reaches AudioARR, for example ``http://audioarr:8585``."""
    api_key: SecretStr | None = None
    """AudioARR's API key (AudioARR: Einstellungen → Anmeldung → API-Key)."""
    public_url: BaseUrl = ""
    """Address of AudioARR as people open it in the browser, for links into AudioARR. Empty:
    the connection address."""
    share_settings: bool = False
    """Let AudioARR fetch the access data this app has for the language model, the notification
    channels and the download services, so they are entered once (``docs/einstellungen-teilen.md``).
    Off after the installation: the values leave this app in plain text, and only for AudioARR's
    API key."""
    audiobooks_in_suggestions: bool = False
    """Let the suggestions of films and series (``core/ai/suggestions.py``) also go by the
    audiobooks the person listened to in AudioARR (``docs/vorschlaege-gemeinsam.md``). Off after
    the installation: the titles go to the language model, and AudioARR hands out what a person
    heard to Filmarr's request."""

    def configured(self) -> bool:
        return bool(self.url) and self.api_key is not None

    def missing(self) -> list[str]:
        """What has to be filled in before Filmarr can ask AudioARR anything."""
        return [
            name
            for name, empty in (("url", not self.url), ("api_key", self.api_key is None))
            if empty
        ]

    @property
    def link_url(self) -> str:
        """Base of every link into AudioARR, without a slash at the end."""
        return (self.public_url or self.url).rstrip("/")
