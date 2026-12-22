"""What happens to a film or a series (written by the sync, FP-11, ``core/titles/events.py``).

The history holds the German sentence. The English one is built from ``data``: the name of the
title, and for series the seasons and episodes the step was about. ``docs/datenmodell.md``
lists the fields.
"""

from collections.abc import Callable, Sequence
from typing import Any

from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.core.titles import events
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group

TITLES = "/titles"


def link_of(event: Event) -> str:
    """The page of the title, or the list if the event has none."""
    return f"{TITLES}/{event.title_id}" if event.title_id is not None else TITLES


def _name(event: Event) -> str:
    name = event.data.get("name")
    return name if isinstance(name, str) and name else "?"


def _ints(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    return [int(item) for item in value if isinstance(item, int) and not isinstance(item, bool)]


def _seasons_en(seasons: Sequence[int]) -> str:
    numbers = sorted(set(seasons))
    if not numbers:
        return ""
    if len(numbers) == 1:
        return f"season {numbers[0]}"
    return "seasons " + ", ".join(str(n) for n in numbers[:-1]) + f" and {numbers[-1]}"


def _episodes_en(seasons: Sequence[int], episodes: int) -> str:
    season_text = _seasons_en(seasons)
    if episodes > 0:
        count = "1 episode" if episodes == 1 else f"{episodes} episodes"
        return f"{count} ({season_text})" if season_text else count
    return season_text


def _scope(event: Event) -> str:
    """``: 3 episodes (season 2)`` for a series, nothing for a film."""
    if event.data.get("kind") != "series":
        return ""
    seasons = _ints(event.data.get("seasons"))
    listed = event.data.get("episodes")
    episodes = len(listed) if isinstance(listed, list) else 0
    text = _episodes_en(seasons, episodes)
    return f": {text}" if text else ""


def _english(build: Callable[[Event], str]) -> Callable[[Event, Language], Description]:
    def describe(event: Event, language: Language) -> Description:
        text = (event.message or "") if language is Language.DE else build(event)
        return Description(text, link=link_of(event))

    return describe


def _service(event: Event) -> str:
    service = event.data.get("service")
    return service.capitalize() if isinstance(service, str) and service else "?"


def _request_seasons(event: Event) -> str:
    seasons = _ints(event.data.get("seasons"))
    return f" ({_seasons_en(seasons)})" if seasons else ""


def _requested(event: Event, language: Language) -> Description:
    person = event.data.get("requested_by")
    if language is Language.DE:
        text = event.message or ""
    else:
        who = f"{person} requested" if isinstance(person, str) and person else "New request:"
        text = f"{who} “{_name(event)}”{_request_seasons(event)}"
    # A request that waits for someone to approve it is a question, not just news.
    group = Group.APPROVAL if event.data.get("status") == "pending" else Group.ACTIVITY
    return Description(text, link=link_of(event), group=group)


def _failed_download(event: Event) -> str:
    reason = event.data.get("reason")
    text = f"Download of “{_name(event)}” failed{_scope(event)}"
    return f"{text}: {reason}" if isinstance(reason, str) and reason else text


def _available(event: Event) -> str:
    if event.data.get("kind") != "series":
        return f"“{_name(event)}” is in Jellyfin"
    seasons = [int(key) for key in (event.data.get("seasons") or {}) if str(key).isdigit()]
    new = event.data.get("new_episodes")
    total = event.data.get("episodes")
    if isinstance(new, int) and isinstance(total, int) and new < total:
        return f"“{_name(event)}”: {_episodes_en([], new)} new in Jellyfin"
    text = _episodes_en(seasons, total if isinstance(total, int) else 0)
    return f"“{_name(event)}” is in Jellyfin" + (f": {text}" if text else "")


def _subtitles(event: Event) -> str:
    return f"Subtitles for “{_name(event)}” are complete"


EVENTS = (
    EventSpec(
        events.TITLE_ADDED,
        Group.ACTIVITY,
        Localized(de="Titel hinzugefügt", en="Title added"),
        link=TITLES,
        describe=_english(lambda e: f"“{_name(e)}” added in {_service(e)}"),
    ),
    EventSpec(
        events.TITLE_REMOVED,
        Group.ACTIVITY,
        Localized(de="Titel entfernt", en="Title removed"),
        link=TITLES,
        describe=_english(lambda e: f"“{_name(e)}” removed from {_service(e)}"),
    ),
    EventSpec(
        events.REQUEST_CREATED,
        Group.ACTIVITY,
        Localized(de="Neue Anfrage", en="New request"),
        link=TITLES,
        describe=_requested,
    ),
    EventSpec(
        events.REQUEST_APPROVED,
        Group.ACTIVITY,
        Localized(de="Anfrage freigegeben", en="Request approved"),
        link=TITLES,
        describe=_english(lambda e: f"Request for “{_name(e)}”{_request_seasons(e)} approved"),
    ),
    EventSpec(
        events.REQUEST_DECLINED,
        Group.ACTIVITY,
        Localized(de="Anfrage abgelehnt", en="Request declined"),
        link=TITLES,
        describe=_english(lambda e: f"Request for “{_name(e)}”{_request_seasons(e)} declined"),
    ),
    EventSpec(
        events.REQUEST_FAILED,
        Group.ATTENTION,
        Localized(de="Anfrage fehlgeschlagen", en="Request failed"),
        link=TITLES,
        describe=_english(
            lambda e: f"Request for “{_name(e)}”{_request_seasons(e)} failed in Seerr"
        ),
    ),
    EventSpec(
        events.RELEASE_GRABBED,
        Group.ACTIVITY,
        Localized(de="Gefunden", en="Found"),
        link=TITLES,
        describe=_english(lambda e: f"“{_name(e)}” found{_scope(e)}"),
    ),
    EventSpec(
        events.DOWNLOAD_FAILED,
        Group.ATTENTION,
        Localized(de="Download fehlgeschlagen", en="Download failed"),
        link=TITLES,
        describe=_english(_failed_download),
    ),
    EventSpec(
        events.TITLE_IMPORTED,
        Group.ACTIVITY,
        Localized(de="Importiert", en="Imported"),
        link=TITLES,
        describe=_english(lambda e: f"“{_name(e)}” imported{_scope(e)}"),
    ),
    EventSpec(
        events.TITLE_AVAILABLE,
        Group.AVAILABLE,
        Localized(de="Jetzt in Jellyfin", en="Now in Jellyfin"),
        link=TITLES,
        describe=_english(_available),
    ),
    EventSpec(
        events.SUBTITLES_COMPLETE,
        Group.ACTIVITY,
        Localized(de="Untertitel vollständig", en="Subtitles complete"),
        link=TITLES,
        describe=_english(_subtitles),
    ),
)
