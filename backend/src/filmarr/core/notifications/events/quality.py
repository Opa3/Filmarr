"""Quality rules (FP-21.4, written by ``core/quality/service.py``): the rules were written to
the services, or a profile was put on the titles. Everyday steps (group ``activity``).

The history holds the German sentence; the English one is built from ``data``.
"""

from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.core.quality.service import APPLIED, SYNCED
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group

_NAMES = {"radarr": "Radarr", "sonarr": "Sonarr", "bazarr": "Bazarr"}


def _synced(event: Event, language: Language) -> Description:
    if language is Language.DE:
        return Description(event.message or "")
    services = event.data.get("services")
    changed = (
        [
            _NAMES.get(str(name), str(name))
            for name, outcome in services.items()
            if isinstance(outcome, dict) and outcome.get("changed")
        ]
        if isinstance(services, dict)
        else []
    )
    return Description(f"The quality rules were written to {', '.join(changed) or 'the services'}")


def _applied(event: Event, language: Language) -> Description:
    if language is Language.DE:
        return Description(event.message or "")
    moved = event.data.get("moved")
    parts = (
        [
            f"{number} in {_NAMES.get(name, name)}"
            for name, number in moved.items()
            if isinstance(number, int) and number
        ]
        if isinstance(moved, dict)
        else []
    )
    failed = event.data.get("failed")
    stopped = (
        [_NAMES.get(str(name), str(name)) for name in failed] if isinstance(failed, list) else []
    )
    if parts:
        sentence = f"The profile “Filmarr” was put on titles: {', '.join(parts)}"
    elif stopped:
        sentence = "The profile “Filmarr” was put on no title"
    else:
        sentence = "All titles were on the profile “Filmarr” already"
    if stopped:
        sentence += f"; failed: {', '.join(stopped)}"
    return Description(sentence)


EVENTS = (
    EventSpec(
        SYNCED,
        Group.ACTIVITY,
        Localized(de="Qualitätsregeln abgeglichen", en="Quality rules written"),
        link="/settings/quality",
        describe=_synced,
    ),
    EventSpec(
        APPLIED,
        Group.ACTIVITY,
        Localized(de="Profil auf Titel angewendet", en="Profile put on titles"),
        link="/settings/quality",
        describe=_applied,
    ),
)
