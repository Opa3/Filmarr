"""The interventions through the API (FP-14): reading, putting off, leaving, and carrying out
an option."""

from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select

from filmarr.api.v1 import problems as problems_api
from filmarr.connections import get_connections
from filmarr.core.connections.store import ConnectionDraft, create_connection
from filmarr.core.problems.actions import Actions
from filmarr.db.base import utcnow
from filmarr.db.models.jobs import Job
from filmarr.db.models.problems import Problem, ProblemKind, ProblemState
from filmarr.db.models.titles import Title, TitleKind, TitleRequest, TitleStatus
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import (
    HistoryEvent,
    HistoryRecord,
    MediaFile,
    Movie,
    QueueItem,
    Release,
)
from tests.integrations.portal.fake_seerr import API_KEY, FakeSeerr, fixture
from tests.problems.fakes import FakeServices

PROBLEMS = "/api/v1/problems"
GUID = "https://indexer.example/get/9?passkey=SECRETPASSKEY"


@pytest.fixture
async def stopped(app: FastAPI) -> FastAPI:
    """No worker: the jobs the API queues stay in the table to be looked at."""
    await app.state.job_worker.stop()
    return app


@pytest.fixture
def services(stopped: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeServices:
    fake = FakeServices()
    actions = Actions(stopped.state.session_factory, fake)
    monkeypatch.setattr(problems_api, "get_actions", lambda context: actions)
    return fake


async def add(app: FastAPI, kind: ProblemKind, data: dict[str, Any], **fields: Any) -> int:
    now = utcnow()
    async with app.state.session_factory() as session:
        title = Title(
            kind=TitleKind.MOVIE,
            tmdb_id=915935,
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
            state=ProblemState.OPEN,
            title_id=title.id,
            data=data,
            since=now - timedelta(hours=2),
            opened_at=now,
            seen_at=now,
            **fields,
        )
        session.add(row)
        await session.commit()
        return row.id


async def failed_download(app: FastAPI) -> int:
    return await add(
        app,
        ProblemKind.DOWNLOAD_FAILED,
        {
            "service": "radarr",
            "item_id": 21,
            "release": "Anatomy.of.a.Fall.2023.1080p",
            "title_kind": "movie",
            "queue_ids": [312],
            "marker": "x",
        },
        download_id="sabnzbd_nzo_anatomy",
        detail="Download failed: not enough repair blocks",
    )


async def queued(app: FastAPI) -> set[str]:
    async with app.state.session_factory() as session:
        return set((await session.scalars(select(Job.kind))).all())


# ------------------------------------------------------------------------------ reading


async def test_nothing_waits_at_first(client: httpx.AsyncClient) -> None:
    listed = await client.get(PROBLEMS)
    summary = await client.get(f"{PROBLEMS}/summary")

    assert listed.json() == {"items": [], "total": 0, "limit": 50, "offset": 0}
    assert summary.json() == {"open": 0, "snoozed": 0, "by_kind": {}, "unmatched": 0}


async def test_an_intervention_with_its_reason_and_options(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    problem_id = await failed_download(app)

    german = (await client.get(PROBLEMS)).json()["items"][0]
    english = (await client.get(f"{PROBLEMS}/{problem_id}", params={"lang": "en"})).json()

    assert german["id"] == problem_id
    assert german["kind"] == "download_failed"
    assert german["state"] == "open"
    assert german["reason"] == (
        "Der Download von „Anatomy of a Fall“ (Film, 2023) ist fehlgeschlagen: "
        "Download failed: not enough repair blocks."
    )
    assert english["reason"].startswith("The download of “Anatomy of a Fall” (film, 2023) failed")
    assert german["options"] == ["blocklist_search", "other_release", "remove"]
    assert german["primary"] == 3
    assert german["title"]["name"] == "Anatomy of a Fall"
    assert german["title"]["poster"].endswith("/poster")
    assert german["working"] is False
    # What only Filmarr needs stays inside.
    assert "marker" not in german["data"] and "queue_ids" not in german["data"]
    summary = (await client.get(f"{PROBLEMS}/summary")).json()
    assert summary == {
        "open": 1,
        "snoozed": 0,
        "by_kind": {"download_failed": 1},
        "unmatched": 0,
    }


async def test_putting_off_leaving_and_opening_again(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    problem_id = await failed_download(app)

    snoozed = await client.post(f"{PROBLEMS}/{problem_id}/snooze", json={"hours": 3})
    assert snoozed.status_code == 200, snoozed.text
    assert snoozed.json()["state"] == "snoozed"
    assert snoozed.json()["decided_by"] == "user:api"
    only_open = (await client.get(PROBLEMS, params={"state": "open"})).json()
    assert only_open["total"] == 0

    left = await client.post(f"{PROBLEMS}/{problem_id}/dismiss")
    assert left.json()["state"] == "dismissed"
    assert (await client.get(PROBLEMS)).json()["total"] == 0
    dismissed = (await client.get(PROBLEMS, params={"state": "dismissed"})).json()
    assert [item["id"] for item in dismissed["items"]] == [problem_id]

    again = await client.post(f"{PROBLEMS}/{problem_id}/reopen")
    assert again.json()["state"] == "open"

    twice = await client.post(f"{PROBLEMS}/{problem_id}/reopen")
    assert twice.status_code == 409
    assert twice.json()["detail"]["code"] == "closed"


async def test_an_unknown_intervention(client: httpx.AsyncClient) -> None:
    response = await client.get(f"{PROBLEMS}/4711")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "unknown_problem"


async def test_looking_again_is_queued(stopped: FastAPI, client: httpx.AsyncClient) -> None:
    response = await client.post(f"{PROBLEMS}/detect")

    assert response.status_code == 202
    assert {"problems.detect", "problems.services"} <= await queued(stopped)


# --------------------------------------------------------------------------- deciding


async def test_removing_a_download(
    stopped: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    problem_id = await failed_download(stopped)
    services.radarr_fake.entries = [
        QueueItem(id=312, download_id="SABnzbd_nzo_ANATOMY", title="Anatomy.of.a.Fall.2023")
    ]

    response = await client.post(f"{PROBLEMS}/{problem_id}/actions/remove")

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["ok"], body["message"]) == (True, "download removed")
    assert body["problem"]["action"] == "remove"
    assert body["problem"]["working"] is True
    assert services.radarr_fake.made("remove") == [(312, True, False, True)]
    # The sync looks at the queue, the detection at the interventions.
    assert {"sync.now", "problems.detect"} <= await queued(stopped)


async def test_loading_another_release(
    stopped: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    problem_id = await failed_download(stopped)
    services.radarr_fake.entries = [
        QueueItem(id=312, download_id="SABnzbd_nzo_ANATOMY", title="Anatomy.of.a.Fall.2023")
    ]
    services.radarr_fake.hits = [
        Release(guid=GUID, indexer_id=2, title="Anatomy.of.a.Fall.2023.2160p", movie_id=21)
    ]

    offered = await client.get(f"{PROBLEMS}/{problem_id}/releases")
    assert offered.status_code == 200, offered.text
    assert offered.json()["replaces"] == ["Anatomy.of.a.Fall.2023"]
    assert "SECRETPASSKEY" not in offered.text
    (release,) = offered.json()["releases"]

    response = await client.post(
        f"{PROBLEMS}/{problem_id}/actions/other_release", json={"release_id": release["id"]}
    )

    assert response.status_code == 200, response.text
    assert services.radarr_fake.made("grab") == [(GUID, 2, None, None)]
    assert "SECRETPASSKEY" not in response.text


async def test_what_cannot_be_done_is_said(
    stopped: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    problem_id = await failed_download(stopped)

    not_offered = await client.post(f"{PROBLEMS}/{problem_id}/actions/approve")
    expired = await client.post(
        f"{PROBLEMS}/{problem_id}/actions/other_release", json={"release_id": "0" * 16}
    )
    missing = await client.post(f"{PROBLEMS}/{problem_id}/actions/other_release")
    gone = await client.post(f"{PROBLEMS}/{problem_id}/actions/remove")
    unknown_option = await client.post(f"{PROBLEMS}/{problem_id}/actions/explode")

    assert (not_offered.status_code, not_offered.json()["detail"]["code"]) == (409, "not_offered")
    assert (expired.status_code, expired.json()["detail"]["code"]) == (409, "expired")
    assert (missing.status_code, missing.json()["detail"]["code"]) == (422, "invalid")
    assert (gone.status_code, gone.json()["detail"]["code"]) == (409, "gone")
    assert unknown_option.status_code == 422


# ----------------------------------------------------------------- approving in Seerr


async def test_approving_a_waiting_request_from_its_intervention(
    stopped: FastAPI, client: httpx.AsyncClient
) -> None:
    seerr = FakeSeerr()
    waiting, approved = fixture("request_movie"), fixture("request_movie")
    waiting["status"], approved["status"] = 1, 2
    seerr.on("GET", "/request/44", waiting, approved)
    seerr.on("POST", "/request/44/approve", approved)
    connections = get_connections(stopped.state.context)
    connections.use_transport(ServiceKind.SEERR, seerr.transport())
    async with stopped.state.session_factory() as session:
        connection = await create_connection(
            session,
            stopped.state.cipher,
            ConnectionDraft(
                kind=ServiceKind.SEERR, base_url="http://seerr:5055", api_key=SecretStr(API_KEY)
            ),
        )
        await session.commit()
    problem_id = await add(stopped, ProblemKind.APPROVAL, {"requested_by": "Mara"})
    async with stopped.state.session_factory() as session:
        row = await session.get(Problem, problem_id)
        assert row is not None and row.title_id is not None
        request = TitleRequest(
            title_id=row.title_id,
            connection_id=connection.id,
            service_id=44,
            status="pending",
            requested_by_name="Mara",
            requested_at=utcnow(),
            changed_at=utcnow(),
        )
        session.add(request)
        await session.flush()
        row.request_id = request.id
        await session.commit()

    response = await client.post(f"{PROBLEMS}/{problem_id}/actions/approve")

    assert response.status_code == 200, response.text
    assert response.json()["message"] == "request 44 is approved"
    assert seerr.called("POST", "/request/44/approve")
    async with stopped.state.session_factory() as session:
        decided = await session.get(TitleRequest, request.id)
        assert decided is not None and decided.status == "approved"
        noted = await session.get(Problem, problem_id)
    assert noted is not None and noted.decided_by == "user:api"
    assert {"sync.now", "problems.detect"} <= await queued(stopped)


# ------------------------------------------------------------------- several at once


async def add_unmatched(app: FastAPI, download_id: str, **data: Any) -> int:
    """A finished download Radarr cannot match to a film (no title)."""
    now = utcnow()
    async with app.state.session_factory() as session:
        row = Problem(
            key=f"import_blocked:1:{download_id}",
            kind=ProblemKind.IMPORT_BLOCKED,
            state=ProblemState.OPEN,
            download_id=download_id,
            data={"service": "radarr", "release": f"{download_id}.2023", **data},
            since=now - timedelta(hours=5),
            opened_at=now,
            seen_at=now,
        )
        session.add(row)
        await session.commit()
        return row.id


async def test_downloads_no_title_belongs_to_are_told_apart(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    film = await failed_download(app)
    unknown = await add_unmatched(app, "audiobook")

    everything = (await client.get(PROBLEMS)).json()
    only_unknown = (await client.get(PROBLEMS, params={"unmatched": "true"})).json()
    summary = (await client.get(f"{PROBLEMS}/summary")).json()

    assert {item["id"] for item in everything["items"]} == {film, unknown}
    assert [item["id"] for item in only_unknown["items"]] == [unknown]
    assert only_unknown["total"] == 1
    assert summary["open"] == 2
    assert summary["unmatched"] == 1


async def test_taking_downloads_away_for_many_needs_the_confirmation(
    stopped: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    services.radarr_fake.entries = [
        QueueItem(id=1, download_id="One", title="One.2023"),
        QueueItem(id=2, download_id="Two", title="Two.2023"),
    ]
    ids = [await add_unmatched(stopped, "one"), await add_unmatched(stopped, "two")]

    unconfirmed = await client.post(f"{PROBLEMS}/bulk", json={"ids": ids, "action": "remove"})

    assert unconfirmed.status_code == 422
    assert unconfirmed.json()["detail"]["code"] == "confirm_required"
    assert services.radarr_fake.made("remove") == []

    confirmed = await client.post(
        f"{PROBLEMS}/bulk", json={"ids": ids, "action": "remove", "confirm": True}
    )

    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert [(done["id"], done["ok"]) for done in body["done"]] == [(ids[0], True), (ids[1], True)]
    assert body["failed"] == []
    assert services.radarr_fake.made("remove") == [(1, True, False, True), (2, True, False, True)]
    # The sync looks at the queue, the detection at the interventions.
    assert {"sync.now", "problems.detect"} <= await queued(stopped)


async def test_retrying_the_import_of_many_says_which_did_not_go(
    stopped: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    unknown = await add_unmatched(stopped, "audiobook")
    waiting = await add(stopped, ProblemKind.APPROVAL, {"requested_by": "Mara"})

    response = await client.post(
        f"{PROBLEMS}/bulk", json={"ids": [unknown, waiting, 4711], "action": "retry_import"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [done["id"] for done in body["done"]] == [unknown]
    assert {(failed["id"], failed["code"]) for failed in body["failed"]} == {
        (waiting, "not_offered"),
        (4711, "unknown_problem"),
    }
    assert services.radarr_fake.made("refresh") == [None]
    async with stopped.state.session_factory() as session:
        row = await session.get(Problem, unknown)
    assert row is not None and row.decided_by == "user:api"


async def test_leaving_many_alone_and_taking_it_back(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    ids = [await add_unmatched(app, "one"), await add_unmatched(app, "two")]

    left = await client.post(f"{PROBLEMS}/bulk", json={"ids": ids, "action": "dismiss"})
    assert [done["id"] for done in left.json()["done"]] == ids
    assert (await client.get(PROBLEMS)).json()["total"] == 0

    snoozed = await client.post(f"{PROBLEMS}/bulk", json={"ids": ids, "action": "reopen"})
    assert [done["id"] for done in snoozed.json()["done"]] == ids
    again = await client.post(f"{PROBLEMS}/bulk", json={"ids": ids, "action": "snooze", "hours": 3})
    assert again.status_code == 200, again.text
    items = (await client.get(PROBLEMS)).json()["items"]
    assert {item["state"] for item in items} == {"snoozed"}


async def test_what_cannot_be_applied_to_many_is_refused(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    problem_id = await failed_download(app)

    for action in ("import", "other_release", "decline", "explode"):
        response = await client.post(
            f"{PROBLEMS}/bulk", json={"ids": [problem_id], "action": action}
        )
        assert (response.status_code, response.json()["detail"]["code"]) == (422, "invalid")
    nothing = await client.post(f"{PROBLEMS}/bulk", json={"ids": [], "action": "dismiss"})
    too_many = await client.post(
        f"{PROBLEMS}/bulk", json={"ids": list(range(1, 52)), "action": "dismiss"}
    )
    assert nothing.status_code == 422
    assert too_many.status_code == 422


async def test_deleting_the_file_of_a_report_after_a_look(
    stopped: FastAPI, client: httpx.AsyncClient, services: FakeServices
) -> None:
    problem_id = await add(
        stopped,
        ProblemKind.REPORT,
        {
            "service": "radarr",
            "item_id": 21,
            "issue": 1,
            "issue_type": "audio",
            "title_kind": "movie",
            "has_file": True,
        },
    )
    file = MediaFile(id=40, relative_path="film.mkv", size_bytes=9_000)
    services.radarr_fake.films = {21: Movie(id=21, title="Film", has_file=True, file=file)}
    services.radarr_fake.past = [
        HistoryRecord(
            id=number,
            event=event,
            date=utcnow() - timedelta(days=9 - number),
            movie_id=21,
            download_id="ABC",
            source_title="Film.2023-BAD",
            file_id=40 if event is HistoryEvent.IMPORTED else None,
        )
        for number, event in ((1, HistoryEvent.GRABBED), (2, HistoryEvent.IMPORTED))
    ]

    looked = await client.get(f"{PROBLEMS}/{problem_id}/replace")
    assert looked.json() == {
        "file": {
            "id": 40,
            "name": "film.mkv",
            "quality": None,
            "size_bytes": 9_000,
            "episodes": [],
        },
        "release": "Film.2023-BAD",
        "blocks": True,
    }

    blind = await client.post(f"{PROBLEMS}/{problem_id}/actions/replace_file")
    assert (blind.status_code, blind.json()["detail"]["code"]) == (409, "changed")
    assert services.radarr_fake.calls == []

    services.radarr_fake.refuse = {"mark_failed"}
    half = await client.post(f"{PROBLEMS}/{problem_id}/actions/replace_file", json={"file_id": 40})
    assert half.status_code == 409
    assert (half.json()["detail"]["code"], half.json()["detail"]["done"]) == (
        "refused",
        "file_deleted",
    )

    services.radarr_fake.refuse = set()
    done = await client.post(f"{PROBLEMS}/{problem_id}/actions/replace_file", json={"file_id": 40})
    assert done.status_code == 200, done.text
    assert done.json()["problem"]["working"] is True
    assert {"sync.now", "problems.detect"} <= await queued(stopped)
