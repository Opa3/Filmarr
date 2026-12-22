"""The language model over the API: usage, the log of calls, tasks, test and models
(``/api/v1/ai``) and the settings section ``ai``."""

import httpx
from fastapi import FastAPI
from pydantic import BaseModel

from filmarr.core.ai import AiRequest, AiService, Data
from filmarr.core.settings.sections.ai import AiSettings
from filmarr.db.models.jobs import Job, JobStatus
from filmarr.integrations.ai.base import AiClient
from filmarr.integrations.base import ServiceStatus
from filmarr.jobs.handlers._ai import get_ai
from tests.ai.fakes import FakeAiClient


class Verdict(BaseModel):
    title: str
    sure: bool


async def test_the_model_is_off_until_a_provider_is_chosen(client: httpx.AsyncClient) -> None:
    shown = await client.get("/api/v1/settings/ai")

    assert shown.status_code == 200
    body = shown.json()
    assert body["provider"] == "none"
    assert body["fallback_providers"] == []
    assert body["max_tokens_per_day"] == 500_000
    assert body["max_cost_per_month_usd"] == 10.0
    assert body["anthropic_api_key_set"] is False
    assert "anthropic_api_key" not in body


async def test_usage_without_a_provider(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/ai/usage")

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is False
    assert body["provider"] == "none"
    assert body["tokens_24h"] == 0
    assert body["max_tokens_per_day"] == 500_000
    assert body["max_cost_per_month_usd"] == 10.0


async def test_calls_are_listed_with_their_prompt(client: httpx.AsyncClient, app: FastAPI) -> None:
    await app.state.settings_store.update(
        "ai", {"provider": "anthropic", "anthropic_api_key": "sk-ant-test-key-123456"}
    )
    ai: AiService = get_ai(app.state.context)
    fake = FakeAiClient.json({"title": "A", "sure": True})

    def build(_settings: AiSettings) -> AiClient:
        return fake

    ai.client_factory = build
    result = await ai.ask(
        AiRequest(
            feature="test",
            task="Check.",
            data=[Data("release", "Dune.Part.Two.2024.1080p")],
            output=Verdict,
        )
    )

    usage = (await client.get("/api/v1/ai/usage")).json()
    listed = (await client.get("/api/v1/ai/calls")).json()
    detail = (await client.get(f"/api/v1/ai/calls/{result.call_id}")).json()

    assert usage["configured"] is True
    assert usage["model"] == "claude-opus-5-5"
    assert usage["tokens_24h"] == 1200
    assert usage["cost_month_usd"] > 0
    assert [call["id"] for call in listed] == [result.call_id]
    assert "prompt" not in listed[0]
    assert listed[0]["status"] == "ok"
    assert "Dune.Part.Two" in detail["prompt"]
    assert (await client.get("/api/v1/ai/calls?feature=other")).json() == []
    assert (await client.get("/api/v1/ai/calls/999")).status_code == 404


async def test_a_task_shows_the_result_of_its_feature_job(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    async with app.state.session_factory() as session:
        done = Job(
            kind="ai.example",
            status=JobStatus.SUCCEEDED,
            result={"ok": True, "value": {"title": "Dune"}},
        )
        refused = Job(
            kind="ai.example",
            status=JobStatus.SUCCEEDED,
            result={"ok": False, "error": "Limit erreicht"},
        )
        crashed = Job(kind="ai.example", status=JobStatus.FAILED)
        waiting = Job(kind="ai.example", status=JobStatus.QUEUED)
        other = Job(kind="sync.radarr", status=JobStatus.SUCCEEDED, result={"ok": True})
        session.add_all([done, refused, crashed, waiting, other])
        await session.commit()
        ids = [job.id for job in (done, refused, crashed, waiting, other)]

    shown = [(await client.get(f"/api/v1/ai/tasks/{task}")).json() for task in ids[:4]]

    assert shown[0]["ok"] is True
    assert shown[0]["value"] == {"title": "Dune"}
    assert shown[1]["ok"] is False
    assert shown[1]["error"] == "Limit erreicht"
    assert shown[1]["value"] is None
    assert shown[2]["ok"] is False
    assert shown[2]["error"]
    assert shown[3]["ok"] is None
    # Only the AI features are served as tasks, not every job.
    assert (await client.get(f"/api/v1/ai/tasks/{ids[4]}")).status_code == 404
    assert (await client.get("/api/v1/ai/tasks/9999")).status_code == 404


async def test_the_test_asks_the_provider_and_every_fallback(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    ai = get_ai(app.state.context)
    seen: list[str] = []

    class Probe(FakeAiClient):
        def __init__(self, provider: str) -> None:
            super().__init__()
            self.provider = provider

        async def test(self) -> ServiceStatus:
            return ServiceStatus(ok=self.provider != "groq", message=f"{self.provider} antwortet")

    def build(settings: AiSettings) -> AiClient:
        seen.append(settings.provider.value)
        return Probe(settings.provider.value)

    ai.client_factory = build

    one = await client.post("/api/v1/ai/test", json={"provider": "anthropic"})
    chain = await client.post(
        "/api/v1/ai/test", json={"provider": "anthropic", "fallback_providers": ["groq"]}
    )

    assert one.json()["ok"] is True
    assert one.json()["message"] == "anthropic antwortet"
    assert chain.json()["ok"] is False
    assert chain.json()["message"].splitlines() == [
        "anthropic antwortet",
        "Ersatz 1: groq antwortet",
    ]
    assert seen == ["anthropic", "anthropic", "groq"]


async def test_the_test_says_what_is_missing(client: httpx.AsyncClient) -> None:
    none = await client.post("/api/v1/ai/test")
    no_key = await client.post("/api/v1/ai/test", json={"provider": "anthropic"})
    unknown = await client.post("/api/v1/ai/test", json={"colour": "red"})

    assert none.json()["ok"] is False
    assert "kein KI-Anbieter" in none.json()["message"]
    assert no_key.json()["ok"] is False
    assert "anthropic_api_key" in no_key.json()["message"]
    assert unknown.status_code == 422


async def test_the_models_come_from_the_chosen_provider(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    def build(_settings: AiSettings) -> AiClient:
        return FakeAiClient(model="gpt-x")

    get_ai(app.state.context).client_factory = build

    listed = await client.post("/api/v1/ai/models", json={"provider": "ollama"})

    assert listed.json() == {"ok": True, "message": "", "models": ["gpt-x"]}


async def test_the_models_need_a_provider(client: httpx.AsyncClient) -> None:
    missing = await client.post("/api/v1/ai/models")

    assert missing.json()["ok"] is False
    assert missing.json()["models"] == []


async def test_the_log_is_purged_by_a_daily_job(app: FastAPI) -> None:
    registry = app.state.job_registry

    assert "ai.purge_calls" in registry.kinds
    assert any(job.kind == "ai.purge_calls" for job in registry.recurring)
