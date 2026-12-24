"""Reports about interventions (FP-14).

| kind | when | event |
| --- | --- | --- |
| ``not_found`` | nothing found for a while, for a title the agent follows | ``problem.opened`` |
| ``downloading`` | after ``not_found``: found after all, it is downloading | ``release.grabbed`` |
| ``decision`` | an intervention waits: for titles the agent follows; while "Eingriffe über den
  Agenten erlauben" is on, every one, with its options | ``problem.opened`` |
| ``approval`` | a request waits for approval, only while that switch is on | ``problem.opened`` |
| ``problem`` | Filmarr let go of a stuck download by itself (``problem: "download_stuck"``),
  for titles the agent follows; every one while that switch is on | ``problem.healed`` |

Without the switch the agent cannot answer, so ``decision`` then only says that Filmarr needs a
decision (and links the page), and leaves out what other reports tell already: a failed download
or request (``problem``, ``reports/titles.py``) and a service that is down (``service``). With the
switch the options come along, each with the tool and the arguments that carry it out
(``decisions.decision_view``), and a service problem without a title (disk full, indexer
blocked) is reported as well.

An intervention that was decided, put off or resolved before the report went out is not
reported any more.
"""

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from filmarr.core.hermes.decisions import decision_view, reason_text
from filmarr.core.hermes.follow import follows
from filmarr.core.hermes.reports import Report, ReportContext, ReportSpec
from filmarr.core.hermes.words import quoted, quoted_values
from filmarr.core.problems import actions, heal, store
from filmarr.core.problems import texts as problem_texts
from filmarr.core.problems.texts import SERVICES
from filmarr.core.titles import events
from filmarr.db.models.events import Event
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState

NOT_FOUND = "not_found"
DOWNLOADING = "downloading"
DECISION = "decision"
APPROVAL = "approval"
PROBLEM = "problem"

_TOLD_ELSEWHERE = frozenset({ProblemKind.DOWNLOAD_FAILED, ProblemKind.REQUEST_FAILED})
"""Reported as ``problem`` already; as ``decision`` only when the agent can answer."""


async def _followed(context: ReportContext) -> bool:
    if context.title is None:
        return False
    return await follows(context.session, context.title, context.hermes, context.reports)


async def _opened(context: ReportContext) -> Report | None:
    data = context.event.data
    problem_id = data.get("problem_id")
    row = await context.session.get(Problem, problem_id) if isinstance(problem_id, int) else None
    if row is None or row.closed_at is not None or row.state is not ProblemState.OPEN:
        return None  # decided, put off or gone before the report went out
    decides = context.hermes.decisions
    match row.kind:
        case ProblemKind.APPROVAL:
            if not decides:
                return None
            kind = APPROVAL
        case ProblemKind.SERVICE:
            if not decides or row.data.get("subject") == "connection":
                return None  # ``service`` tells a connection that is down
            kind = DECISION
        case ProblemKind.NOT_FOUND:
            if not (decides or await _followed(context)):
                return None
            kind = NOT_FOUND
        case _:
            if row.kind in _TOLD_ELSEWHERE and not decides:
                return None
            if not (decides or await _followed(context)):
                return None
            kind = DECISION

    view = decision_view(
        context.language, row, context.title, now=context.now, base_url=context.base_url
    )
    reason = reason_text(context.language, row, context.title, context.now)
    sentences = [reason]
    if row.kind is ProblemKind.NOT_FOUND:
        service = SERVICES.get(str(row.data.get("service")), "Radarr")
        sentences.append(context.say("report.not_found_searching", service=service))
    if decides:
        sentences.append(str(view["text"]).removeprefix(reason).strip())  # the options
    elif kind == DECISION:
        sentences.append(context.say("report.decide_in_filmarr"))
    link = context.link(f"/problems#intervention-{row.id}")
    if link:
        sentences.append(link)
    facts: dict[str, Any] = {
        key: value for key, value in view.items() if key not in ("title", "text", "link")
    }
    if not decides:
        facts.pop("options", None)
    return context.report(
        kind,
        " ".join(sentence for sentence in sentences if sentence),
        decision=facts,
        decisions_allowed=decides,
        problems_link=link,
    )


async def _downloading(context: ReportContext) -> Report | None:
    """The first grab after a ``not_found`` of the title: the news the agent waits for."""
    title, event = context.title, context.event
    if title is None:
        return None
    earlier = await context.session.scalars(
        select(Event)
        .where(
            Event.title_id == title.id,
            Event.id < event.id,
            Event.event_type.in_((store.OPENED, events.RELEASE_GRABBED, actions.RELEASE_GRABBED)),
        )
        .order_by(Event.id.desc())
        .limit(50)
    )
    for before in earlier:
        if before.event_type != store.OPENED:
            return None  # a grab since then was told already, or the agent loaded it itself
        if before.data.get("problem") == ProblemKind.NOT_FOUND.value:
            break
    else:
        return None  # nothing was reported missing
    release = event.data.get("release")
    return context.report(
        DOWNLOADING,
        context.say("report.downloading", title=context.label()),
        release=release if isinstance(release, str) and release else None,
        quality=event.data.get("quality"),
        size_bytes=event.data.get("size_bytes") or None,
    )


async def _healed(context: ReportContext) -> Report | None:
    """Filmarr removed a stuck download and blocked its release: the agent can tell the person
    who asked that another release is on its way."""
    if not (context.hermes.decisions or await _followed(context)):
        return None
    data = context.event.data
    year, hours = data.get("year"), data.get("hours")
    name = data.get("name")
    sentence = problem_texts.healed(
        context.language.value,
        quoted_values(data),
        name=quoted(name) if isinstance(name, str) and name else None,
        year=year if isinstance(year, int) else None,
        span=timedelta(hours=hours) if isinstance(hours, int) else timedelta(),
    )
    link = context.link(f"/titles/{context.title.id}") if context.title is not None else None
    return context.report(
        PROBLEM,
        f"{sentence} {link}" if link else sentence,
        problem="download_stuck",
        hours=hours if isinstance(hours, int) else None,
        progress_percent=data.get("progress"),
        attempt=data.get("tries"),
        attempts_at_most=data.get("max_tries"),
        release=data.get("release"),
    )


REPORTS = (
    ReportSpec((store.OPENED,), _opened, followed_only=False),
    ReportSpec((events.RELEASE_GRABBED,), _downloading),
    ReportSpec((heal.HEALED,), _healed, followed_only=False),
)
