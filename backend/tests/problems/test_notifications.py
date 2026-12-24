"""Which interventions become notifications, and what they say in both languages."""

from datetime import UTC, datetime

from filmarr.core.notifications.catalog import Language, event_specs
from filmarr.core.notifications.messages import render
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group

BASE = "https://filmarr.example.org"
AT = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)


def event(
    event_type: str,
    message: str,
    facts: dict[str, object] | None = None,
    *,
    actor: str = "system",
    **data: object,
) -> Event:
    return Event(
        id=7,
        event_type=event_type,
        message=message,
        data={**(facts or {}), **data},
        actor=actor,
        title_id=5,
        occurred_at=AT,
    )


def opened(problem: str, **data: object) -> Event:
    facts: dict[str, object] = {
        "problem": problem,
        "kind": "movie",
        "name": "The Zone of Interest",
        "year": 2023,
        **data,
    }
    return event("problem.opened", "Satz.", facts)


def test_an_import_that_hangs_asks_for_attention() -> None:
    hanging = opened(
        "import_blocked",
        service="radarr",
        detail="Not an upgrade for existing movie file",
        since="2026-12-10T12:00:00+00:00",
    )

    german = render(hanging, language=Language.DE, base_url=BASE)
    english = render(hanging, language=Language.EN, base_url=BASE)

    assert german is not None and english is not None
    assert german.group is Group.ATTENTION
    assert (german.title, german.message) == ("Eingriff nötig", "Satz.")
    assert english.message == (
        "Radarr does not import “The Zone of Interest” (film, 2023) by itself: "
        "Not an upgrade for existing movie file."
    )
    assert english.link == f"{BASE}/problems"


def test_a_standstill_says_for_how_long() -> None:
    stalled = opened(
        "stalled", reason="no_data", since="2026-12-10T12:30:00+00:00", service="radarr"
    )

    english = render(stalled, language=Language.EN, base_url=BASE)

    assert english is not None
    assert english.message == (
        "The download of “The Zone of Interest” (film, 2023) has got no data for 2 h."
    )


def test_what_the_history_already_reports_is_not_reported_twice() -> None:
    for problem in ("download_failed", "request_failed", "approval"):
        assert render(opened(problem), language=Language.DE, base_url=BASE) is None
    down = event("problem.opened", "Radarr ist nicht erreichbar.", problem="service")
    down.data["subject"] = "connection"
    assert render(down, language=Language.DE, base_url=BASE) is None
    disk = event(
        "problem.opened",
        "In /srv sind nur noch 3 GB frei.",
        problem="service",
        subject="disk",
        path="/srv",
        free_bytes=3 * 1024**3,
        service="radarr",
    )
    disk.title_id = None
    english = render(disk, language=Language.EN, base_url=BASE)
    assert english is not None and english.message == "Only 3 GB are free in /srv (Radarr)."


def test_back_after_putting_off_is_reported_but_not_a_persons_own_reopening() -> None:
    by_time = event("problem.reopened", "Eingriff bei „Dune“ wieder offen", name="Dune")
    by_person = event(
        "problem.reopened", "Eingriff bei „Dune“ wieder offen", actor="user:alex", name="Dune"
    )

    english = render(by_time, language=Language.EN, base_url=BASE)
    assert english is not None and english.message == "The intervention for “Dune” is open again"
    assert render(by_person, language=Language.EN, base_url=BASE) is None


def test_what_was_done_is_an_everyday_step() -> None:
    grabbed = event(
        "action.release_grabbed",
        "Hermes hat … geladen",
        actor="hermes",
        name="Dune",
        kind="movie",
        release="Dune.2021.2160p",
        replaced=["Dune.2021.1080p"],
    )

    english = render(grabbed, language=Language.EN, base_url=BASE)

    assert english is not None
    assert english.group is Group.ACTIVITY
    assert english.message == (
        "Hermes loaded “Dune.2021.2160p” for “Dune” (film); the old download was removed and "
        "blocked"
    )
    assert event_specs()["problem.resolved"].group is Group.ACTIVITY


def test_a_stuck_download_that_was_let_go_of_is_told_in_both_languages() -> None:
    healed = event(
        "problem.healed",
        "Der Download von „The Zone of Interest“ (Film, 2023) stand seit 2 Tagen still.",
        problem="stalled",
        kind="movie",
        name="The Zone of Interest",
        year=2023,
        service="radarr",
        progress=20,
        hours=50,
        tries=1,
        max_tries=3,
    )

    german = render(healed, language=Language.DE, base_url=BASE)
    english = render(healed, language=Language.EN, base_url=BASE)

    assert german is not None and english is not None
    assert german.group is english.group is Group.ATTENTION
    assert (german.title, german.message) == (
        "Hängender Download ersetzt",
        "Der Download von „The Zone of Interest“ (Film, 2023) stand seit 2 Tagen still.",
    )
    assert english.title == "Stuck download replaced"
    assert english.message == (
        "The download of “The Zone of Interest” (film, 2023) had stood still for 2 days "
        "(20 % loaded). Filmarr removed it and blocked the release, Radarr searches for another "
        "(attempt 1 of 3)."
    )
    assert german.link == english.link == f"{BASE}/titles/5"


def test_a_stuck_download_without_a_title_links_the_interventions() -> None:
    healed = event("problem.healed", "Satz.", service="sonarr", release="Severance.S02.1080p")
    healed.title_id = None

    english = render(healed, language=Language.EN, base_url=BASE)

    assert english is not None
    assert english.message.startswith("The download of “Severance.S02.1080p” had stood still")
    assert english.link == f"{BASE}/problems"


def test_a_replaced_file_says_whether_another_is_on_its_way() -> None:
    facts: dict[str, object] = {"kind": "movie", "name": "Arrival", "year": 2016}

    def message(**data: object) -> str:
        replaced = event("action.file_replaced", "Satz.", {**facts, "service": "radarr", **data})
        english = render(replaced, language=Language.EN, base_url=BASE)
        assert english is not None and english.group is Group.ACTIVITY
        return english.message.removeprefix("system ")

    assert message(deleted=True, blocklisted=True, search=True) == (
        "deleted the file of “Arrival” (film, 2016) and blocked its release, "
        "Radarr searches for another"
    )
    assert message(deleted=True, search=False, error="unreachable").endswith(
        "the file of “Arrival” (film, 2016); the new search failed"
    )
    assert message(deleted=False, search=True) == (
        "had Radarr search for “Arrival” (film, 2016) again"
    )
