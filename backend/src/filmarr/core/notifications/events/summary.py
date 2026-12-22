"""The weekly summary (``core/notifications/summary.py``, FP-15.4).

The history holds the German text; the message is written again from ``data`` in the language
of the notifications when it is sent.
"""

from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.core.notifications.summary import EVENT_TYPE, PATH, Summary, link_of, render
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group


def _describe(event: Event, language: Language) -> Description:
    summary = Summary.of(event.data)
    return Description(render(summary, language=language), link=link_of(summary))


EVENTS = (
    EventSpec(
        EVENT_TYPE,
        Group.SUMMARY,
        Localized(de="Wochenübersicht", en="Weekly summary"),
        link=PATH,
        describe=_describe,
    ),
)
