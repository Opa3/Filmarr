"""What an area declares about its events, and how the declarations are found.

The history (table ``events``) is the only source of notifications. Which of its events are
reported, in which group and with which title, says the area that writes them, in a module of
its own under ``core/notifications/events/``::

    # core/notifications/events/requests.py
    EVENTS = (
        EventSpec(
            "request.pending",
            Group.APPROVAL,
            Localized(de="Anfrage wartet auf Freigabe", en="Request awaits approval"),
            link="/requests",
        ),
    )

A module there is found by itself (``filmarr.discovery``); no list is shared between areas.
"""

import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from importlib import import_module
from types import ModuleType

from filmarr.db.models.events import Event
from filmarr.discovery import submodules
from filmarr.integrations.notify.base import Group

EVENTS_PACKAGE = "filmarr.core.notifications.events"


class Language(StrEnum):
    """Language of the messages."""

    DE = "de"
    EN = "en"


@dataclass(frozen=True, slots=True)
class Localized:
    """A text in both languages."""

    de: str
    en: str

    def __call__(self, language: Language) -> str:
        return self.en if language is Language.EN else self.de


@dataclass(frozen=True, slots=True)
class Description:
    """What ``EventSpec.describe`` makes of one event."""

    message: str
    """The text below the title. Plain text, never credentials or download links."""
    link: str | None = None
    """Page of Filmarr as a path (``/system``). ``None``: the link of the spec."""
    group: Group | None = None
    """For an event whose group depends on its data. ``None``: the group of the spec."""


type Describe = Callable[[Event, Language], Description | None]
"""Text (and, if needed, link and group) of one event. ``None``: this one is not reported."""


@dataclass(frozen=True, slots=True)
class EventSpec:
    """One kind of event that can become a notification."""

    event_type: str
    """As in the history: ``area.what``."""
    group: Group
    title: Localized
    link: str | None = None
    """Page of Filmarr the message links to, as a path (``/settings/connections``)."""
    describe: Describe | None = None
    """Left out: the text of the history event (as the area wrote it) and ``link``."""

    def __post_init__(self) -> None:
        area, dot, what = self.event_type.partition(".")
        if not (area and dot and what):
            raise ValueError(f"event type {self.event_type!r} must look like 'area.what'")
        if self.group is Group.TEST:
            raise ValueError(f"{self.event_type}: the group 'test' is for test messages only")
        if self.link is not None and not self.link.startswith("/"):
            raise ValueError(f"{self.event_type}: the link must be a path starting with '/'")


def collect(modules: Iterable[ModuleType]) -> dict[str, EventSpec]:
    """The specs of ``modules`` by event type. Each module offers ``EVENTS``."""
    specs: dict[str, EventSpec] = {}
    owners: dict[str, str] = {}
    for module in modules:
        name = module.__name__
        events = getattr(module, "EVENTS", None)
        if events is None:
            raise TypeError(f"{name} offers no EVENTS")
        for spec in events:
            if not isinstance(spec, EventSpec):
                raise TypeError(f"{name}: EVENTS holds {spec!r}, not an EventSpec")
            if spec.event_type in specs:
                raise TypeError(
                    f"event {spec.event_type!r} is declared twice: {owners[spec.event_type]} "
                    f"and {name}"
                )
            specs[spec.event_type] = spec
            owners[spec.event_type] = name
    return specs


@cache
def event_specs() -> Mapping[str, EventSpec]:
    """Every declared event by type, from the modules of ``core/notifications/events/``."""
    package = sys.modules.get(EVENTS_PACKAGE) or import_module(EVENTS_PACKAGE)
    return collect(submodules(package))


def spec_for(event_type: str) -> EventSpec | None:
    return event_specs().get(event_type)
