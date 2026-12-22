"""Advice on an intervention: job ``ai.advise`` (FP-23.2, ``core/ai/advice.py``).

A person presses "Rat der KI" on an intervention (``POST /api/v1/problems/{id}/advice``); the job
asks the model which of the offered options it would choose and returns that (see
``_ai.feature``). Nothing runs by itself, nothing at all while the switch is off, and nothing is
carried out: the person presses the option as always.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.context import AppContext
from filmarr.core.ai.advice import Advice, AdviceError, advise
from filmarr.core.settings.sections.advice import AdviceSettings
from filmarr.jobs.handlers._ai import TIMEOUT, feature, get_ai
from filmarr.jobs.registry import JobRegistry

ADVISE = "ai.advise"


def register(registry: JobRegistry, context: AppContext) -> None:
    async def run(session: AsyncSession, payload: Mapping[str, Any]) -> Advice:
        if not context.settings_store.get(AdviceSettings).enabled:
            raise AdviceError("Der Rat der KI ist ausgeschaltet (Einstellungen, KI)")
        return await advise(
            session,
            get_ai(context),
            int(payload["problem_id"]),
            actor=str(payload.get("actor") or "system"),
        )

    # A model that cannot answer is no failure of the job: a person asks again.
    registry.register(ADVISE, feature(context, run), max_attempts=1, timeout=TIMEOUT)
