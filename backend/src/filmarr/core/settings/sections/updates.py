"""The hint that a newer release of Filmarr is out (``docs/updates.md``).

Edited in the web UI (Einstellungen → Verbindungen) through the general settings API.
"""

from typing import ClassVar

from pydantic import SecretStr

from filmarr.core.settings.base import SettingsSection


class UpdatesSettings(SettingsSection):
    section: ClassVar[str] = "updates"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """Ask GitHub for the releases and show a hint when a newer one exists. Off after the
    installation (new features start off): nothing is asked."""
    github_token: SecretStr | None = None
    """Optional. The releases of a public repository are read without a token (GitHub then
    allows 60 requests an hour per address). A private repository shows its releases only to a
    token that may read it (fine-grained, "Contents: Read-only")."""
