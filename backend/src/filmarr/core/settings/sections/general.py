"""What concerns Filmarr as a whole."""

from typing import ClassVar

from filmarr.core.settings.base import BaseUrl, SettingsSection


class GeneralSettings(SettingsSection):
    section: ClassVar[str] = "general"
    exposed: ClassVar[bool] = True

    public_url: BaseUrl = ""
    """Address of Filmarr in the browser, for example ``https://filmarr.example.org``. Used
    wherever Filmarr hands out a link to itself: the way back from Keycloak, later
    notifications and reports to Hermes. Empty: taken from the request where there is one."""
