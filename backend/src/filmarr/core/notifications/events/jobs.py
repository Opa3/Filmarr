"""Tasks of Filmarr that failed for good (written by ``core/notifications/dispatch.py``)."""

from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group


def _failed(event: Event, language: Language) -> Description:
    kind = str(event.data.get("kind", "?"))
    attempts = event.data.get("attempts", "?")
    error = str(event.data.get("error") or "").strip()
    if language is Language.EN:
        text = f"Task {kind} failed after {attempts} attempts"
    else:
        text = f"Aufgabe {kind} ist nach {attempts} Versuchen fehlgeschlagen"
    return Description(f"{text}: {error}" if error else text)


EVENTS = (
    EventSpec(
        "job.failed",
        Group.ERROR,
        Localized(de="Aufgabe fehlgeschlagen", en="Task failed"),
        link="/system",
        describe=_failed,
    ),
)
