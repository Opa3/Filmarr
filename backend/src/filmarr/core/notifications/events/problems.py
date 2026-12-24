"""Interventions (FP-14, written by ``core/problems/store.py``, ``actions.py``, ``deletion.py``
and ``downloads.py``).

``problem.opened`` is a question to a person (group ``attention``), except where the history
already reports the same cause: a failed download (``download.failed``), a failed request
(``request.failed``), a request that waits (``request.created``, group ``approval``) and a
service that is down (``connection.down``). ``problem.reopened`` is reported when the time it
was put off has passed, not when a person opens it again. What was done about one
(``action.*``) and that one is resolved are everyday steps (group ``activity``).
``problem.healed`` tells that Filmarr let go of a stuck download by itself, so nobody has to
(group ``attention``, ``core/problems/heal.py``; it links the title).

The history holds the German sentence; the English one is built from ``data``.
"""

from datetime import datetime, timedelta
from typing import Any

from filmarr.core.events import HERMES, SYSTEM
from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.core.problems import actions, deletion, downloads, heal, store, texts
from filmarr.db.models.events import Event
from filmarr.db.models.problems import ProblemKind
from filmarr.integrations.notify.base import Group

LINK = "/problems"

_REPORTED_ELSEWHERE = {
    ProblemKind.DOWNLOAD_FAILED.value,
    ProblemKind.REQUEST_FAILED.value,
    ProblemKind.APPROVAL.value,
}


def _german(event: Event) -> Description:
    return Description(event.message or "")


def _kind(event: Event) -> ProblemKind | None:
    value = event.data.get("problem")
    return ProblemKind(value) if value in set(ProblemKind) else None


def _since(event: Event) -> datetime | None:
    value = event.data.get("since")
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _name(event: Event) -> str | None:
    name = event.data.get("name")
    return name if event.title_id is not None and isinstance(name, str) and name else None


def _label(event: Event) -> str:
    """The title (or release) in an English sentence; a card without one by what it is about."""
    name = _name(event)
    if name is not None:
        year = event.data.get("year")
        kind = event.data.get("kind")
        return texts.label("en", name, kind, year if isinstance(year, int) else None)
    # media_name: a title Filmarr does not know, named by Seerr (reports).
    for key in ("release", "media_name"):
        shown = event.data.get(key)
        if isinstance(shown, str) and shown:
            return f"“{shown}”"
    match _kind(event):
        case ProblemKind.SUBTITLES_MISSING:  # one card for all of them
            return "missing subtitles"
        case ProblemKind.SERVICE:
            return _service(event)
        case ProblemKind.APPROVAL | ProblemKind.REQUEST_FAILED | ProblemKind.NOT_FOUND:
            return "a request"
        case ProblemKind.NOT_IN_JELLYFIN | ProblemKind.REPORT:
            return "a title"
    return "a download"


def _opened(event: Event, language: Language) -> Description | None:
    kind = _kind(event)
    if kind is None:
        return None
    if kind.value in _REPORTED_ELSEWHERE:
        return None
    if kind is ProblemKind.SERVICE and event.data.get("subject") == "connection":
        return None
    if language is Language.DE:
        return _german(event)
    data: dict[str, Any] = {**event.data, "title_kind": event.data.get("kind")}
    year = event.data.get("year")
    detail = event.data.get("detail")
    sentence = texts.reason(
        "en",
        kind,
        data,
        name=_name(event),
        year=year if isinstance(year, int) else None,
        detail=detail if isinstance(detail, str) else None,
        since=_since(event),
        now=event.occurred_at,
    )
    return Description(sentence)


def _reopened(event: Event, language: Language) -> Description | None:
    if event.actor != SYSTEM:
        return None  # a person opened it again: they know
    if language is Language.DE:
        return _german(event)
    return Description(f"The intervention for {_label(event)} is open again")


def _resolved(event: Event, language: Language) -> Description:
    if language is Language.DE:
        return _german(event)
    return Description(f"The intervention for {_label(event)} is resolved")


def _healed(event: Event, language: Language) -> Description:
    """A stuck download that Filmarr let go of by itself (``core/problems/heal.py``)."""
    link = f"/titles/{event.title_id}" if event.title_id is not None else LINK
    if language is Language.DE:
        return Description(event.message or "", link=link)
    year, hours = event.data.get("year"), event.data.get("hours")
    sentence = texts.healed(
        "en",
        event.data,
        name=_name(event),
        year=year if isinstance(year, int) else None,
        span=timedelta(hours=hours) if isinstance(hours, int) else timedelta(),
    )
    return Description(sentence, link=link)


def _who(event: Event) -> str:
    return "Hermes" if event.actor == HERMES else event.actor


def _service(event: Event) -> str:
    service = event.data.get("service")
    return texts.SERVICES.get(str(service), str(service or "the service"))


def _english_action(event: Event) -> str:
    who, label = _who(event), _label(event)
    match event.event_type:
        case actions.IMPORT_STARTED:
            return f"{who} started the import of {label}"
        case actions.IMPORT_RETRIED:
            return f"{who} had {_service(event)} check the download of {label} again"
        case actions.RELEASE_GRABBED:
            text = f"{who} loaded “{event.data.get('release')}” for {label}"
            if event.data.get("replaced"):
                text += "; the old download was removed and blocked"
            return text
        case actions.DOWNLOAD_REMOVED:
            text = f"{who} removed the download of {label}"
            if event.data.get("blocklisted"):
                text += " and blocked its release"
            if event.data.get("search"):
                text += f", {_service(event)} searches for another"
            return text
        case actions.SEARCH_STARTED:
            return f"{who} had {_service(event)} search for {label} again"
        case actions.FILE_REPLACED:
            if not event.data.get("deleted"):
                return f"{who} had {_service(event)} search for {label} again"
            text = f"{who} deleted the file of {label}"
            if event.data.get("blocklisted"):
                text += " and blocked its release"
            if event.data.get("search"):
                return f"{text}, {_service(event)} searches for another"
            return f"{text}; the new search failed"
        case actions.LIBRARY_SCANNED:
            return f"{who} had Jellyfin scan its libraries for {label}"
        case actions.SUBTITLES_SEARCHED:
            return f"{who} had Bazarr search the missing subtitles of {label}"
        case actions.SUBTITLE_DOWNLOADED:
            return f"{who} loaded subtitles ({event.data.get('language')}) for {label}"
        case actions.INDEXER_TESTED:
            result = "passed" if event.data.get("ok") else "failed"
            return f"{who} had Prowlarr test the indexer “{event.data.get('indexer')}”: {result}"
        case deletion.TITLE_DELETED:
            files = "with its files" if event.data.get("files") else "the files stayed"
            return f"{who} deleted {label} from {_service(event)}, {files}"
        case deletion.SEASONS_DELETED:
            seasons = ", ".join(str(number) for number in event.data.get("seasons") or [])
            if event.data.get("files"):
                return f"{who} deleted season {seasons} of {label} with its files"
            return (
                f"{who} stopped monitoring season {seasons} of {label}; deleting the files failed"
            )
        case downloads.DOWNLOADS_PAUSED:
            return f"{who} paused the downloads of films and series"
        case downloads.DOWNLOADS_RESUMED:
            return f"{who} resumed the downloads of films and series"
    return event.message or ""


def _action(event: Event, language: Language) -> Description:
    if language is Language.DE:
        return _german(event)
    return Description(_english_action(event))


def _actions() -> tuple[EventSpec, ...]:
    titles = {
        actions.IMPORT_STARTED: Localized(de="Import angestoßen", en="Import started"),
        actions.IMPORT_RETRIED: Localized(de="Import neu geprüft", en="Import checked again"),
        actions.RELEASE_GRABBED: Localized(de="Anderes Release geladen", en="Other release loaded"),
        actions.DOWNLOAD_REMOVED: Localized(de="Download entfernt", en="Download removed"),
        actions.SEARCH_STARTED: Localized(de="Suche angestoßen", en="Search started"),
        actions.FILE_REPLACED: Localized(
            de="Datei gelöscht und neu gesucht", en="File deleted and searched again"
        ),
        actions.LIBRARY_SCANNED: Localized(de="Bibliothek gescannt", en="Library scanned"),
        actions.SUBTITLES_SEARCHED: Localized(de="Untertitel gesucht", en="Subtitles searched"),
        actions.SUBTITLE_DOWNLOADED: Localized(de="Untertitel geladen", en="Subtitles loaded"),
        actions.INDEXER_TESTED: Localized(de="Indexer getestet", en="Indexer tested"),
        deletion.TITLE_DELETED: Localized(de="Titel gelöscht", en="Title deleted"),
        deletion.SEASONS_DELETED: Localized(de="Staffeln gelöscht", en="Seasons deleted"),
        downloads.DOWNLOADS_PAUSED: Localized(de="Downloads angehalten", en="Downloads paused"),
        downloads.DOWNLOADS_RESUMED: Localized(de="Downloads fortgesetzt", en="Downloads resumed"),
    }
    return tuple(
        EventSpec(event_type, Group.ACTIVITY, title, link=LINK, describe=_action)
        for event_type, title in titles.items()
    )


EVENTS = (
    EventSpec(
        store.OPENED,
        Group.ATTENTION,
        Localized(de="Eingriff nötig", en="Intervention needed"),
        link=LINK,
        describe=_opened,
    ),
    EventSpec(
        store.REOPENED,
        Group.ATTENTION,
        Localized(de="Eingriff wieder offen", en="Intervention open again"),
        link=LINK,
        describe=_reopened,
    ),
    EventSpec(
        heal.HEALED,
        Group.ATTENTION,
        Localized(de="Hängender Download ersetzt", en="Stuck download replaced"),
        link="/problems",
        describe=_healed,
    ),
    EventSpec(
        store.RESOLVED,
        Group.ACTIVITY,
        Localized(de="Eingriff erledigt", en="Intervention resolved"),
        link=LINK,
        describe=_resolved,
    ),
    *_actions(),
)
