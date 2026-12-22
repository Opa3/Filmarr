"""Which events can be reported, and what their messages say."""

from collections.abc import Iterator
from types import ModuleType

import pytest

from filmarr.core.notifications import events as events_package
from filmarr.core.notifications.catalog import (
    EventSpec,
    Language,
    Localized,
    collect,
    event_specs,
    spec_for,
)
from filmarr.core.notifications.messages import message_for_test, render
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group
from tests.support import DropIn

BASE = "https://filmarr.example.org"


@pytest.fixture(autouse=True)
def _fresh_catalog() -> Iterator[None]:
    event_specs.cache_clear()
    yield
    event_specs.cache_clear()


def _event(event_type: str, message: str = "", **data: object) -> Event:
    return Event(id=42, event_type=event_type, message=message, data=dict(data), actor="system")


def _module(name: str, **attributes: object) -> ModuleType:
    module = ModuleType(name)
    for key, value in attributes.items():
        setattr(module, key, value)
    return module


def test_what_filmarr_reports_today() -> None:
    specs = event_specs()

    assert {"job.failed", "connection.down", "connection.up"} <= set(specs)
    assert specs["job.failed"].group is Group.ERROR
    assert specs["connection.down"].group is Group.SERVICE
    assert specs["connection.up"].group is Group.SERVICE
    for spec in specs.values():
        assert spec.title.de
        assert spec.title.en


def test_an_area_adds_its_events_in_a_file_of_its_own(drop_in: DropIn) -> None:
    drop_in(
        events_package,
        "probe",
        """
from filmarr.core.notifications.catalog import EventSpec, Localized
from filmarr.integrations.notify.base import Group

EVENTS = (
    EventSpec("probe.waiting", Group.APPROVAL, Localized(de="Wartet", en="Waiting"), link="/probe"),
)
""",
    )

    spec = spec_for("probe.waiting")

    assert spec is not None
    assert spec.group is Group.APPROVAL
    assert spec_for("job.failed") is not None, "the others stay"


def test_a_module_without_events_is_refused() -> None:
    with pytest.raises(TypeError, match="offers no EVENTS"):
        collect([_module("broken")])


def test_an_event_declared_twice_is_refused() -> None:
    spec = EventSpec("a.b", Group.ERROR, Localized(de="x", en="x"))
    with pytest.raises(TypeError, match="declared twice: one and two"):
        collect([_module("one", EVENTS=(spec,)), _module("two", EVENTS=(spec,))])


def test_events_must_be_specs() -> None:
    with pytest.raises(TypeError, match="not an EventSpec"):
        collect([_module("one", EVENTS=("a.b",))])


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (("nodot", Group.ERROR), "must look like"),
        (("a.b", Group.TEST), "test messages only"),
    ],
)
def test_specs_are_checked(arguments: tuple[str, Group], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        EventSpec(*arguments, Localized(de="x", en="x"))


def test_a_link_is_a_path() -> None:
    with pytest.raises(ValueError, match="path"):
        EventSpec("a.b", Group.ERROR, Localized(de="x", en="x"), link="https://x")


def test_the_text_of_the_history_by_default() -> None:
    message = render(
        _event("connection.down", "Radarr antwortet nicht"), language=Language.EN, base_url=BASE
    )

    assert message is not None
    assert message.title == "Service down"
    assert message.message == "Radarr antwortet nicht"
    assert message.group is Group.SERVICE
    assert message.link == f"{BASE}/settings/connections"
    assert message.path == "/settings/connections"
    assert message.key == "filmarr-event-42"
    assert message.event_type == "connection.down"


def test_without_an_own_address_there_is_no_link() -> None:
    message = render(
        _event("connection.up", "Radarr ist zurück"), language=Language.DE, base_url=""
    )

    assert message is not None
    assert message.title == "Dienst wieder da"
    assert message.link is None
    assert message.path == "/settings/connections", "Web Push opens the page anyway"


@pytest.mark.parametrize(
    ("event", "german", "english"),
    [
        (
            _event("connection.down", "Radarr ist nicht erreichbar", kind="radarr", state="down"),
            "Radarr ist nicht erreichbar",
            "Radarr is not reachable",
        ),
        (
            _event(
                "connection.down",
                "qBittorrent lässt Filmarr nicht herein",
                kind="qbittorrent",
                state="auth_failed",
            ),
            "qBittorrent lässt Filmarr nicht herein",
            "qBittorrent does not let Filmarr in",
        ),
        (
            _event("connection.up", "Kino ist wieder erreichbar", kind="jellyfin", name="Kino"),
            "Kino ist wieder erreichbar",
            "Kino is reachable again",
        ),
        (
            _event("connection.up", "Etwas ist wieder erreichbar", kind="fax"),
            "Etwas ist wieder erreichbar",
            "Etwas ist wieder erreichbar",
        ),
    ],
)
def test_the_state_of_a_service_in_both_languages(event: Event, german: str, english: str) -> None:
    in_german = render(event, language=Language.DE, base_url=BASE)
    in_english = render(event, language=Language.EN, base_url=BASE)

    assert in_german is not None
    assert in_english is not None
    assert (in_german.message, in_english.message) == (german, english)


def test_a_failed_job_in_both_languages() -> None:
    event = _event("job.failed", "…", kind="system.backup", attempts=2, error="OSError: disk full")

    german = render(event, language=Language.DE, base_url=BASE)
    english = render(event, language=Language.EN, base_url=BASE)

    assert german is not None
    assert english is not None
    assert german.message == (
        "Aufgabe system.backup ist nach 2 Versuchen fehlgeschlagen: OSError: disk full"
    )
    assert english.message == "Task system.backup failed after 2 attempts: OSError: disk full"
    assert english.link == f"{BASE}/system"


def test_events_nobody_declares_are_not_reported() -> None:
    assert render(_event("nobody.knows"), language=Language.DE, base_url=BASE) is None


def test_describe_can_skip_an_event_or_change_its_group_and_link(drop_in: DropIn) -> None:
    drop_in(
        events_package,
        "probe",
        """
from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group


def _describe(event: Event, language: Language) -> Description | None:
    if event.data.get("quiet"):
        return None
    return Description(
        f"{language.value}: {event.data['name']}", link="/titles/7", group=Group.ACTIVITY
    )


EVENTS = (
    EventSpec("probe.done", Group.AVAILABLE, Localized(de="da", en="here"), describe=_describe),
)
""",
    )

    message = render(_event("probe.done", name="Dune"), language=Language.EN, base_url=BASE)
    quiet = render(_event("probe.done", quiet=True), language=Language.EN, base_url=BASE)

    assert message is not None
    assert message.title == "here"
    assert message.message == "en: Dune"
    assert message.group is Group.ACTIVITY
    assert message.link == f"{BASE}/titles/7"
    assert quiet is None


def test_the_test_message() -> None:
    german = message_for_test(language=Language.DE, base_url=BASE)
    english = message_for_test(language=Language.EN, base_url="")

    assert german.group is Group.TEST
    assert german.title == "Testnachricht von Filmarr"
    assert german.link == f"{BASE}/settings/notifications"
    assert english.title == "Test message from Filmarr"
    assert english.link is None
    assert english.event_type is None
