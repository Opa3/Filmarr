"""What the two history entries of the quality rules say as notifications."""

from datetime import UTC, datetime

from filmarr.core.notifications.catalog import Language, event_specs
from filmarr.core.notifications.messages import render
from filmarr.core.quality.service import APPLIED, SYNCED
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group

BASE = "https://filmarr.example.org"
AT = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)


def event(event_type: str, message: str, data: dict[str, object]) -> Event:
    return Event(
        id=3, event_type=event_type, message=message, data=data, actor="system", occurred_at=AT
    )


def test_both_entries_are_known_everyday_events_with_a_link_to_the_page() -> None:
    specs = event_specs()

    for name in (SYNCED, APPLIED):
        assert specs[name].group is Group.ACTIVITY
        assert specs[name].link == "/settings/quality"


def test_a_sync_names_what_was_written_in_both_languages() -> None:
    synced = event(
        SYNCED,
        "Die Qualitätsregeln wurden abgeglichen: Radarr (Formate, Profil)",
        {
            "services": {
                "radarr": {"state": "done", "changed": ["formats", "profile"]},
                "sonarr": {"state": "unchanged", "changed": []},
                "bazarr": {"state": "done", "changed": ["languages"]},
            }
        },
    )

    german = render(synced, language=Language.DE, base_url=BASE)
    english = render(synced, language=Language.EN, base_url=BASE)

    assert german is not None and english is not None
    assert german.title == "Qualitätsregeln abgeglichen"
    assert german.message == "Die Qualitätsregeln wurden abgeglichen: Radarr (Formate, Profil)"
    assert english.message == "The quality rules were written to Radarr, Bazarr"
    assert english.link == f"{BASE}/settings/quality"


def test_a_sync_without_details_still_has_a_sentence() -> None:
    bare = event(SYNCED, "Die Qualitätsregeln wurden abgeglichen: Radarr (Profil)", {})

    english = render(bare, language=Language.EN, base_url=BASE)

    assert english is not None
    assert english.message == "The quality rules were written to the services"


def test_applying_the_profile_says_how_many_titles_moved() -> None:
    applied = event(
        APPLIED,
        "Das Profil „Filmarr“ wurde auf Titel angewendet: 3 in Radarr, 1 in Sonarr",
        {"moved": {"radarr": 3, "sonarr": 1, "bazarr": 0}, "from": {}, "failed": []},
    )

    german = render(applied, language=Language.DE, base_url=BASE)
    english = render(applied, language=Language.EN, base_url=BASE)

    assert german is not None and english is not None
    assert german.title == "Profil auf Titel angewendet"
    assert english.message == "The profile “Filmarr” was put on titles: 3 in Radarr, 1 in Sonarr"


def test_applying_when_every_title_was_on_it_says_so() -> None:
    nothing = event(
        APPLIED,
        "Alle Titel hatten das Profil „Filmarr“ schon",
        {"moved": {"radarr": 0}, "from": {}, "failed": []},
    )

    english = render(nothing, language=Language.EN, base_url=BASE)

    assert english is not None
    assert english.message == "All titles were on the profile “Filmarr” already"


def test_applying_with_a_service_that_failed_says_so_in_english_too() -> None:
    partly = event(
        APPLIED,
        "Das Profil „Filmarr“ wurde auf Titel angewendet: 3 in Radarr; fehlgeschlagen: Sonarr",
        {"moved": {"radarr": 3}, "from": {}, "failed": ["sonarr"]},
    )
    nothing = event(
        APPLIED,
        "Das Profil „Filmarr“ wurde auf keinen Titel angewendet; fehlgeschlagen: Sonarr",
        {"moved": {}, "from": {}, "failed": ["sonarr", "bazarr"]},
    )

    first = render(partly, language=Language.EN, base_url=BASE)
    second = render(nothing, language=Language.EN, base_url=BASE)

    assert first is not None and second is not None
    assert first.message == "The profile “Filmarr” was put on titles: 3 in Radarr; failed: Sonarr"
    assert second.message == "The profile “Filmarr” was put on no title; failed: Sonarr, Bazarr"
