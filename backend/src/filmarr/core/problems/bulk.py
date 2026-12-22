"""Deciding about several interventions at once (the page "Eingriffe", select and apply).

One answer for many cards: carry out the same option on each, or put them off, leave them or
open them again. Each card goes on its own, exactly as if it had been chosen alone (same
``Actions.run``, same history entry with the person as actor): one that cannot be decided
(it was resolved meanwhile, the option is not one of its options, the service says no) is
reported and does not stop the others.

Not every option can be applied to a crowd. What needs a choice of its own (a release, the
files of an import, a subtitle, a reason) stays with the single card. What takes a download
out of Radarr, Sonarr and the download client (``DESTRUCTIVE``) is carried out only with the
confirmation of the person, which the API demands as ``confirm``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from . import store
from .actions import ActionError, Actions, Outcome
from .options import Option
from .store import ProblemError

MAX_IDS = 50
"""How many interventions one request names: every one asks a service, one after the other."""


class Quiet(StrEnum):
    """What can be decided about an intervention without asking a service."""

    SNOOZE = "snooze"
    """Put it off (a day by default)."""
    DISMISS = "dismiss"
    """Leave it while the cause lasts."""
    REOPEN = "reopen"
    """Take back putting it off or leaving it."""


BULK_OPTIONS = frozenset(
    {
        Option.RETRY_IMPORT,
        Option.BLOCKLIST_SEARCH,
        Option.REMOVE,
        Option.WAIT,
        Option.SEARCH,
        Option.APPROVE,
        Option.RETRY_REQUEST,
        Option.SCAN_LIBRARY,
        Option.SEARCH_SUBTITLES,
        Option.CHECK_SERVICE,
        Option.TEST_INDEXER,
    }
)
"""The options that need nothing but the click. Left out: ``import`` (a look at the files
first), ``other_release``, ``pick_release``, ``pick_subtitles`` (a hit to choose) and
``decline`` (a reason)."""

DESTRUCTIVE = frozenset({Option.REMOVE, Option.BLOCKLIST_SEARCH})
"""They remove the download from the queue and the download client, files included."""


type Action = Quiet | Option


def parse(action: str) -> Action:
    """The action of a request, ``ValueError`` if it is none or cannot be applied to many."""
    for quiet in Quiet:
        if quiet.value == action:
            return quiet
    for option in BULK_OPTIONS:
        if option.value == action:
            return option
    raise ValueError(f"{action} cannot be applied to several interventions")


def needs_confirmation(action: Action) -> bool:
    return isinstance(action, Option) and action in DESTRUCTIVE


@dataclass(frozen=True)
class Done:
    problem_id: int
    ok: bool = True
    """``False``: carried out, but the answer is bad news (a test failed)."""
    message: str = ""
    outcome: Outcome | None = None
    """What the sync and the detection should look at (``follow_up``)."""


@dataclass(frozen=True)
class Failed:
    problem_id: int
    code: str
    message: str
    done: str | None = None
    reason: str | None = None


@dataclass
class Result:
    done: list[Done] = field(default_factory=list)
    failed: list[Failed] = field(default_factory=list)


def _failed(problem_id: int, exc: ActionError | ProblemError) -> Failed:
    return Failed(
        problem_id,
        exc.code,
        str(exc),
        done=getattr(exc, "done", None),
        reason=getattr(exc, "reason", None),
    )


def _unique(ids: Sequence[int]) -> list[int]:
    return list(dict.fromkeys(ids))


async def carry_out(
    actions: Actions, ids: Sequence[int], option: Option, *, actor: str, who: str
) -> Result:
    """Carry out ``option`` on each intervention, one after the other. Raises ``ValueError``
    for an option that cannot be applied to several."""
    if option not in BULK_OPTIONS:
        raise ValueError(f"{option.value} cannot be applied to several interventions")
    result = Result()
    for problem_id in _unique(ids):
        try:
            outcome = await actions.run(problem_id, option, actor=actor, who=who)
        except ActionError as exc:
            result.failed.append(_failed(problem_id, exc))
        else:
            result.done.append(Done(problem_id, outcome.ok, outcome.message, outcome))
    return result


async def _quietly(
    session: AsyncSession,
    problem_id: int,
    action: Quiet,
    *,
    until: datetime,
    actor: str,
    now: datetime,
) -> None:
    if action is Quiet.SNOOZE:
        await store.snooze(session, problem_id, until=until, actor=actor, now=now)
    elif action is Quiet.DISMISS:
        await store.dismiss(session, problem_id, actor=actor, now=now)
    else:
        await store.reopen(session, problem_id, actor=actor, now=now)


async def decide_quietly(
    session_factory: async_sessionmaker[AsyncSession],
    ids: Sequence[int],
    action: Quiet,
    *,
    actor: str,
    now: datetime,
    hours: int | None = None,
) -> Result:
    """Put off, leave or open again each intervention. Each one is saved on its own."""
    until = now + timedelta(hours=hours or 24)
    result = Result()
    for problem_id in _unique(ids):
        async with session_factory() as session:
            try:
                await _quietly(session, problem_id, action, until=until, actor=actor, now=now)
                await session.commit()
            except ProblemError as exc:
                await session.rollback()
                result.failed.append(_failed(problem_id, exc))
            else:
                result.done.append(Done(problem_id))
    return result
