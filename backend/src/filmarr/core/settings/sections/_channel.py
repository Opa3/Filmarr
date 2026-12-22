"""What every channel of the admins has in its settings section (helper, not a section)."""

from collections.abc import Iterable
from typing import Annotated

from pydantic import AfterValidator

from filmarr.core.settings.base import SettingsSection
from filmarr.integrations.notify.base import DEFAULT_GROUPS, SELECTABLE_GROUPS, Group


def _groups(value: Iterable[Group]) -> tuple[Group, ...]:
    chosen = set(value)
    if Group.TEST in chosen:
        raise ValueError("'test' is not a group to choose")
    return tuple(group for group in SELECTABLE_GROUPS if group in chosen)


Groups = Annotated[tuple[Group, ...], AfterValidator(_groups)]
"""The groups a channel reports, without repeats and in the order of ``SELECTABLE_GROUPS``."""


class ChannelSettings(SettingsSection):
    """Base of the section of a channel of the admins."""

    enabled: bool = False
    """The switch "Verwenden"."""
    groups: Groups = DEFAULT_GROUPS
    """What the channel reports (the rules on the page of the notifications)."""
