"""A restore marked on the page "System" ran at the start, or failed (``main.py``, FP-18.2).

The history holds the German sentence; the English one is built from ``data``.
"""

from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group

LINK = "/system"


def _restored(event: Event, language: Language) -> Description:
    if language is Language.DE:
        return Description(event.message or "")
    backup = str(event.data.get("backup") or "?")
    safety = event.data.get("safety_backup")
    text = f"Backup {backup} restored"
    return Description(f"{text}, the previous state is kept in {safety}" if safety else text)


def _failed(event: Event, language: Language) -> Description:
    if language is Language.DE:
        return Description(event.message or "")
    backup = str(event.data.get("backup") or "?")
    error = str(event.data.get("error") or "").strip()
    text = f"Restoring {backup} failed, Filmarr kept its state"
    return Description(f"{text}: {error}" if error else text)


EVENTS = (
    EventSpec(
        "system.restored",
        Group.SERVICE,
        Localized(de="Sicherung eingespielt", en="Backup restored"),
        link=LINK,
        describe=_restored,
    ),
    EventSpec(
        "system.restore_failed",
        Group.ERROR,
        Localized(de="Wiederherstellung fehlgeschlagen", en="Restore failed"),
        link=LINK,
        describe=_failed,
    ),
)
