"""Letting go of a stuck download by itself.

With "Hängende Downloads selbst ersetzen" on (``problems.heal_stalled``, off until someone
switches it on) the job ``problems.detect`` does for a ``stalled`` intervention what a person
would do after ``problems.heal_after_hours``: "Sperren und neu suchen"
(``Option.BLOCKLIST_SEARCH``): the download goes from the queue and the client, its release is
blocked, Radarr or Sonarr search for another. It goes through ``Actions`` like any other option,
so the history has ``action.download_removed`` with the actor ``system`` and the sync looks at
the change at once. Then ``problem.healed`` tells a person (group ``attention``).

Only what Filmarr knows for certain is acted on:

- the intervention is open (not put off, not left alone by a person) and about a title;
- it has been standing for the whole time, counted from the later of its start and the last
  time a download client was out of reach or without network (``clients_in_trouble``): then
  everything stands still for the client's sake, not the release's;
- the last round of reading of the services is recent and finds no client in trouble;
- the queue and the download were synced a moment ago (``FRESH``), otherwise Filmarr would
  judge a copy that is no longer true;
- the title has not been healed ``MAX_TRIES`` times in ``TRIES_WINDOW``: then a person picks;
- no option was carried out on it in the last hour (``PAUSE``);
- nobody decided anything about it: whoever pressed "Warten", put it off, left it alone or took
  that back keeps it. Only an intervention nobody touched (or that Filmarr itself tried) is
  Filmarr's to heal.

At most ``PER_WINDOW`` downloads in ``WINDOW``, however often the job runs (it runs after every
run of the sync, so about once a minute): switching the feature on with many old cards does not
send a burst of searches to the indexers.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import SYSTEM, record
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import LatestReadings, clients_in_trouble
from filmarr.core.titles.events import title_data
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import DownloadItem, QueueItem, Title

from . import texts
from .actions import ActionError, Actions, Outcome
from .options import Option
from .store import options as options_of

logger = logging.getLogger(__name__)

HEALED = "problem.healed"
"""History event: Filmarr let go of a stuck download by itself."""

MAX_TRIES = 3
"""How often a title is healed within ``TRIES_WINDOW`` before a person has to pick."""
TRIES_WINDOW = timedelta(days=14)
FRESH = timedelta(minutes=15)
"""How old the queue and the download may be (the fast beat of the sync is 20 s to 2 min)."""
READINGS_FRESH = timedelta(minutes=30)
"""How old the last round of reading of the services may be (they are read every 10 min)."""
PAUSE = timedelta(hours=1)
"""After an option, good or bad, the same intervention waits this long."""
PER_WINDOW = 5
"""At most this many downloads are let go of within ``WINDOW``."""
WINDOW = timedelta(minutes=10)

WHO = "Filmarr"


@dataclass
class Healed:
    """What one run did."""

    problems: list[int] = field(default_factory=list)
    """The interventions whose download was let go of."""
    failed: list[int] = field(default_factory=list)
    """Those where the service did not do it (noted on the intervention)."""
    outcomes: list[Outcome] = field(default_factory=list)
    """For ``follow_up``: the sync and the detection look again."""
    skipped: str | None = None
    """Why nothing was looked at: ``no_reading``, ``clients`` (``off`` for a caller that asks
    with the switch off)."""
    held: dict[str, int] = field(default_factory=dict)
    """Downloads that stood long enough but were not touched, by reason: ``person`` (somebody
    decided about the intervention), ``pause`` (an option a moment ago), ``stale`` (queue or
    download not synced a moment ago, or no download known), ``cap`` (``MAX_TRIES``), ``window``
    (``PER_WINDOW`` reached)."""

    def summary(self) -> dict[str, Any]:
        found: dict[str, Any] = {"healed": len(self.problems), "failed": len(self.failed)}
        if self.skipped:
            found["skipped"] = self.skipped
        if self.held:
            found["held"] = dict(self.held)
        return found


@dataclass(frozen=True, slots=True)
class _Due:
    problem_id: int
    title_id: int
    connection_id: int | None
    data: dict[str, Any]
    since: datetime
    tries: int
    """How many times the title was healed before, within ``TRIES_WINDOW``."""


async def heal_stalled(
    session_factory: async_sessionmaker[AsyncSession],
    actions: Actions,
    readings: LatestReadings,
    settings: ProblemSettings,
    *,
    now: datetime,
) -> Healed:
    """Let go of the stuck downloads that are due, if the switch is on. A failed option is noted
    on the intervention (``Actions``) and counted in ``failed``."""
    result = Healed()
    if not settings.heal_stalled:
        result.skipped = "off"
        return result
    latest = readings.latest
    if latest is None or now - latest.at > READINGS_FRESH:
        result.skipped = "no_reading"
        return result
    if clients_in_trouble(latest):
        result.skipped = "clients"
        return result
    wait = timedelta(hours=settings.heal_after_hours)
    async with session_factory() as session:
        room = PER_WINDOW - await _recent(session, now)
        due = await _due(session, readings, wait, now, room=room, held=result.held)
    for item in due:
        try:
            outcome = await actions.run(
                item.problem_id, Option.BLOCKLIST_SEARCH, actor=SYSTEM, who=WHO
            )
        except ActionError as error:
            logger.info("Stuck download of intervention %d not healed: %s", item.problem_id, error)
            result.failed.append(item.problem_id)
            continue
        except Exception:
            # An optional helper must not take the detection down with it (and bring a failed
            # job with every run): the log has the fault.
            logger.exception("Healing intervention %d failed", item.problem_id)
            result.failed.append(item.problem_id)
            continue
        result.problems.append(item.problem_id)
        result.outcomes.append(outcome)
        try:
            await _tell(session_factory, item, now)
        except Exception:
            # The download is gone and the service searches: the sync and the detection must
            # still look at it. The history has ``action.download_removed`` from the option.
            logger.exception(
                "Could not write the history of the healed intervention %d", item.problem_id
            )
    return result


async def _recent(session: AsyncSession, now: datetime) -> int:
    """How many downloads were let go of within ``WINDOW``."""
    count = await session.scalar(
        select(func.count())
        .select_from(Event)
        .where(Event.event_type == HEALED, Event.occurred_at >= now - WINDOW)
    )
    return count or 0


async def _due(
    session: AsyncSession,
    readings: LatestReadings,
    wait: timedelta,
    now: datetime,
    *,
    room: int,
    held: dict[str, int],
) -> list[_Due]:
    """The stuck downloads whose time is up, the longest standing first, at most ``room`` of
    them. What stood long enough but is not touched is counted in ``held`` by reason."""
    rows = await session.scalars(
        select(Problem)
        .where(
            Problem.kind == ProblemKind.STALLED,
            Problem.state == ProblemState.OPEN,
            Problem.closed_at.is_(None),
            Problem.title_id.is_not(None),
            Problem.since <= now - wait,
        )
        .order_by(Problem.since, Problem.id)
    )
    outage = readings.clients_at_fault_at
    due: list[_Due] = []
    # How many of a title's downloads are due in this run: they count as tries as well.
    chosen: dict[int, int] = {}
    for row in rows.all():
        if row.title_id is None:
            continue
        standing = max(row.since, outage) if outage is not None else row.since
        if now - standing < wait:
            continue
        if row.decided_by not in (None, SYSTEM):
            held["person"] = held.get("person", 0) + 1
            continue
        if row.action_at is not None and now - row.action_at < PAUSE:
            held["pause"] = held.get("pause", 0) + 1
            continue
        if Option.BLOCKLIST_SEARCH not in options_of(row):
            continue
        if not await _fresh(session, row, now):
            held["stale"] = held.get("stale", 0) + 1
            continue
        tries = await _tries(session, row.title_id, now) + chosen.get(row.title_id, 0)
        if tries >= MAX_TRIES:
            held["cap"] = held.get("cap", 0) + 1
            continue
        if len(due) >= room:
            held["window"] = held.get("window", 0) + 1
            continue
        chosen[row.title_id] = chosen.get(row.title_id, 0) + 1
        due.append(
            _Due(row.id, row.title_id, row.connection_id, dict(row.data or {}), standing, tries)
        )
    return due


async def _fresh(session: AsyncSession, row: Problem, now: datetime) -> bool:
    """Queue and download were synced a moment ago, so what Filmarr sees is true."""
    if not row.download_id:
        return False
    oldest = now - FRESH
    queued = (
        await session.scalars(
            select(QueueItem.synced_at).where(
                QueueItem.download_id == row.download_id,
                QueueItem.connection_id == row.connection_id,
            )
        )
    ).all()
    if not queued or min(queued) < oldest:
        return False
    loading = (
        await session.scalars(
            select(DownloadItem.synced_at).where(DownloadItem.download_id == row.download_id)
        )
    ).all()
    # No download known means no client Filmarr can look at: whether it is down is unknown.
    return bool(loading) and all(synced >= oldest for synced in loading)


async def _tries(session: AsyncSession, title_id: int, now: datetime) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Event)
        .where(
            Event.event_type == HEALED,
            Event.title_id == title_id,
            Event.occurred_at >= now - TRIES_WINDOW,
        )
    )
    return count or 0


async def _tell(
    session_factory: async_sessionmaker[AsyncSession], item: _Due, now: datetime
) -> None:
    """The history entry that notifies: what was done, to what, and how often before."""
    async with session_factory() as session:
        title = await session.get(Title, item.title_id)
        facts: dict[str, Any] = {"problem_id": item.problem_id, "problem": "stalled"}
        if title is not None:
            facts.update(title_data(title))
        for key in ("service", "release", "quality", "seasons", "reason"):
            if item.data.get(key) not in (None, [], ""):
                facts[key] = item.data[key]
        progress = item.data.get("progress")
        if isinstance(progress, int | float) and not isinstance(progress, bool):
            facts["progress"] = round(progress * 100)
        facts["hours"] = int((now - item.since).total_seconds() // 3600)
        facts["tries"] = item.tries + 1
        facts["max_tries"] = MAX_TRIES
        sentence = texts.healed(
            "de",
            facts,
            name=facts.get("name") if title is not None else None,
            year=facts.get("year"),
            span=now - item.since,
        )
        record(
            session,
            HEALED,
            sentence,
            actor=SYSTEM,
            data=facts,
            connection_id=item.connection_id,
            title_id=item.title_id,
            occurred_at=now,
        )
        await session.commit()
