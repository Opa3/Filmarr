"""The events of titles as notifications: group, link and the English text."""

from typing import Any

import pytest

from filmarr.core.notifications.catalog import Language, spec_for
from filmarr.core.titles.events import EVENT_TYPES
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group


def _event(event_type: str, message: str, title_id: int | None = 7, **data: Any) -> Event:
    return Event(event_type=event_type, message=message, data=data, title_id=title_id)


def _describe(event: Event, language: Language) -> tuple[str, str | None, Group]:
    spec = spec_for(event.event_type)
    assert spec is not None and spec.describe is not None
    description = spec.describe(event, language)
    assert description is not None
    return description.message, description.link, description.group or spec.group


def test_every_event_of_titles_is_declared() -> None:
    assert all(spec_for(event_type) is not None for event_type in EVENT_TYPES)


def test_german_is_the_sentence_of_the_history() -> None:
    event = _event("title.imported", "„Oppenheimer“ importiert", kind="movie", name="Oppenheimer")

    assert _describe(event, Language.DE) == (
        "„Oppenheimer“ importiert",
        "/titles/7",
        Group.ACTIVITY,
    )


@pytest.mark.parametrize(
    ("event_type", "data", "english", "group"),
    [
        (
            "title.imported",
            {
                "kind": "series",
                "name": "Severance",
                "seasons": [2],
                "episodes": [{"season": 2, "episode": n} for n in range(5, 11)],
            },
            "“Severance” imported: 6 episodes (season 2)",
            Group.ACTIVITY,
        ),
        (
            "title.available",
            {"kind": "series", "name": "Severance", "episodes": 19, "new_episodes": 6},
            "“Severance”: 6 episodes new in Jellyfin",
            Group.AVAILABLE,
        ),
        (
            "title.available",
            {
                "kind": "series",
                "name": "Dark",
                "episodes": 26,
                "new_episodes": 26,
                "seasons": {"1": 10, "2": 8, "3": 8},
            },
            "“Dark” is in Jellyfin: 26 episodes (seasons 1, 2 and 3)",
            Group.AVAILABLE,
        ),
        (
            "title.available",
            {"kind": "movie", "name": "Oppenheimer"},
            "“Oppenheimer” is in Jellyfin",
            Group.AVAILABLE,
        ),
        (
            "download.failed",
            {"kind": "movie", "name": "Anatomy of a Fall", "reason": "Unpacking failed"},
            "Download of “Anatomy of a Fall” failed: Unpacking failed",
            Group.ATTENTION,
        ),
        (
            "request.failed",
            {"kind": "series", "name": "The Bear", "seasons": [4]},
            "Request for “The Bear” (season 4) failed in Seerr",
            Group.ATTENTION,
        ),
        (
            "title.added",
            {"kind": "movie", "name": "Poor Things", "service": "radarr"},
            "“Poor Things” added in Radarr",
            Group.ACTIVITY,
        ),
        (
            "subtitles.complete",
            {"kind": "movie", "name": "Oppenheimer", "languages": ["de"]},
            "Subtitles for “Oppenheimer” are complete",
            Group.ACTIVITY,
        ),
    ],
)
def test_english_is_built_from_the_data(
    event_type: str, data: dict[str, Any], english: str, group: Group
) -> None:
    message, link, found_group = _describe(_event(event_type, "deutsch", **data), Language.EN)

    assert (message, link, found_group) == (english, "/titles/7", group)


def test_a_request_that_waits_is_a_question() -> None:
    waiting = _event(
        "request.created",
        "x",
        kind="movie",
        name="Poor Things",
        status="pending",
        requested_by="Ben",
    )
    approved_at_once = _event(
        "request.created", "x", kind="movie", name="Dune", status="approved", requested_by="Alex"
    )

    assert _describe(waiting, Language.EN) == (
        "Ben requested “Poor Things”",
        "/titles/7",
        Group.APPROVAL,
    )
    assert _describe(approved_at_once, Language.EN)[2] is Group.ACTIVITY


def test_an_event_without_a_title_links_to_the_list() -> None:
    event = _event("title.removed", "x", title_id=None, kind="movie", name="X", service="radarr")

    assert _describe(event, Language.EN)[1] == "/titles"
