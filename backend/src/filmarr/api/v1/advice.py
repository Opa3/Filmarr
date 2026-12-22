"""Advice of the language model on an intervention (FP-23.2, ``docs/ki.md``).

``POST /api/v1/problems/{id}/advice`` queues the job ``ai.advise``; the answer comes from
``GET /api/v1/ai/tasks/{id}``. It names one of the options of the intervention and says why;
it carries nothing out.
"""

from fastapi import APIRouter, HTTPException, status

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.api.v1.ai import AiTaskOut, task_out
from filmarr.core.ai.advice import AdviceStatus, status_of
from filmarr.core.problems import store
from filmarr.core.settings.sections.advice import AdviceSettings
from filmarr.jobs.handlers.advice import ADVISE

router = APIRouter(prefix="/problems", tags=["ai"])

_REFUSED = {
    AdviceStatus.CLOSED: "Der Eingriff ist schon erledigt",
    AdviceStatus.NOT_ADVISED: "Dazu gibt die KI keinen Rat",
    AdviceStatus.NO_CHOICE: "Hier gibt es nichts zu entscheiden",
}


@router.post(
    "/{problem_id}/advice",
    status_code=status.HTTP_202_ACCEPTED,
    responses={404: {"description": "No such intervention."}, 409: {"description": "No advice."}},
)
async def advise(
    problem_id: int, context: ContextDep, session: SessionDep, user: CurrentUserDep
) -> AiTaskOut:
    """Ask the model which option it would choose. A second ask for the same intervention while
    one is running gives the running one."""
    if not context.settings_store.get(AdviceSettings).enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Der Rat der KI ist ausgeschaltet")
    try:
        row = await store.load(session, problem_id)
    except store.ProblemError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    found = status_of(row, store.options(row))
    if found is not AdviceStatus.ELIGIBLE:
        raise HTTPException(status.HTTP_409_CONFLICT, _REFUSED[found])
    job = await context.jobs.enqueue(
        ADVISE,
        {"problem_id": problem_id, "actor": user.actor},
        dedupe_key=f"{ADVISE}:{problem_id}",
    )
    return task_out(job)
