"""What the jobs of the AI features share (FP-23): the one ``AiService`` of the application and
the wrapper that turns a feature into a job.

A feature runs as a job (``ai.*``) because a model takes seconds to minutes: the API queues it
and answers with the task, the web UI then asks ``GET /api/v1/ai/tasks/{id}`` until it is done.
The result of a job is ``{"ok": true, "value": {...}}`` or ``{"ok": false, "error": "..."}``;
an answer the model could not give is not a failed job, so it is not tried again.
"""

from collections.abc import Awaitable, Callable, Mapping
from datetime import timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.connections import build_ai_client
from filmarr.context import AppContext
from filmarr.core.ai import AiError, AiService, ClientFactory
from filmarr.core.settings.sections.ai import AiSettings
from filmarr.integrations.ai.base import AiClient
from filmarr.jobs.registry import JobContext, JobResult

TIMEOUT = timedelta(minutes=10)
"""A feature that takes longer counts as failed."""

KIND_PREFIX = "ai."
PURGE_CALLS = "ai.purge_calls"


def client_factory() -> ClientFactory:
    """Builds the client of the chosen provider; incomplete settings are ``AiNotConfiguredError``
    (``build_ai_client`` raises it)."""

    def build(settings: AiSettings) -> AiClient:
        return build_ai_client(settings)

    return build


def build_ai(context: AppContext) -> AiService:
    return AiService(
        session_factory=context.session_factory,
        settings_store=context.settings_store,
        client_factory=client_factory(),
    )


def get_ai(context: AppContext) -> AiService:
    """The language model of this application (one instance, see ``AppContext.service``).
    Tests replace ``client_factory`` on it to play the model."""
    return context.service(build_ai)


def is_feature_kind(kind: str) -> bool:
    """Whether a job kind is one of the AI features (their results are served as tasks)."""
    return kind.startswith(KIND_PREFIX) and kind != PURGE_CALLS


def feature(
    context: AppContext,
    run: Callable[[AsyncSession, Mapping[str, Any]], Awaitable[BaseModel]],
    *expected: type[Exception],
) -> Callable[[JobContext], Awaitable[JobResult]]:
    """A job handler for a feature: ``run`` gets a session and the payload and returns the
    suggestion. ``AiError`` and the ``expected`` errors of the feature end the job normally with
    ``{"ok": false, "error": ...}``: the message is shown in the web UI."""

    caught: tuple[type[Exception], ...] = (AiError, *expected)

    async def handle(job: JobContext) -> JobResult:
        try:
            async with context.session_factory() as session:
                value = await run(session, job.payload)
        except caught as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "value": value.model_dump(mode="json")}

    return handle
