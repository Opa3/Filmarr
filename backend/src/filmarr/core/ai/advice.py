"""Advice on an intervention (FP-23.2, ``docs/ki.md``): which of the options the language model
would choose, and why.

Reserved on purpose (for films and series a wrong choice matters less than for audiobooks):

- Only on a press of the button, one intervention at a time; nothing runs in the background.
- Only where the choice is not obvious: a blocked import, a failed or stalled download, nothing
  found. Not for approvals (a decision about people), not for a service that is down.
- It names one of the options the intervention offers, never something else, and never carries
  it out: the person presses the option as always (``core/problems/actions.py``). It does not
  pick a release either; that stays in the list of the option "Anderes Release laden".
- A model that is not sure says so (``confidence``), and the page then shows its words without
  pointing at an option.

What the model sees is what the card shows: the kind, the title, the release and what the
service said about it. Never the names of people, addresses or keys.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.ai.guard import Data
from filmarr.core.ai.service import AiError, AiRequest, AiService
from filmarr.core.problems import store
from filmarr.core.problems.options import Option
from filmarr.db.base import utcnow
from filmarr.db.models.problems import ACTIVE_STATES, Problem, ProblemKind
from filmarr.db.models.titles import Title

FEATURE = "advice"
MAX_REASON = 300

KINDS = frozenset(
    {
        ProblemKind.IMPORT_BLOCKED,
        ProblemKind.DOWNLOAD_FAILED,
        ProblemKind.STALLED,
        ProblemKind.NOT_FOUND,
    }
)
"""The interventions where the choice between the options is not obvious."""

OPTION_HELP: dict[Option, str] = {
    Option.IMPORT: (
        "Import the files of the finished download as Radarr or Sonarr recognised them, "
        "although they had doubts (manual import). The download stays what it is."
    ),
    Option.RETRY_IMPORT: "Have Radarr or Sonarr look at the finished downloads again, once.",
    Option.OTHER_RELEASE: (
        "Look at the list of other releases, remove this download and block its release, "
        "and load the one a person chooses."
    ),
    Option.BLOCKLIST_SEARCH: (
        "Remove the download, block its release, and let Radarr or Sonarr search for another "
        "release by themselves."
    ),
    Option.REMOVE: (
        "Remove the download from the queue and the download client. Nothing is blocked and "
        "nothing is searched."
    ),
    Option.WAIT: "Wait another hour; the intervention comes back if the cause is still there.",
    Option.SEARCH: "Let Radarr or Sonarr search for the title again.",
    Option.PICK_RELEASE: (
        "Look at what the indexers have, rejected releases with their reasons, and load one."
    ),
}

KIND_HELP: dict[ProblemKind, str] = {
    ProblemKind.IMPORT_BLOCKED: (
        "The download is finished, but Radarr or Sonarr do not import it by themselves."
    ),
    ProblemKind.DOWNLOAD_FAILED: "The download failed.",
    ProblemKind.STALLED: "The download makes no progress.",
    ProblemKind.NOT_FOUND: (
        "The title is wanted and was requested, but nothing has been found for a long time."
    ),
}

TASK = """\
A person has to decide what to do about an intervention. Say which of the offered options you \
would choose, and why.

- <data kind="intervention"> says what happened: the kind of problem, the film or series, the \
release, what Radarr, Sonarr or the download client said about it, and how long it has lasted.
- <data kind="options"> lists the options you can choose from. Answer with the key of one of them, \
exactly as given. Nothing else is possible.

Be reserved:
- Choose the option that does least harm and still solves the cause. A download that is almost \
finished or only waits for something is not removed.
- Base the choice on what the service said. When the material does not show which option fits, \
or two options fit about equally, choose the safer one and set confidence to "low".
- confidence: "high" only when the service's own words point at one option, "medium" when it is \
likely, "low" when it is a guess.
- reason: German, one or two sentences, at most 250 characters. Say what you saw that points to \
the option, not what the option does."""

type Confidence = Literal["high", "medium", "low"]


class AdviceError(AiError):
    """Advice cannot be given, and why: the intervention is closed or gone, it is not one that
    gets advice. Shown in the web UI."""


class Verdict(BaseModel):
    """What the model has to answer."""

    option: str = Field(description="The key of one of the offered options.")
    confidence: Confidence
    reason: str = Field(min_length=1, max_length=MAX_REASON)


class Advice(BaseModel):
    """The advice as it is shown."""

    problem_id: int
    option: Option
    confidence: Confidence
    reason: str


class AdviceStatus(StrEnum):
    ELIGIBLE = "eligible"
    NOT_ADVISED = "not_advised"
    CLOSED = "closed"
    NO_CHOICE = "no_choice"


def status_of(row: Problem, options: Sequence[Option]) -> AdviceStatus:
    """Whether an intervention gets advice, and if not, why."""
    if row.closed_at is not None or row.state not in ACTIVE_STATES:
        return AdviceStatus.CLOSED
    if row.kind not in KINDS:
        return AdviceStatus.NOT_ADVISED
    if len([option for option in options if option in OPTION_HELP]) < 2:
        return AdviceStatus.NO_CHOICE
    return AdviceStatus.ELIGIBLE


def advisable(row: Problem, options: Sequence[Option]) -> bool:
    return status_of(row, options) is AdviceStatus.ELIGIBLE


def _gigabytes(size: object) -> str | None:
    return f"{size / 1024**3:.1f} GB" if isinstance(size, int | float) and size > 0 else None


def _facts(row: Problem, title: Title | None) -> str:
    data = row.data
    now = utcnow()
    hours = max(0, int((now - row.since).total_seconds() // 3600))
    lines = [f"problem: {row.kind.value} ({KIND_HELP[row.kind]})"]
    if title is not None:
        year = f" ({title.year})" if title.year else ""
        lines.append(f"title: {title.kind.value} “{title.name}”{year}, state {title.status.value}")
    else:
        lines.append("title: Radarr or Sonarr could not match the download to a title")
    seasons = data.get("seasons")
    if seasons:
        lines.append(f"seasons: {', '.join(str(season) for season in seasons)}")
    lines.append(f"lasting for: {hours} hours" if hours else "lasting for: less than an hour")
    for label, key in (
        ("release", "release"),
        ("quality", "quality"),
        ("protocol", "protocol"),
        ("indexer", "indexer"),
        ("download client", "download_client"),
    ):
        if data.get(key):
            lines.append(f"{label}: {data[key]}")
    if size := _gigabytes(data.get("size_bytes")):
        lines.append(f"size: {size}")
    if data.get("reason"):
        lines.append(
            "standstill: "
            + ("no data arrives" if data["reason"] == "no_data" else "no progress in the remainder")
        )
    if isinstance(data.get("progress"), int | float):
        lines.append(f"downloaded: {round(data['progress'] * 100)} %")
    for message in data.get("messages") or []:
        lines.append(f"service said: {message}")
    if row.detail and row.detail not in "; ".join(data.get("messages") or []):
        lines.append(f"detail: {row.detail}")
    if row.action and row.action_error:
        lines.append(f"last tried: {row.action}, it failed: {row.action_error}")
    return "\n".join(lines)


def _options_text(options: Sequence[Option]) -> str:
    return "\n".join(f"{option.value}: {OPTION_HELP[option]}" for option in options)


async def advise(
    session: AsyncSession,
    ai: AiService,
    problem_id: int,
    *,
    actor: str = "system",
) -> Advice:
    """The model's choice among the options of one intervention."""
    try:
        row = await store.load(session, problem_id)
    except store.ProblemError as exc:
        raise AdviceError(f"Den Eingriff {problem_id} gibt es nicht mehr") from exc
    offered = [option for option in store.options(row) if option in OPTION_HELP]
    match status_of(row, offered):
        case AdviceStatus.CLOSED:
            raise AdviceError("Der Eingriff ist schon erledigt")
        case AdviceStatus.NOT_ADVISED:
            raise AdviceError("Dazu gibt die KI keinen Rat")
        case AdviceStatus.NO_CHOICE:
            raise AdviceError("Hier gibt es nichts zu entscheiden")
        case AdviceStatus.ELIGIBLE:
            pass
    title = await session.get(Title, row.title_id) if row.title_id is not None else None

    result = await ai.ask(
        AiRequest(
            feature=FEATURE,
            task=TASK,
            data=[
                Data("intervention", _facts(row, title)),
                Data("options", _options_text(offered)),
            ],
            output=Verdict,
            actor=actor,
            title_id=row.title_id,
            problem_id=row.id,
        )
    )
    verdict = result.value
    chosen = next((option for option in offered if option.value == verdict.option.strip()), None)
    if chosen is None:
        # Only what is offered counts: a model that names something else has not answered.
        raise AdviceError("Die KI hat keine Möglichkeit genannt, die es hier gibt")
    return Advice(
        problem_id=row.id,
        option=chosen,
        confidence=verdict.confidence,
        reason=verdict.reason.strip(),
    )
