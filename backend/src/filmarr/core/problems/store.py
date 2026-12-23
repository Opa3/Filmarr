"""Keeping the interventions (FP-14.4): from what detection finds to rows, and what a person
decides about them.

States: ``watching`` (noticed, not shown yet), ``open``, ``snoozed`` (put off), ``resolved``
(the cause is gone), ``dismissed`` (a person said to leave it). An intervention resolves by
itself when the cause goes: the next detection does not find it any more. Every change that
matters to a person goes into the history as ``problem.*`` with who caused it.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.events import SYSTEM, record
from filmarr.core.titles.events import title_data
from filmarr.db.models.problems import ACTIVE_STATES, Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title

from . import texts
from .detect import Candidate, Findings
from .options import CHANGES_NOTHING, Option, options_for
from .scan import Phase, Progress

OPENED = "problem.opened"
RESOLVED = "problem.resolved"
SNOOZED = "problem.snoozed"
DISMISSED = "problem.dismissed"
REOPENED = "problem.reopened"

ACTION_GRACE = timedelta(minutes=15)
"""After an option was carried out, the intervention counts as being done for this long: the
services need a moment (a new sync, a search, an import). If the cause is still there after
that, the options are offered again. A scan of Jellyfin says itself when it is over
(``scan.py``)."""

SNOOZE_LONGEST = timedelta(days=30)

_EVENT_FACTS = (
    "service",
    "release",
    "quality",
    "seasons",
    "request",
    "requested_by",
    "reason",
    "languages",
    "count",
    "missing",
    "partial",
    "subject",
    "name",
    "state",
    "indexer",
    "path",
    "issue_type",
    "reporter",
    "season",
    "episode",
    "media_name",
)
"""What of ``data`` goes into the events: enough for a sentence in another language."""


class ProblemError(Exception):
    """A decision that cannot be taken. ``code`` for the API, the message for the logs."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Changes:
    opened: list[int] = field(default_factory=list)
    resolved: list[int] = field(default_factory=list)
    reopened: list[int] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        return {
            "opened": len(self.opened),
            "resolved": len(self.resolved),
            "reopened": len(self.reopened),
        }


# ---------------------------------------------------------------------------- detection


def _in_scope(key: str, scope: Collection[str]) -> bool:
    return any(key.startswith(prefix) for prefix in scope)


async def apply(session: AsyncSession, findings: Findings, *, now: datetime) -> Changes:
    """Bring the rows in step with what one detection run found. Does not commit."""
    changes = Changes()
    if not findings.scope:
        return changes
    rows = (await session.scalars(select(Problem).where(Problem.closed_at.is_(None)))).all()
    current = {row.key: row for row in rows if _in_scope(row.key, findings.scope)}
    titles = await _titles(session, {c.title_id for c in findings.candidates if c.title_id})
    for candidate in findings.candidates:
        row = current.pop(candidate.key, None)
        if row is not None and (_moved(row, candidate) or _joined(row, candidate)):
            # Something moved, so the standstill starts again from now; or what was left alone
            # got something new, so it is asked again.
            if row.state is ProblemState.WATCHING:
                await session.delete(row)
            else:
                _close(session, row, titles.get(row.title_id or 0), now, changes)
            row = None
        if row is None:
            row = _new(candidate, now)
            session.add(row)
            await session.flush()
        else:
            _update(row, candidate, now)
        if row.state is ProblemState.WATCHING and now - row.since >= candidate.after:
            _open(session, row, titles.get(row.title_id or 0), now)
            changes.opened.append(row.id)
        elif (
            row.state is ProblemState.SNOOZED
            and row.snoozed_until is not None
            and row.snoozed_until <= now
        ):
            row.state = ProblemState.OPEN
            row.snoozed_until = None
            _write(session, row, titles.get(row.title_id or 0), REOPENED, "wieder offen")
            changes.reopened.append(row.id)
    for row in current.values():
        if row.state is ProblemState.WATCHING:
            await session.delete(row)
            continue
        _close(session, row, titles.get(row.title_id or 0), now, changes)
    return changes


def _moved(row: Problem, candidate: Candidate) -> bool:
    return candidate.marker is not None and row.data.get("marker") != candidate.marker


def _joined(row: Problem, candidate: Candidate) -> bool:
    """A cause a person left alone now covers something they did not leave. A row without
    ``covers`` (left before Filmarr kept it) takes what it covers now."""
    left = row.data.get("covers")
    return (
        row.state is ProblemState.DISMISSED
        and left is not None
        and candidate.covers is not None
        and not set(candidate.covers) <= set(left)
    )


def _data(candidate: Candidate) -> dict[str, Any]:
    data = dict(candidate.data)
    if candidate.marker is not None:
        data["marker"] = candidate.marker
    if candidate.covers is not None:
        data["covers"] = list(candidate.covers)
    return data


def _new(candidate: Candidate, now: datetime) -> Problem:
    return Problem(
        key=candidate.key,
        kind=candidate.kind,
        state=ProblemState.WATCHING,
        title_id=candidate.title_id,
        connection_id=candidate.connection_id,
        download_id=candidate.download_id,
        request_id=candidate.request_id,
        detail=candidate.detail,
        data=_data(candidate),
        since=min(candidate.since, now),
        seen_at=now,
    )


def _update(row: Problem, candidate: Candidate, now: datetime) -> None:
    data = _data(candidate)
    row.title_id = candidate.title_id
    row.connection_id = candidate.connection_id
    row.download_id = candidate.download_id
    row.request_id = candidate.request_id
    row.detail = candidate.detail
    if row.data != data:
        row.data = data
    row.seen_at = now


def _open(session: AsyncSession, row: Problem, title: Title | None, now: datetime) -> None:
    row.state = ProblemState.OPEN
    row.opened_at = now
    sentence = texts.reason(
        "de",
        row.kind,
        row.data,
        name=title.name if title else None,
        year=title.year if title else None,
        detail=row.detail,
        since=row.since,
        now=now,
    )
    _write(
        session,
        row,
        title,
        OPENED,
        sentence,
        extra={"detail": _short(row.detail), "since": row.since.isoformat()},
    )


def _close(
    session: AsyncSession, row: Problem, title: Title | None, now: datetime, changes: Changes
) -> None:
    row.closed_at = now
    if row.state is ProblemState.DISMISSED:
        return  # it was left alone; nothing to tell
    row.state = ProblemState.RESOLVED
    row.snoozed_until = None
    after = row.action if row.action and not row.action_error else None
    _write(
        session,
        row,
        title,
        RESOLVED,
        "erledigt" + (" nach dem Eingriff" if after else ", die Ursache ist weg"),
        extra={"after": after},
    )
    changes.resolved.append(row.id)


def _short(detail: str | None) -> str | None:
    return texts.cut(detail) if detail else None


def _write(
    session: AsyncSession,
    row: Problem,
    title: Title | None,
    event_type: str,
    message: str,
    *,
    actor: str = SYSTEM,
    extra: dict[str, Any] | None = None,
) -> None:
    data: dict[str, Any] = {"problem_id": row.id, "problem": row.kind.value}
    if title is not None:
        data.update(title_data(title))
    data.update({key: row.data[key] for key in _EVENT_FACTS if row.data.get(key) is not None})
    data.update({key: value for key, value in (extra or {}).items() if value is not None})
    name = f"„{title.name}“" if title is not None and title.name else None
    subject = f"Eingriff bei {name}" if name else "Eingriff"
    record(
        session,
        event_type,
        message if event_type == OPENED else f"{subject} {message}",
        actor=actor,
        data=data,
        connection_id=row.connection_id,
        title_id=row.title_id,
    )


async def _titles(session: AsyncSession, ids: Collection[int]) -> dict[int, Title]:
    rows = await session.scalars(select(Title).where(Title.id.in_(list(ids))))
    return {title.id: title for title in rows.all()}


# --------------------------------------------------------------------------- decisions


async def load(session: AsyncSession, problem_id: int) -> Problem:
    row = await session.get(Problem, problem_id)
    if row is None or row.state is ProblemState.WATCHING:
        raise ProblemError("unknown_problem", f"no intervention {problem_id}")
    return row


def _require_active(row: Problem) -> None:
    if row.closed_at is not None or row.state not in ACTIVE_STATES:
        raise ProblemError("closed", f"intervention {row.id} is {row.state.value}")


async def snooze(
    session: AsyncSession, problem_id: int, *, until: datetime, actor: str, now: datetime
) -> Problem:
    """Put it off until ``until`` (at most 30 days). Does not commit."""
    row = await load(session, problem_id)
    _require_active(row)
    if until <= now:
        raise ProblemError("invalid", "the time to put it off to has passed")
    until = min(until, now + SNOOZE_LONGEST)
    row.state = ProblemState.SNOOZED
    row.snoozed_until = until
    row.decided_by = actor
    row.decided_at = now
    title = await session.get(Title, row.title_id) if row.title_id else None
    _write(
        session,
        row,
        title,
        SNOOZED,
        "zurückgestellt",
        actor=actor,
        extra={"until": until.isoformat()},
    )
    return row


async def dismiss(session: AsyncSession, problem_id: int, *, actor: str, now: datetime) -> Problem:
    """Leave it: it is not shown while the cause lasts. Does not commit."""
    row = await load(session, problem_id)
    _require_active(row)
    row.state = ProblemState.DISMISSED
    row.snoozed_until = None
    row.decided_by = actor
    row.decided_at = now
    title = await session.get(Title, row.title_id) if row.title_id else None
    _write(session, row, title, DISMISSED, "übergangen", actor=actor)
    return row


async def reopen(session: AsyncSession, problem_id: int, *, actor: str, now: datetime) -> Problem:
    """Take back putting it off or leaving it, while the cause lasts. Does not commit."""
    row = await load(session, problem_id)
    if row.closed_at is not None or row.state not in (
        ProblemState.SNOOZED,
        ProblemState.DISMISSED,
    ):
        raise ProblemError("closed", f"intervention {row.id} is {row.state.value}")
    row.state = ProblemState.OPEN
    row.snoozed_until = None
    row.decided_by = actor
    row.decided_at = now
    title = await session.get(Title, row.title_id) if row.title_id else None
    _write(session, row, title, REOPENED, "wieder offen", actor=actor)
    return row


def note_action(
    row: Problem, option: Option, *, actor: str, now: datetime, error: str | None = None
) -> None:
    """Remember what was done (or tried) about it. Does not commit."""
    row.decided_by = actor
    row.decided_at = now
    if option in CHANGES_NOTHING and error is None:
        return
    row.action = option.value
    row.action_at = now
    row.action_error = error


def working(row: Problem, now: datetime, progress: Progress | None = None) -> bool:
    """An option was carried out a moment ago: the services are on it. ``progress`` is what the
    service says about it (``ScanWatch.progress_of``), if it does: then that counts, however
    long it takes, and not the time since."""
    if progress is not None:
        return progress.phase is not Phase.OVER
    return (
        row.action is not None
        and row.action_error is None
        and row.action_at is not None
        and now - row.action_at < ACTION_GRACE
        and row.closed_at is None
    )


def options(row: Problem) -> tuple[Option, ...]:
    return options_for(row.kind, row.data)


# ------------------------------------------------------------------------------ reading


@dataclass(frozen=True)
class ProblemQuery:
    states: Collection[ProblemState] = ACTIVE_STATES
    kinds: Collection[ProblemKind] = ()
    title_id: int | None = None
    unmatched: bool = False
    """Only downloads Radarr or Sonarr cannot match to a film or series (``unmatched``)."""
    limit: int = 50
    offset: int = 0


def unmatched() -> ColumnElement[bool]:
    """An intervention about a download that belongs to no title Filmarr knows: Radarr or
    Sonarr cannot match it (Radarr's "Movie title mismatch"), so it has a download but no
    title. Services and requests have no download, so they are not among them."""
    return and_(Problem.title_id.is_(None), Problem.download_id.is_not(None))


async def find(session: AsyncSession, query: ProblemQuery) -> tuple[list[Problem], int]:
    """A page of interventions, the longest waiting first, and how many there are."""
    statement = select(Problem).where(Problem.state.in_(list(query.states)))
    if ProblemState.DISMISSED in query.states and ProblemState.RESOLVED not in query.states:
        # Left alone, and the cause is still there.
        statement = statement.where(
            or_(Problem.state != ProblemState.DISMISSED, Problem.closed_at.is_(None))
        )
    if query.kinds:
        statement = statement.where(Problem.kind.in_(list(query.kinds)))
    if query.title_id is not None:
        statement = statement.where(Problem.title_id == query.title_id)
    if query.unmatched:
        statement = statement.where(unmatched())
    total = await session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    if set(query.states) & {ProblemState.RESOLVED, ProblemState.DISMISSED}:
        order: Sequence[Any] = (Problem.closed_at.desc(), Problem.id.desc())
    else:
        order = (Problem.opened_at, Problem.id)
    rows = await session.scalars(statement.order_by(*order).limit(query.limit).offset(query.offset))
    return list(rows.all()), total


@dataclass(frozen=True)
class Counts:
    open: int
    snoozed: int
    by_kind: dict[ProblemKind, int]
    """Open ones, by kind."""
    unmatched: int = 0
    """Open ones about a download no title belongs to (``unmatched()``)."""


async def counts(session: AsyncSession) -> Counts:
    rows = await session.execute(
        select(Problem.state, Problem.kind, func.count())
        .where(Problem.state.in_(list(ACTIVE_STATES)))
        .group_by(Problem.state, Problem.kind)
    )
    open_count = snoozed = 0
    by_kind: dict[ProblemKind, int] = {}
    for state, kind, count in rows:
        if state is ProblemState.OPEN:
            open_count += count
            by_kind[kind] = by_kind.get(kind, 0) + count
        else:
            snoozed += count
    unknown = await session.scalar(
        select(func.count()).where(Problem.state == ProblemState.OPEN, unmatched())
    )
    return Counts(open=open_count, snoozed=snoozed, by_kind=by_kind, unmatched=unknown or 0)
