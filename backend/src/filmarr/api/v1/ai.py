"""The language model: what it used, the log of its calls, the connection test, and the tasks
of the AI features (FP-23, ``docs/ki.md``).

A feature runs as a job: the route that asks queues it and answers with the task, the web UI
then asks ``GET /ai/tasks/{id}`` until it is done. Every result is a suggestion; it is carried
out through the normal routes, never here. The provider, its keys and the limits are the
settings section ``ai``.
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy import select

from filmarr.api.deps import ContextDep, SessionDep, SettingsStoreDep
from filmarr.core.ai import AiNotConfiguredError
from filmarr.core.ai.service import provider_chain, provider_label
from filmarr.core.settings import InvalidSettingError
from filmarr.core.settings.sections.ai import AiProvider, AiSettings
from filmarr.db.models.ai import AiCall
from filmarr.db.models.jobs import Job, JobStatus
from filmarr.integrations.base import IntegrationError, ServiceStatus
from filmarr.jobs.handlers._ai import get_ai, is_feature_kind

router = APIRouter(prefix="/ai", tags=["ai"])


class AiUsageOut(BaseModel):
    provider: AiProvider
    model: str
    configured: bool
    tokens_24h: int
    """Input and output tokens in the last 24 hours."""
    calls_24h: int
    max_tokens_per_day: int | None
    cost_month_usd: float
    """Estimated cost since the start of the month (UTC). Only providers with a known price."""
    max_cost_per_month_usd: float | None
    month_started: datetime


class AiCallOut(BaseModel):
    id: int
    created_at: datetime
    feature: str
    actor: str
    provider: str
    model: str
    status: str
    """``ok``, ``invalid``, ``refused``, ``truncated``, ``error`` or ``limit``."""
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    duration_ms: int
    error: str | None
    title_id: int | None
    problem_id: int | None


class AiCallDetail(AiCallOut):
    prompt: str
    response: str


def _out(call: AiCall) -> AiCallOut:
    return AiCallOut.model_validate(call, from_attributes=True)


@router.get("/usage")
async def usage(context: ContextDep) -> AiUsageOut:
    """Tokens and estimated cost used so far, with the limits from the settings."""
    ai = get_ai(context)
    current = await ai.usage()
    return AiUsageOut(
        provider=current.provider,
        model=current.model,
        configured=ai.configured,
        tokens_24h=current.tokens_24h,
        calls_24h=current.calls_24h,
        max_tokens_per_day=current.max_tokens_per_day,
        cost_month_usd=current.cost_month_usd,
        max_cost_per_month_usd=current.max_cost_per_month_usd,
        month_started=current.month_started,
    )


@router.get("/calls")
async def list_calls(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before: Annotated[int | None, Query(description="Only calls with a smaller id.")] = None,
    feature: str | None = None,
) -> list[AiCallOut]:
    """Calls to the language model, newest first. Kept for 90 days."""
    query = select(AiCall).order_by(AiCall.id.desc()).limit(limit)
    if before is not None:
        query = query.where(AiCall.id < before)
    if feature:
        query = query.where(AiCall.feature == feature)
    return [_out(call) for call in await session.scalars(query)]


@router.get("/calls/{call_id}")
async def get_call(call_id: int, session: SessionDep) -> AiCallDetail:
    """One call with the full prompt and answer (credentials are masked)."""
    call = await session.get(AiCall, call_id)
    if call is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"KI-Aufruf {call_id} gibt es nicht")
    return AiCallDetail.model_validate(call, from_attributes=True)


# --- Tasks ---------------------------------------------------------------------------------


class AiTaskOut(BaseModel):
    """A queued or finished AI feature."""

    id: int
    kind: str
    """``ai.suggest``, ``ai.advice``, ..."""
    status: JobStatus
    created_at: datetime
    finished_at: datetime | None
    ok: bool | None
    """``None`` until it is done. ``false``: the model could not help, see ``error``."""
    error: str | None
    value: dict[str, Any] | None
    """The suggestion, shaped per feature."""


def task_out(job: Job) -> AiTaskOut:
    result = job.result or {}
    ok: bool | None = None
    error: str | None = None
    if job.status is JobStatus.SUCCEEDED:
        ok = bool(result.get("ok"))
        error = None if ok else str(result.get("error") or "")
    elif job.status in (JobStatus.FAILED, JobStatus.CANCELLED):
        ok = False
        error = "Die KI-Anfrage ist fehlgeschlagen, Details im Protokoll der Jobs"
    return AiTaskOut(
        id=job.id,
        kind=job.kind,
        status=job.status,
        created_at=job.created_at,
        finished_at=job.finished_at,
        ok=ok,
        error=error,
        value=result.get("value") if ok else None,
    )


@router.get("/tasks/{task_id}")
async def get_task(task_id: int, session: SessionDep) -> AiTaskOut:
    """State and, once done, result of an AI feature."""
    job = await session.get(Job, task_id)
    if job is None or not is_feature_kind(job.kind):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"KI-Aufgabe {task_id} gibt es nicht")
    return task_out(job)


# --- Connection test and models ------------------------------------------------------------

_FORM = Body(
    description=(
        "The values of the form, saved or not. Fields that are left out (a secret that was not "
        "typed again) are taken from the stored settings. Nothing is saved."
    )
)


def _preview(store: SettingsStoreDep, changes: dict[str, Any] | None) -> AiSettings:
    unknown = sorted(set(changes or {}) - set(AiSettings.model_fields))
    try:
        if unknown:
            raise InvalidSettingError("ai", dict.fromkeys(unknown, "unknown setting"))
        section = store.preview("ai", changes or {})
    except InvalidSettingError as error:
        raise RequestValidationError(
            [
                {"type": "value_error", "loc": ("body", *field.split(".")), "msg": reason}
                for field, reason in error.errors.items()
            ]
        ) from None
    if not isinstance(section, AiSettings):  # pragma: no cover - "ai" is this class
        raise TypeError("settings section ai has an unexpected type")
    return section


@router.post("/test")
async def test_connection(
    context: ContextDep,
    store: SettingsStoreDep,
    changes: Annotated[dict[str, Any] | None, _FORM] = None,
) -> ServiceStatus:
    """The chosen provider, then every fallback in order (each needs its own key). Generates
    nothing where the API allows that."""
    settings = _preview(store, changes)
    factory = get_ai(context).client_factory
    results: list[ServiceStatus] = []
    for index, provider in enumerate(provider_chain(settings)):
        single = settings.model_copy(update={"provider": provider, "fallback_providers": ()})
        try:
            client = factory(single)
        except AiNotConfiguredError as error:
            if index == 0:
                return ServiceStatus(
                    ok=False,
                    message="Es ist kein KI-Anbieter eingerichtet"
                    if settings.provider is AiProvider.NONE
                    else f"{provider_label(provider)}: nicht eingerichtet, es fehlt "
                    f"{', '.join(error.missing)}",
                )
            results.append(
                ServiceStatus(
                    ok=False,
                    message=f"{provider_label(provider)}: nicht eingerichtet, es fehlt "
                    f"{', '.join(error.missing)}",
                )
            )
            continue
        try:
            results.append(await client.test())
        finally:
            await client.aclose()
    if len(results) == 1:
        return results[0]
    lines = [results[0].message] + [
        f"Ersatz {number}: {result.message}" for number, result in enumerate(results[1:], start=1)
    ]
    return ServiceStatus(
        ok=all(result.ok for result in results),
        version=results[0].version,
        message="\n".join(lines),
    )


class ModelChoices(BaseModel):
    ok: bool
    message: str = ""
    models: list[str] = []


@router.post("/models")
async def list_models(
    context: ContextDep,
    store: SettingsStoreDep,
    changes: Annotated[dict[str, Any] | None, _FORM] = None,
) -> ModelChoices:
    """The models of the chosen provider, with the values of the form as for a test."""
    settings = _preview(store, changes)
    try:
        client = get_ai(context).client_factory(settings)
    except AiNotConfiguredError as error:
        return ModelChoices(ok=False, message=str(error))
    try:
        models = await client.list_models()
    except IntegrationError as error:
        return ModelChoices(ok=False, message=str(error))
    finally:
        await client.aclose()
    return ModelChoices(ok=True, models=models)
