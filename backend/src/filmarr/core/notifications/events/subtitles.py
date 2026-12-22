"""Subtitles (FP-16, written by ``core/subtitles/orders.py``).

Searching and loading subtitles from the page or by Hermes write ``action.subtitles_searched``
and ``action.subtitle_downloaded``, which the interventions declare (``problems.py``). Lifting
the blocks of the providers is this area's own event, an everyday step (group ``activity``).

The history holds the German sentence; the English one is built from ``data``.
"""

from filmarr.core.events import HERMES
from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.core.subtitles.orders import PROVIDERS_RESET
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group

LINK = "/subtitles"


def _reset(event: Event, language: Language) -> Description:
    if language is Language.DE:
        return Description(event.message or "")
    who = "Hermes" if event.actor == HERMES else event.actor
    text = f"{who} lifted the blocks of the subtitle providers in Bazarr"
    providers = event.data.get("providers")
    if isinstance(providers, list) and providers:
        text += f" ({', '.join(str(name) for name in providers)})"
    return Description(text)


EVENTS = (
    EventSpec(
        PROVIDERS_RESET,
        Group.ACTIVITY,
        Localized(de="Untertitel-Anbieter zurückgesetzt", en="Subtitle providers reset"),
        link=LINK,
        describe=_reset,
    ),
)
