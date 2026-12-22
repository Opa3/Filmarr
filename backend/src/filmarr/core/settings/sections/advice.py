"""Advice of the language model on interventions (FP-23.2, ``docs/ki.md``): whether the button
"Rat der KI" is there.

Edited in the web UI (Einstellungen → KI) through the general settings API. The provider, its
keys and the limits are the section ``ai``; without a provider the button asks nothing.
"""

from typing import ClassVar

from filmarr.core.settings.base import SettingsSection


class AdviceSettings(SettingsSection):
    section: ClassVar[str] = "advice"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """Show "Rat der KI" on interventions where the choice is not obvious. Off after the
    installation: new things start switched off. Even on, the model is asked
    only when a person presses the button, never by itself."""
