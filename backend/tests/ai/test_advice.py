"""Advice of the language model on an intervention: what it sees, that it names only an offered
option, and that it never carries anything out (``core/ai/advice.py``,
``POST /api/v1/problems/{id}/advice``)."""

import asyncio
from datetime import datetime, timedelta
from itertools import count
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.ai import AiService
from filmarr.core.ai.advice import Advice, AdviceError, advisable, advise
from filmarr.core.problems.options import Option
from filmarr.core.problems.store import options as options_of
from filmarr.core.settings.sections.ai import AiSettings
from filmarr.db.base import utcnow
from filmarr.db.models.ai import AiCall
from filmarr.db.models.events import Event
from filmarr.db.models.jobs import Job
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title, TitleKind, TitleStatus
from filmarr.integrations.ai.base import AiClient
from filmarr.jobs.handlers._ai import get_ai
from filmarr.jobs.worker import JobWorker
from tests.ai.fakes import FakeAiClient

PASSKEY = "SECRETPASSKEY"
_tmdb = count(915935)
"""A title of its own for every intervention."""
BLOCKED = {
    "service": "radarr",
    "item_id": 21,
    "release": "Anatomy.of.a.Fall.2023.German.DL.1080p.BluRay.x264-GRP",
    "quality": "Bluray-1080p",
    "size_bytes": 12 * 1024**3,
    "protocol": "usenet",
    "indexer": "Usenet Indexer",
    "messages": ["Found matching movie via grab history, but release was matched to movie by ID"],
    "title_kind": "movie",
    "queue_ids": [312],
    "marker": "x",
    "guid": f"https://indexer.example/get/9?passkey={PASSKEY}",
}


@pytest.fixture
def session_factory(app: FastAPI) -> async_sessionmaker[AsyncSession]:
    """The database of the application: the calls of the model are logged there."""
    factory: async_sessionmaker[AsyncSession] = app.state.session_factory
    return factory


@pytest.fixture
async def ai(app: FastAPI) -> AiService:
    await app.state.job_worker.stop(grace=0)
    await app.state.settings_store.update(
        "ai", {"provider": "anthropic", "anthropic_api_key": "sk-ant-test-key-123456"}
    )
    return get_ai(app.state.context)


@pytest.fixture
async def worker(
    app: FastAPI,
    ai: AiService,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> JobWorker:
    """A job worker for the advice alone. The detection of interventions would close the
    made-up ones here (their cause is not in the queue), so nothing recurring is queued and
    nothing that waits from the start runs."""
    async with session_factory() as session:
        await session.execute(delete(Job))
        await session.commit()

    async def nothing(now: datetime) -> None:
        return None

    worker: JobWorker = app.state.job_worker
    monkeypatch.setattr(worker, "_enqueue_recurring", nothing)
    return worker


def play(ai: AiService, client: FakeAiClient) -> FakeAiClient:
    def build(_settings: AiSettings) -> AiClient:
        return client

    ai.client_factory = build
    return client


def verdict(option: str, confidence: str = "high", reason: str = "Die Meldung ist harmlos.") -> Any:
    return FakeAiClient.json({"option": option, "confidence": confidence, "reason": reason})


def prompt_of(client: FakeAiClient) -> str:
    return "\n".join(message.content for message in client.asked[0][0])


async def add(
    session_factory: async_sessionmaker[AsyncSession],
    kind: ProblemKind = ProblemKind.IMPORT_BLOCKED,
    data: dict[str, Any] | None = None,
    *,
    state: ProblemState = ProblemState.OPEN,
    **fields: Any,
) -> int:
    now = utcnow()
    async with session_factory() as session:
        title = Title(
            kind=TitleKind.MOVIE,
            tmdb_id=next(_tmdb),
            name="Anatomy of a Fall",
            sort_name="anatomy of a fall",
            year=2023,
            status=TitleStatus.DOWNLOADING,
        )
        session.add(title)
        await session.flush()
        row = Problem(
            key=f"{kind.value}:{title.id}",
            kind=kind,
            state=state,
            title_id=title.id,
            data=BLOCKED if data is None else data,
            since=now - timedelta(hours=5),
            opened_at=now,
            seen_at=now,
            download_id="abc",
            detail="Found matching movie via grab history",
            **fields,
        )
        session.add(row)
        await session.commit()
        return row.id


# ------------------------------------------------------------------------------ the advice


async def test_the_model_sees_the_case_and_names_one_of_the_options(
    session_factory: async_sessionmaker[AsyncSession], ai: AiService
) -> None:
    problem_id = await add(session_factory)
    model = play(
        ai,
        verdict(
            "import", "high", "Radarr hat den Film über die ID zugeordnet, die Dateien passen."
        ),
    )

    async with session_factory() as session:
        advice = await advise(session, ai, problem_id, actor="user:alex")
        calls = (await session.scalars(select(AiCall))).all()

    assert advice == Advice(
        problem_id=problem_id,
        option=Option.IMPORT,
        confidence="high",
        reason="Radarr hat den Film über die ID zugeordnet, die Dateien passen.",
    )
    prompt = prompt_of(model)
    assert "Anatomy of a Fall" in prompt and "import_blocked" in prompt
    assert "Found matching movie via grab history" in prompt, "what the service said"
    assert "Anatomy.of.a.Fall.2023.German.DL.1080p.BluRay.x264-GRP" in prompt
    assert "12.0 GB" in prompt and "Bluray-1080p" in prompt
    assert "5 hours" in prompt
    for option in ("import", "other_release", "remove", "retry_import", "blocklist_search"):
        assert f"{option}:" in prompt, "every option of the card is offered"
    assert PASSKEY not in prompt, "the link of the release stays inside"
    assert "marker" not in prompt and "queue_ids" not in prompt
    assert [(call.feature, call.problem_id, call.actor) for call in calls] == [
        ("advice", problem_id, "user:alex")
    ]


async def test_only_the_options_of_the_card_are_offered(
    session_factory: async_sessionmaker[AsyncSession], ai: AiService
) -> None:
    # A download Radarr cannot match has no film to import it as (and no other release to pick).
    unmatched = {key: value for key, value in BLOCKED.items() if key != "item_id"}
    problem_id = await add(session_factory, data=unmatched)
    model = play(ai, verdict("remove", "medium"))

    async with session_factory() as session:
        advice = await advise(session, ai, problem_id)

    prompt = prompt_of(model)
    assert advice.option is Option.REMOVE
    offered = {line.split(":")[0] for line in prompt.splitlines() if ": " in line}
    assert "import" not in offered and "other_release" not in offered
    assert {"remove", "retry_import", "blocklist_search"} <= offered


async def test_an_option_that_is_not_offered_is_no_answer(
    session_factory: async_sessionmaker[AsyncSession], ai: AiService
) -> None:
    problem_id = await add(session_factory, ProblemKind.DOWNLOAD_FAILED)
    play(ai, verdict("import"))  # an import of a download that failed is not on the card

    async with session_factory() as session:
        with pytest.raises(AdviceError, match="keine Möglichkeit"):
            await advise(session, ai, problem_id)


async def test_a_model_that_is_not_sure_says_so(
    session_factory: async_sessionmaker[AsyncSession], ai: AiService
) -> None:
    problem_id = await add(
        session_factory, ProblemKind.STALLED, {"service": "radarr", "item_id": 3}
    )
    play(ai, verdict("wait", "low", "Es ist nicht zu erkennen, ob der Download noch kommt."))

    async with session_factory() as session:
        advice = await advise(session, ai, problem_id)

    assert advice.option is Option.WAIT and advice.confidence == "low"


async def test_what_does_not_get_advice_is_refused_before_the_model_is_asked(
    session_factory: async_sessionmaker[AsyncSession], ai: AiService
) -> None:
    approval = await add(session_factory, ProblemKind.APPROVAL, {"requested_by": "Mara"})
    service = await add(
        session_factory, ProblemKind.SERVICE, {"subject": "connection", "service": "radarr"}
    )
    single = await add(session_factory, ProblemKind.REQUEST_FAILED, {})
    closed = await add(session_factory, state=ProblemState.RESOLVED, closed_at=utcnow())
    model = play(ai, FakeAiClient())

    async with session_factory() as session:
        for problem_id, why in (
            (approval, "keinen Rat"),
            (service, "keinen Rat"),
            (single, "keinen Rat"),
            (closed, "erledigt"),
            (999, "nicht mehr"),
        ):
            with pytest.raises(AdviceError, match=why):
                await advise(session, ai, problem_id)

    assert model.asked == []


async def test_a_page_may_offer_the_advice_where_the_choice_is_not_obvious(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    found = {
        kind: await add(session_factory, kind, {"service": "radarr", "item_id": 1})
        for kind in (
            ProblemKind.IMPORT_BLOCKED,
            ProblemKind.DOWNLOAD_FAILED,
            ProblemKind.STALLED,
            ProblemKind.NOT_FOUND,
            ProblemKind.APPROVAL,
            ProblemKind.REQUEST_FAILED,
        )
    }

    async with session_factory() as session:
        flags = {
            kind: advisable(row, options_of(row))
            for kind, problem_id in found.items()
            if (row := await session.get(Problem, problem_id)) is not None
        }

    assert flags == {
        ProblemKind.IMPORT_BLOCKED: True,
        ProblemKind.DOWNLOAD_FAILED: True,
        ProblemKind.STALLED: True,
        ProblemKind.NOT_FOUND: True,
        ProblemKind.APPROVAL: False,
        ProblemKind.REQUEST_FAILED: False,
    }


# --------------------------------------------------------------------------------- the API

PROBLEMS = "/api/v1/problems"


async def finished(client: httpx.AsyncClient, task: dict[str, Any]) -> dict[str, Any]:
    async with asyncio.timeout(10):
        while task["ok"] is None:
            await asyncio.sleep(0.05)
            task = (await client.get(f"/api/v1/ai/tasks/{task['id']}")).json()
    return task


async def test_the_advice_is_off_until_it_is_switched_on(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    problem_id = await add(session_factory)

    shown = await client.get("/api/v1/settings/advice")
    asked = await client.post(f"{PROBLEMS}/{problem_id}/advice")

    assert shown.json() == {"enabled": False}
    assert asked.status_code == 409


async def test_the_advice_goes_through_a_job_and_changes_nothing(
    client: httpx.AsyncClient,
    app: FastAPI,
    ai: AiService,
    worker: JobWorker,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await app.state.settings_store.update("advice", {"enabled": True})
    problem_id = await add(session_factory)
    play(ai, verdict("import", reason="Die Dateien passen zum Film."))
    before = (await client.get(f"{PROBLEMS}/{problem_id}")).json()

    # Both ask before the worker runs: started first, it may finish the job in between.
    queued = await client.post(f"{PROBLEMS}/{problem_id}/advice")
    again = await client.post(f"{PROBLEMS}/{problem_id}/advice")
    await worker.start()
    task = await finished(client, queued.json())

    assert queued.status_code == 202
    assert again.json()["id"] == queued.json()["id"], "asking again while it waits: the same task"
    assert task["kind"] == "ai.advise" and task["ok"] is True
    assert task["value"] == {
        "problem_id": problem_id,
        "option": "import",
        "confidence": "high",
        "reason": "Die Dateien passen zum Film.",
    }
    after = (await client.get(f"{PROBLEMS}/{problem_id}")).json()
    assert before["advisable"] is True
    assert after == before, "advice only says; the intervention is as it was"
    async with session_factory() as session:
        actions = await session.scalar(
            select(func.count()).select_from(Event).where(Event.event_type.like("action.%"))
        )
    assert actions == 0, "nothing was carried out"
    calls = (await client.get("/api/v1/ai/calls?feature=advice")).json()
    assert len(calls) == 1 and calls[0]["actor"].startswith("user:")


async def test_a_model_that_fails_ends_the_task_with_a_sentence(
    client: httpx.AsyncClient,
    app: FastAPI,
    ai: AiService,
    worker: JobWorker,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await app.state.settings_store.update("advice", {"enabled": True})
    problem_id = await add(session_factory, ProblemKind.DOWNLOAD_FAILED)
    play(ai, verdict("import"))
    await worker.start()

    task = await finished(client, (await client.post(f"{PROBLEMS}/{problem_id}/advice")).json())

    assert task["ok"] is False
    assert "keine Möglichkeit" in task["error"]


async def test_the_api_refuses_what_gets_no_advice(
    client: httpx.AsyncClient,
    app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await app.state.settings_store.update("advice", {"enabled": True})
    approval = await add(session_factory, ProblemKind.APPROVAL, {"requested_by": "Mara"})
    closed = await add(session_factory, state=ProblemState.RESOLVED, closed_at=utcnow())

    refused = [
        await client.post(f"{PROBLEMS}/{approval}/advice"),
        await client.post(f"{PROBLEMS}/{closed}/advice"),
        await client.post(f"{PROBLEMS}/4242/advice"),
    ]

    assert [response.status_code for response in refused] == [409, 409, 404]
    assert (await client.get(f"{PROBLEMS}/{approval}")).json()["advisable"] is False
    assert (await client.get(f"{PROBLEMS}/{closed}")).json()["advisable"] is False


async def test_the_advice_is_for_admins_only(
    anonymous_client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    problem_id = await add(session_factory)

    response = await anonymous_client.post(f"{PROBLEMS}/{problem_id}/advice")

    assert response.status_code == 401
