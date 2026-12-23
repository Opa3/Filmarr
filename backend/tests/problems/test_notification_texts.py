"""The English sentences of intervention events that have no title of their own."""

from datetime import UTC, datetime

import pytest

from filmarr.core.notifications.catalog import Language
from filmarr.core.notifications.messages import render
from filmarr.db.models.events import Event


@pytest.mark.parametrize(
    ("data", "what"),
    [
        ({"problem": "subtitles_missing", "count": 3}, "missing subtitles"),
        ({"problem": "report", "media_name": "Dune"}, "“Dune”"),
        ({"problem": "service", "service": "radarr", "subject": "health"}, "Radarr"),
        ({"problem": "approval"}, "a request"),
        ({"problem": "stalled", "release": "Dune.2021.1080p"}, "“Dune.2021.1080p”"),
        ({"problem": "stalled"}, "a download"),
    ],
)
def test_a_card_without_a_title_is_named_by_what_it_is_about(
    data: dict[str, object], what: str
) -> None:
    resolved = Event(
        id=1,
        event_type="problem.resolved",
        message="Eingriff erledigt",
        data=data,
        actor="system",
        occurred_at=datetime(2026, 12, 23, tzinfo=UTC),
    )

    english = render(resolved, language=Language.EN, base_url="https://filmarr.example.org")

    assert english is not None
    assert english.message == f"The intervention for {what} is resolved"
