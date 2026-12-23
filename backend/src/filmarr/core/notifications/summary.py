"""The weekly summary: what arrived, what hangs, what waits for a decision (FP-15.4, #74).

Once a week one message over the channels of the admins instead of many small ones. Switched
on with weekday and time in the section ``summary`` (Einstellungen → Benachrichtigungen); the
time is meant in the time zone of the server (``TZ``). It travels like every other message:
the summary becomes the event ``summary.weekly`` in the history, and ``notify.collect`` and
``notify.send`` deliver it over every channel that has the group "Wochenübersicht" in its rules
(``core/notifications/events/summary.py``). So the log, the retries and "only send what did not
arrive" are the same as for any message.

What a summary holds, always for the seven days before it:

- **arrived**: films and series that came into Jellyfin (``title.available``), with the seasons
  that came and who asked for them.
- **stuck**: requests that are approved, older than seven days and not in Jellyfin yet, with
  where they stand. Titles that wait for their release and titles with an open intervention
  are left out (the intervention stands under "waiting").
- **waiting**: requests that wait for approval, and the open interventions (the decisions of
  the page "Eingriffe") with their reason in one sentence.

Who asked is named as the person (FP-22, ``core/people/names.py``). Each list shows eight
entries, then "und N weitere". A summary with nothing in it is not sent, unless someone presses
"Jetzt eine senden". In the demo world (``FILMARR_DEMO=1``) nothing is written or sent; the
page only shows what would go out.
"""

import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta, tzinfo
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import record
from filmarr.core.notifications.catalog import Language
from filmarr.core.people.names import PeopleNames, people_names
from filmarr.core.problems import texts as problem_texts
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.summary import SummarySettings, Weekday, time_of_day
from filmarr.core.titles.events import TITLE_AVAILABLE
from filmarr.db.base import utcnow
from filmarr.db.models.events import Event
from filmarr.db.models.notifications import NotificationCursor
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title, TitleRequest, TitleStatus

EVENT_TYPE = "summary.weekly"
CURSOR = "summary"
"""Row of ``notification_cursors``: ``position`` is the schedule (weekday and time as one
number), ``checked_at`` the next time a summary is due."""
PERIOD = timedelta(days=7)
STUCK_AFTER = timedelta(days=7)
"""An approved request counts as stuck once it is this old and not in Jellyfin."""
TITLES_SHOWN = 8
"""Entries per list; the rest is counted ("und 3 weitere")."""
PATH = "/"
"""Page the message links to: the overview shows all three."""
DECIDE_PATH = "/problems"
"""Where it links to instead while something waits for a decision."""

_NOT_STUCK = (
    TitleStatus.AVAILABLE,
    TitleStatus.COMPLETE,
    TitleStatus.UPCOMING,
    TitleStatus.DECLINED,
    TitleStatus.REMOVED,
)
"""In Jellyfin, waiting for its release, or gone: nothing hangs."""


# --- When ---------------------------------------------------------------------------------


def local_zone() -> tzinfo:
    """The time zone weekday and time are meant in: ``TZ``, else what the system uses now."""
    name = os.environ.get("TZ", "").strip().removeprefix(":")
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return datetime.now().astimezone().tzinfo or UTC


def zone_name(zone: tzinfo, now: datetime) -> str:
    """Name of the zone for people, e.g. ``Europe/Berlin``."""
    if isinstance(zone, ZoneInfo):
        return zone.key
    return now.astimezone(zone).tzname() or "UTC"


def next_slot(after: datetime, day: Weekday, at: str, zone: tzinfo) -> datetime:
    """The first ``day`` at ``at`` (``HH:MM`` in ``zone``) that lies after ``after``, in UTC."""
    hour, minute = time_of_day(at)
    local = after.astimezone(zone)
    date = local.date() + timedelta(days=(day.number - local.weekday()) % 7)
    slot = datetime.combine(date, time(hour, minute), tzinfo=zone)
    if slot <= after:
        slot = datetime.combine(date + timedelta(days=7), time(hour, minute), tzinfo=zone)
    return slot.astimezone(UTC)


def schedule_signature(day: Weekday, at: str) -> int:
    """Weekday and time as one number, to notice that the schedule was changed."""
    hour, minute = time_of_day(at)
    return day.number * 24 * 60 + hour * 60 + minute


# --- What is in it ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Part:
    """One list of a summary: the entries shown and how many there are in all."""

    items: tuple[dict[str, Any], ...] = ()
    total: int = 0

    def data(self) -> dict[str, Any]:
        return {"items": list(self.items), "total": self.total}

    @classmethod
    def of(cls, raw: object) -> "Part":
        if not isinstance(raw, Mapping):
            return cls()
        items = raw.get("items")
        total = raw.get("total")
        shown = (
            tuple(item for item in items if isinstance(item, dict))
            if isinstance(items, list)
            else ()
        )
        return cls(shown, total if isinstance(total, int) else len(shown))


@dataclass(frozen=True, slots=True)
class Summary:
    """What a summary holds. Stored as ``data`` of the event ``summary.weekly``, so the message
    can be written in the language that applies when it is sent."""

    arrived: Part = field(default_factory=Part)
    stuck: Part = field(default_factory=Part)
    approvals: Part = field(default_factory=Part)
    decisions: Part = field(default_factory=Part)

    @property
    def empty(self) -> bool:
        return not (
            self.arrived.total or self.stuck.total or self.approvals.total or self.decisions.total
        )

    def data(self) -> dict[str, Any]:
        return {
            "arrived": self.arrived.data(),
            "stuck": self.stuck.data(),
            "approvals": self.approvals.data(),
            "decisions": self.decisions.data(),
        }

    @classmethod
    def of(cls, data: Mapping[str, Any]) -> "Summary":
        return cls(
            arrived=Part.of(data.get("arrived")),
            stuck=Part.of(data.get("stuck")),
            approvals=Part.of(data.get("approvals")),
            decisions=Part.of(data.get("decisions")),
        )


def _part(items: Sequence[dict[str, Any]]) -> Part:
    return Part(tuple(items[:TITLES_SHOWN]), len(items))


def _days(span: timedelta) -> int:
    return max(0, span.days)


def _title(title: Title) -> dict[str, Any]:
    return {"name": title.name or "?", "kind": title.kind.value, "year": title.year}


class _Requesters:
    """Who asked for each title, as people (``core/people/names.py``)."""

    def __init__(self, names: PeopleNames, requests: Iterable[TitleRequest]) -> None:
        self._by_title: dict[int, list[str]] = {}
        for request in requests:
            if request.status == "declined":
                continue
            name = names.requester(request.requested_by_id, request.requested_by_name)
            if name:
                found = self._by_title.setdefault(request.title_id, [])
                if name not in found:
                    found.append(name)

    def of(self, title_id: int | None) -> list[str]:
        return list(self._by_title.get(title_id, [])) if title_id is not None else []


async def build_summary(session: AsyncSession, *, now: datetime) -> Summary:
    """What happened in the seven days before ``now``, and what hangs and waits now."""
    since = now - PERIOD
    names = await people_names(session)

    arrivals = (
        await session.scalars(
            select(Event)
            .where(Event.event_type == TITLE_AVAILABLE, Event.occurred_at >= since)
            .order_by(Event.occurred_at.desc(), Event.id.desc())
        )
    ).all()
    problems = (
        await session.scalars(
            select(Problem)
            .where(Problem.state == ProblemState.OPEN, Problem.kind != ProblemKind.APPROVAL)
            .order_by(Problem.opened_at, Problem.id)
        )
    ).all()
    open_requests = (
        await session.execute(
            select(TitleRequest, Title)
            .join(Title, Title.id == TitleRequest.title_id)
            .where(TitleRequest.status.in_(("pending", "approved")))
            .order_by(TitleRequest.requested_at, TitleRequest.id)
        )
    ).all()
    title_ids = {event.title_id for event in arrivals if event.title_id is not None}
    title_ids |= {row.title_id for row in problems if row.title_id is not None}
    titles = (
        {
            title.id: title
            for title in (await session.scalars(select(Title).where(Title.id.in_(title_ids)))).all()
        }
        if title_ids
        else {}
    )
    requests = (
        await session.scalars(
            select(TitleRequest).where(
                TitleRequest.title_id.in_(title_ids | {title.id for _, title in open_requests})
            )
        )
    ).all()
    asked = _Requesters(names, requests)

    return Summary(
        arrived=_part(_arrived(arrivals, titles, asked)),
        stuck=_part(_stuck(open_requests, problems, title_ids_of(arrivals), asked, now)),
        approvals=_part(_approvals(open_requests, asked, now)),
        decisions=_part(_decisions(problems, titles, asked, now)),
    )


def _arrived(
    events: Sequence[Event], titles: Mapping[int, Title], asked: _Requesters
) -> list[dict[str, Any]]:
    """One entry per title, newest first, with every season that came in the week."""
    entries: dict[object, dict[str, Any]] = {}
    for event in events:
        key: object = event.title_id if event.title_id is not None else event.data.get("name")
        title = titles.get(event.title_id) if event.title_id is not None else None
        entry = entries.get(key)
        if entry is None:
            if title is not None:
                entry = _title(title)
            else:
                year = event.data.get("year")
                entry = {
                    "name": str(event.data.get("name") or "?"),
                    "kind": str(event.data.get("kind") or "movie"),
                    "year": year if isinstance(year, int) else None,
                }
            entry["seasons"] = []
            entry["by"] = asked.of(event.title_id)
            entries[key] = entry
        seasons = event.data.get("new_seasons")
        if isinstance(seasons, list):
            for season in seasons:
                if isinstance(season, int) and season not in entry["seasons"]:
                    entry["seasons"].append(season)
    for entry in entries.values():
        entry["seasons"].sort()
    return list(entries.values())


def _by_title(rows: Iterable[Any], status: str) -> dict[int, tuple[Title, datetime]]:
    """The titles of the requests with this status, with the oldest request of each."""
    found: dict[int, tuple[Title, datetime]] = {}
    for request, title in rows:
        if request.status != status:
            continue
        if title.id not in found or request.requested_at < found[title.id][1]:
            found[title.id] = (title, request.requested_at)
    return found


def title_ids_of(events: Iterable[Event]) -> set[int]:
    return {event.title_id for event in events if event.title_id is not None}


def _stuck(
    rows: Sequence[Any],
    problems: Sequence[Problem],
    arrived: set[int],
    asked: _Requesters,
    now: datetime,
) -> list[dict[str, Any]]:
    """Approved requests older than a week, not in Jellyfin. Left out: what waits for its
    release, what has an open intervention (listed under "waiting"), and what came into
    Jellyfin this week (a series that arrives season by season moves)."""
    left_out = arrived | {row.title_id for row in problems if row.title_id is not None}
    entries = []
    for title, requested_at in _by_title(rows, "approved").values():
        if title.status in _NOT_STUCK or title.id in left_out or now - requested_at < STUCK_AFTER:
            continue
        entries.append(
            {
                **_title(title),
                "status": title.status.value,
                "days": _days(now - requested_at),
                "by": asked.of(title.id),
            }
        )
    entries.sort(key=lambda entry: -int(entry["days"]))
    return entries


def _approvals(rows: Sequence[Any], asked: _Requesters, now: datetime) -> list[dict[str, Any]]:
    entries = [
        {**_title(title), "days": _days(now - requested_at), "by": asked.of(title.id)}
        for title, requested_at in _by_title(rows, "pending").values()
    ]
    entries.sort(key=lambda entry: -int(entry["days"]))
    return entries


def _decisions(
    problems: Sequence[Problem], titles: Mapping[int, Title], asked: _Requesters, now: datetime
) -> list[dict[str, Any]]:
    """Each open intervention as its sentence, in both languages: the reason depends on how
    long it waits, so it is written now."""
    entries = []
    for row in problems:
        title = titles.get(row.title_id) if row.title_id is not None else None
        since = row.since  # as on the card: when the cause began, not when it was shown
        data = dict(row.data)
        if title is not None:
            data.setdefault("title_kind", title.kind.value)
        sentences = {
            language: problem_texts.reason(
                language,
                row.kind,
                data,
                name=title.name if title is not None else None,
                year=title.year if title is not None else None,
                detail=row.detail,
                since=since,
                now=now,
            )
            for language in ("de", "en")
        }
        entries.append({**sentences, "by": asked.of(row.title_id)})
    return entries


# --- Texts --------------------------------------------------------------------------------

_TEXTS: dict[str, dict[str, str]] = {
    "de": {
        "title": "Wochenübersicht",
        "arrived": "Neu in Jellyfin ({count}):",
        "stuck": "Hängt seit mehr als einer Woche ({count}):",
        "waiting": "Wartet auf eine Entscheidung ({count}):",
        "more": "und {count} weitere",
        "seasons.one": "Staffel {seasons}",
        "seasons.many": "Staffeln {seasons}",
        "by": "angefragt von {people}",
        "stuck.line": "{label}, {asked} vor {days} Tagen: {state}",
        "asked": "angefragt",
        "asked.by": "angefragt von {people}",
        "approval.line": "{label} wartet {since} auf Freigabe",
        "since.0": "seit heute",
        "since.1": "seit einem Tag",
        "since.n": "seit {days} Tagen",
        "decision.by": "{sentence} Angefragt von {people}.",
        "state.approved": "noch nicht bei Radarr oder Sonarr",
        "state.wanted": "gesucht, noch nichts gefunden",
        "state.unmonitored": "wird nicht überwacht",
        "state.downloading": "wird geladen",
        "state.importing": "wartet auf den Import",
        "state.imported": "importiert, aber noch nicht in Jellyfin",
        "state.partial": "erst teilweise da",
        "state.other": "noch nicht in Jellyfin",
        "nothing": "In den letzten sieben Tagen kam nichts Neues, nichts hängt, nichts wartet.",
    },
    "en": {
        "title": "Weekly summary",
        "arrived": "New in Jellyfin ({count}):",
        "stuck": "Stuck for more than a week ({count}):",
        "waiting": "Waiting for a decision ({count}):",
        "more": "and {count} more",
        "seasons.one": "season {seasons}",
        "seasons.many": "seasons {seasons}",
        "by": "requested by {people}",
        "stuck.line": "{label}, {asked} {days} days ago: {state}",
        "asked": "requested",
        "asked.by": "requested by {people}",
        "approval.line": "{label} has been waiting for approval {since}",
        "since.0": "since today",
        "since.1": "for a day",
        "since.n": "for {days} days",
        "decision.by": "{sentence} Requested by {people}.",
        "state.approved": "not in Radarr or Sonarr yet",
        "state.wanted": "searched, nothing found yet",
        "state.unmonitored": "not monitored",
        "state.downloading": "downloading",
        "state.importing": "waiting to be imported",
        "state.imported": "imported, but not in Jellyfin yet",
        "state.partial": "only partly there",
        "state.other": "not in Jellyfin yet",
        "nothing": "Nothing new in the last seven days, nothing is stuck and nothing is waiting.",
    },
}


def _say(language: Language, key: str, **params: Any) -> str:
    return _TEXTS[language.value][key].format(**params)


def summary_title(language: Language) -> str:
    return _say(language, "title")


def _lang(language: Language) -> Literal["de", "en"]:
    return "en" if language is Language.EN else "de"


def _label(language: Language, entry: Mapping[str, Any]) -> str:
    year = entry.get("year")
    return problem_texts.label(
        _lang(language),
        str(entry.get("name") or "?"),
        str(entry.get("kind") or "movie"),
        year if isinstance(year, int) else None,
    )


def _people(language: Language, entry: Mapping[str, Any]) -> str:
    people = entry.get("by")
    if not isinstance(people, list):
        return ""
    return problem_texts.listing(_lang(language), [str(name) for name in people if name])


def _arrived_line(language: Language, entry: Mapping[str, Any]) -> str:
    line = _label(language, entry)
    seasons = [int(n) for n in entry.get("seasons") or [] if isinstance(n, int)]
    if seasons:
        listed = problem_texts.listing(_lang(language), [str(n) for n in seasons])
        key = "seasons.one" if len(seasons) == 1 else "seasons.many"
        line += ": " + _say(language, key, seasons=listed)
    people = _people(language, entry)
    if people:
        line += ", " + _say(language, "by", people=people)
    return line


def _stuck_line(language: Language, entry: Mapping[str, Any]) -> str:
    people = _people(language, entry)
    asked = _say(language, "asked.by", people=people) if people else _say(language, "asked")
    status = str(entry.get("status") or "")
    key = f"state.{status}" if f"state.{status}" in _TEXTS["de"] else "state.other"
    return _say(
        language,
        "stuck.line",
        label=_label(language, entry),
        asked=asked,
        days=int(entry.get("days") or 0),
        state=_say(language, key),
    )


def _approval_line(language: Language, entry: Mapping[str, Any]) -> str:
    days = int(entry.get("days") or 0)
    since = _say(language, "since.n" if days > 1 else f"since.{days}", days=days)
    line = _say(language, "approval.line", label=_label(language, entry), since=since)
    people = _people(language, entry)
    return f"{line}, {_say(language, 'by', people=people)}" if people else line


def _decision_line(language: Language, entry: Mapping[str, Any]) -> str:
    sentence = str(entry.get(language.value) or entry.get("de") or "")
    people = _people(language, entry)
    return _say(language, "decision.by", sentence=sentence, people=people) if people else sentence


def _block(language: Language, heading: str, total: int, lines: Sequence[str]) -> list[str]:
    block = [_say(language, heading, count=total), *(f"- {line}" for line in lines)]
    if total > len(lines):
        block.append("- " + _say(language, "more", count=total - len(lines)))
    return block


def link_of(summary: Summary) -> str:
    """Where the message leads: the interventions while something waits, else the overview."""
    return DECIDE_PATH if summary.approvals.total or summary.decisions.total else PATH


def render(summary: Summary, *, language: Language) -> str:
    """The summary as plain text, block by block."""
    blocks: list[list[str]] = []
    if summary.arrived.total:
        lines = [_arrived_line(language, entry) for entry in summary.arrived.items]
        blocks.append(_block(language, "arrived", summary.arrived.total, lines))
    if summary.stuck.total:
        lines = [_stuck_line(language, entry) for entry in summary.stuck.items]
        blocks.append(_block(language, "stuck", summary.stuck.total, lines))
    waiting = summary.approvals.total + summary.decisions.total
    if waiting:
        lines = [_approval_line(language, entry) for entry in summary.approvals.items]
        lines += [_decision_line(language, entry) for entry in summary.decisions.items]
        block = [_say(language, "waiting", count=waiting), *(f"- {line}" for line in lines)]
        rest = waiting - len(lines)
        if rest > 0:
            block.append("- " + _say(language, "more", count=rest))
        blocks.append(block)
    if not blocks:
        blocks.append([_say(language, "nothing")])
    return "\n\n".join("\n".join(block) for block in blocks)


# --- Sending ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Plan:
    """When the next summary goes out, for the page."""

    enabled: bool
    next_at: datetime | None
    """``None`` while it is switched off."""
    zone: str
    last_at: datetime | None
    """When the last one was written (and handed to the channels)."""


@dataclass(frozen=True, slots=True)
class Written:
    summary: Summary
    event_id: int | None
    """``None``: nothing written (empty, or the demo world)."""


class WeeklySummary:
    """Writes the summary when its weekday and time have come (``notify.summary``), or at once
    (the button "Jetzt eine senden")."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        settings: SettingsStore,
        demo: bool = False,
        clock: Callable[[], datetime] = utcnow,
        zone: Callable[[], tzinfo] = local_zone,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._demo = demo
        self._clock = clock
        self._zone = zone

    @property
    def demo(self) -> bool:
        return self._demo

    async def plan(self) -> Plan:
        settings = self._settings.get(SummarySettings)
        now = self._clock()
        zone = self._zone()
        next_at = None
        async with self._session_factory() as session:
            if settings.enabled:
                cursor = await session.get(NotificationCursor, CURSOR)
                signature = schedule_signature(settings.day, settings.time)
                if cursor is not None and cursor.position == signature and cursor.checked_at:
                    next_at = max(cursor.checked_at, now)
                else:
                    next_at = next_slot(now, settings.day, settings.time, zone)
            last_at = await session.scalar(
                select(Event.occurred_at)
                .where(Event.event_type == EVENT_TYPE)
                .order_by(Event.occurred_at.desc(), Event.id.desc())
                .limit(1)
            )
        return Plan(
            enabled=settings.enabled, next_at=next_at, zone=zone_name(zone, now), last_at=last_at
        )

    async def check(self) -> dict[str, Any]:
        """Write the summary if its time has come. A new or changed schedule only notes the next
        time: changing weekday or time never sends at once. A summary that was due while
        Filmarr was down is written once after the start."""
        settings = self._settings.get(SummarySettings)
        now = self._clock()
        async with self._session_factory() as session:
            cursor = await session.get(NotificationCursor, CURSOR)
            if not settings.enabled:
                if cursor is not None and cursor.checked_at is not None:
                    cursor.checked_at = None
                    await session.commit()
                return {"skipped": "off"}
            signature = schedule_signature(settings.day, settings.time)
            upcoming = next_slot(now, settings.day, settings.time, self._zone())
            if cursor is None:
                cursor = NotificationCursor(name=CURSOR)
                session.add(cursor)
            if cursor.position != signature or cursor.checked_at is None:
                cursor.position = signature
                cursor.checked_at = upcoming
                await session.commit()
                return {"next_at": upcoming.isoformat()}
            if now < cursor.checked_at:
                return {"next_at": cursor.checked_at.isoformat()}
            cursor.checked_at = upcoming
            written = await self._write(session, now, force=False)
            await session.commit()
        result: dict[str, Any] = {"next_at": upcoming.isoformat(), "event_id": written.event_id}
        if written.summary.empty:
            result["skipped"] = "empty"
        elif self._demo:
            result["skipped"] = "demo"
        return result

    async def send_now(self) -> Written:
        """Write a summary at once, even an empty one. The schedule stays as it is."""
        async with self._session_factory() as session:
            written = await self._write(session, self._clock(), force=True)
            await session.commit()
        return written

    async def preview(self) -> Summary:
        async with self._session_factory() as session:
            return await build_summary(session, now=self._clock())

    async def _write(self, session: AsyncSession, now: datetime, *, force: bool) -> Written:
        summary = await build_summary(session, now=now)
        if self._demo or (summary.empty and not force):
            return Written(summary, None)
        event = record(
            session,
            EVENT_TYPE,
            render(summary, language=Language.DE),
            data=summary.data(),
        )
        await session.flush()
        return Written(summary, event.id)
