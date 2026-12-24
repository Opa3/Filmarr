"""What Filmarr tells the agent by itself (reports, "Rückmeldungen").

Like every notification, a report starts from an event of the history. The channel
``channels/hermes.py`` asks ``report_for`` for each new event and posts what comes back, signed,
to the agent's webhook (``integrations/notify/hermes.py``); attempts and the log are the
dispatcher's (``core/notifications/dispatch.py``).

Which events become which report says the area, in a module of its own in this package, found
by itself like the events of the notifications::

    # core/hermes/reports/interventions.py (FP-14)
    REPORTS = (ReportSpec(("intervention.opened",), build_decision),)

A ``ReportSpec`` names its events and a function that builds the report from a
``ReportContext``, or returns ``None`` when this one is not worth telling. ``followed_only``
(the default) lets through only events of titles the agent follows (``follow.py``). Kinds of
reports are plain words (``available``), so a new area adds its own without changing a shared
list. ``docs/hermes.md`` lists them.

Each report carries a finished sentence (``text``) in the language of ``hermes.language`` and the
facts next to it (``payload``) for an agent that words the message itself.
"""

import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.hermes.base import compact
from filmarr.core.hermes.follow import follows
from filmarr.core.hermes.texts import label, say
from filmarr.core.hermes.words import tidy
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.hermes import (
    HermesLanguage,
    HermesReportSettings,
    HermesSettings,
)
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleRequest
from filmarr.discovery import submodules

SOURCE = "filmarr"
TEST = "test"


@dataclass(frozen=True, slots=True)
class Report:
    kind: str
    text: str
    """The whole message as a sentence, ready to be passed on."""
    payload: dict[str, Any]
    """What goes to the webhook: ``text`` and the facts."""


@dataclass(frozen=True, slots=True)
class ReportContext:
    """What a report is built from."""

    session: AsyncSession
    event: Event
    title: Title | None
    """The title of the event, if it has one."""
    hermes: HermesSettings
    reports: HermesReportSettings
    base_url: str
    """Filmarr's own address for links, empty if there is none."""
    now: datetime

    @property
    def language(self) -> HermesLanguage:
        return self.hermes.language

    def say(self, key: str, **params: Any) -> str:
        return say(self.language, key, **params)

    def link(self, path: str) -> str | None:
        return f"{self.base_url}{path}" if self.base_url else None

    def label(self) -> str:
        """``„Dune“ (Film, 2021)`` for the title of the event."""
        title = self.title
        if title is None:
            name = self.event.data.get("name")
            kind = self.event.data.get("kind")
            return label(
                self.language,
                name if isinstance(name, str) and name else "?",
                kind if kind in ("movie", "series") else "movie",
                None,
            )
        return label(self.language, title.name or "?", title.kind.value, title.year)

    async def requests(self) -> list[TitleRequest]:
        """The requests of the title, newest first."""
        if self.title is None:
            return []
        found = await self.session.scalars(
            select(TitleRequest)
            .where(TitleRequest.title_id == self.title.id)
            .order_by(TitleRequest.requested_at.desc(), TitleRequest.id.desc())
        )
        return list(found.all())

    def report(self, kind: str, text: str, **facts: Any) -> Report:
        """A report of ``kind`` with ``text`` and the facts every report carries. Texts of others
        go out as one line without hidden characters (``core/hermes/words.py``)."""
        title = self.title
        payload: dict[str, Any] = {
            "source": SOURCE,
            "event_type": event_type(kind, self.event),
            "kind": kind,
            "text": text,
            "language": self.language.value,
            "occurred_at": self.event.occurred_at.isoformat(),
            "title": compact(
                {
                    "title_id": title.id,
                    "kind": title.kind.value,
                    "name": title.name or None,
                    "year": title.year,
                    "tmdb_id": title.tmdb_id,
                    "tvdb_id": title.tvdb_id,
                    "status": title.status.value,
                }
            )
            if title is not None
            else None,
            "link": self.link(f"/titles/{title.id}") if title is not None else None,
            **facts,
        }
        payload = tidy(compact(payload))
        return Report(kind=kind, text=payload["text"], payload=payload)


def event_type(kind: str, event: Event) -> str:
    """``event_type`` of the webhook, which Hermes can filter routes by: ``request.<kind>`` for
    titles (as AudioARR does), ``service.<down|up>`` for services."""
    if kind == "service":
        return event.event_type.replace("connection.", "service.")
    return f"request.{kind}"


type Build = Callable[[ReportContext], Awaitable[Report | None]]


@dataclass(frozen=True, slots=True)
class ReportSpec:
    event_types: tuple[str, ...]
    build: Build
    followed_only: bool = True
    """Only for titles the agent follows. ``False`` for events without a title (a service
    went down)."""


@cache
def specs() -> Mapping[str, ReportSpec]:
    """Every report spec by event type, from the modules of this package."""
    found: dict[str, ReportSpec] = {}
    for module in submodules(sys.modules[__name__]):
        for spec in getattr(module, "REPORTS", ()):
            for name in spec.event_types:
                if name in found:
                    raise TypeError(f"event {name!r} is reported twice ({module.__name__})")
                found[name] = spec
    return found


def reported(event_type: str) -> bool:
    """Whether any report starts from events of this type. Cheap, for ``wants``."""
    return event_type in specs()


async def context_for(
    session: AsyncSession, event: Event, settings: SettingsStore, *, base_url: str, now: datetime
) -> ReportContext:
    title = await session.get(Title, event.title_id) if event.title_id is not None else None
    return ReportContext(
        session=session,
        event=event,
        title=title,
        hermes=settings.get(HermesSettings),
        reports=settings.get(HermesReportSettings),
        base_url=base_url,
        now=now,
    )


async def applies(context: ReportContext) -> bool:
    """Whether the event of ``context`` may become a report: some spec takes it, and the agent
    follows its title. The report itself may still come out empty."""
    spec = specs().get(context.event.event_type)
    if spec is None:
        return False
    if not spec.followed_only:
        return True
    if context.title is None:
        return False
    return await follows(context.session, context.title, context.hermes, context.reports)


async def report_for(context: ReportContext) -> Report | None:
    """The report of the event of ``context``, ``None`` if the agent gets none."""
    if not await applies(context):
        return None
    return await specs()[context.event.event_type].build(context)


def test_report(language: HermesLanguage) -> Report:
    """What "Rückmeldung testen" sends, in the shape of a report."""
    text = say(language, "report.test")
    return Report(
        kind=TEST,
        text=text,
        payload={
            "source": SOURCE,
            "event_type": TEST,
            "kind": TEST,
            "text": text,
            "language": language.value,
        },
    )
