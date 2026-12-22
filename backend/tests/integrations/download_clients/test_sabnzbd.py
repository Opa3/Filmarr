"""The SABnzbd adapter against a stand-in for SABnzbd's API."""

from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
)
from filmarr.integrations.download_clients.base import (
    ClientOverview,
    ConnectionState,
    DownloadClient,
    DownloadProtocol,
    DownloadStage,
    DownloadState,
    InvalidDownloadIdError,
    UsenetClient,
    UsenetDetails,
)
from filmarr.integrations.download_clients.sabnzbd import (
    HISTORY_LIMIT,
    IDS_PER_CALL,
    Sabnzbd,
    build,
)
from filmarr.integrations.registry import adapter_available, build_adapter
from filmarr.logging import redact
from tests.integrations.download_clients.fake_sabnzbd import (
    API_KEY,
    NZB_KEY,
    SABNZBD_URL,
    FakeSabnzbd,
    history_slot,
    queue_slot,
)

OURS = ("movies", "tv")
"""The categories of Radarr and Sonarr. Everything else in the client belongs to others."""

# The jobs of the fixtures. Old ids and the UUIDs of newer versions, on purpose.
MOVIE = "SABnzbd_nzo_p86tgx"  # queue, movies, downloading
EPISODE = "5a1c2e8e-3b6f-4d0a-9f27-0c4be1d2a3f4"  # queue, tv, queued
DUPLICATE = "SABnzbd_nzo_k3x9wq"  # queue, movies, paused as a duplicate
FOREIGN = "SABnzbd_nzo_f0reig"  # queue, audiobooks
BY_HAND = "SABnzbd_nzo_byhand"  # queue, no category
UNPACKING = "0c9e7d2a-8f41-4b7e-a6d3-5e1f2a3b4c5d"  # history, tv, post-processing
DONE = "SABnzbd_nzo_sdkoun"  # history, movies, completed
FAILED = "7f3d5b1c-2a6e-4c8d-b0f9-1e2d3c4b5a69"  # history, movies, failed
FOREIGN_DONE = "SABnzbd_nzo_f0rdon"  # history, audiobooks
OLD_EPISODE = "SABnzbd_nzo_tv0003"  # history, tv, completed a day earlier

QUEUE = {"mode": "queue", "output": "json", "limit": "0"}
"""The call that reads the whole queue."""


def connection(**values: Any) -> ConnectionConfig:
    defaults: dict[str, Any] = {
        "id": 7,
        "kind": ServiceKind.SABNZBD,
        "name": "Usenet",
        "base_url": SABNZBD_URL,
        "api_key": SecretStr(API_KEY),
    }
    return ConnectionConfig(**{**defaults, **values})


@pytest.fixture
def fake() -> FakeSabnzbd:
    return FakeSabnzbd()


@pytest.fixture
async def sabnzbd(fake: FakeSabnzbd) -> AsyncIterator[Sabnzbd]:
    async with build(connection(), transport=fake.transport) as adapter:
        yield adapter


def answering(answer: Callable[[httpx.Request], httpx.Response]) -> Sabnzbd:
    return build(connection(), transport=httpx.MockTransport(answer))


def history_call(category: str | None = None, **more: str) -> dict[str, str]:
    call = {"mode": "history", "output": "json", "limit": str(HISTORY_LIMIT), **more}
    return call | ({"cat": category, "category": category} if category else {})


# --- the contract --------------------------------------------------------------------------


async def test_the_registry_builds_the_adapter(fake: FakeSabnzbd) -> None:
    assert adapter_available(ServiceKind.SABNZBD)

    async with build_adapter(connection(), transport=fake.transport) as adapter:
        assert isinstance(adapter, Sabnzbd)
        assert isinstance(adapter, DownloadClient)
        assert isinstance(adapter, UsenetClient)
        assert adapter.kind is ServiceKind.SABNZBD
        assert adapter.protocol is DownloadProtocol.USENET
        status = await adapter.status()

    assert status.model_dump() == {
        "ok": True,
        "version": "4.5.1",
        "instance_name": None,
        "message": "",
        "auth_failed": False,
    }


async def test_the_key_travels_in_the_address_of_the_api(fake: FakeSabnzbd) -> None:
    async with build(
        connection(base_url=f"{SABNZBD_URL}/sabnzbd/"), transport=fake.transport
    ) as adapter:
        assert (await adapter.status()).ok

    assert fake.paths == ["/sabnzbd/api", "/sabnzbd/api"]
    assert [call["mode"] for call in fake.calls] == ["version", "queue"]


# --- status --------------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["wrong-key-0123456789", NZB_KEY])
@pytest.mark.parametrize("old_refusal", [False, True])
async def test_status_asks_for_the_api_key_and_not_the_nzb_key(key: str, old_refusal: bool) -> None:
    fake = FakeSabnzbd(old_refusal=old_refusal)
    async with build(connection(api_key=SecretStr(key)), transport=fake.transport) as adapter:
        status = await adapter.status()

    refusal = "API key incorrect" if old_refusal else "HTTP 403"
    assert status.ok is False
    assert status.version == "4.5.1", "the version needs no key"
    assert status.message == (
        f"Usenet: access denied ({refusal}). "
        "Use the API key from Config → General, not the NZB key."
    )
    assert key not in status.message


async def test_status_without_a_key_says_that_one_is_required() -> None:
    fake = FakeSabnzbd(old_refusal=True)
    async with build(connection(api_key=None), transport=fake.transport) as adapter:
        status = await adapter.status()

    assert status.ok is False
    assert status.message.startswith("Usenet: access denied (API key required).")
    assert "apikey" not in fake.calls[-1]


async def test_status_tells_a_refused_host_name_from_a_refused_key() -> None:
    def refuses_the_host(_: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Access denied - Hostname verification failed")

    async with answering(refuses_the_host) as adapter:
        status = await adapter.status()

    assert status.ok is False
    assert status.message.startswith("Usenet: access denied (HTTP 403). SABnzbd refuses the host")
    assert "host_whitelist" in status.message


async def test_status_reports_problems_instead_of_raising() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    def something_else(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"name": "not SABnzbd"})

    def a_web_page(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body>router</body></html>")

    def broken(_: httpx.Request) -> httpx.Response:
        return httpx.Response(502)

    messages = []
    for answer in (down, something_else, a_web_page, broken):
        async with answering(answer) as adapter:
            status = await adapter.status()
        assert status.ok is False
        messages.append(status.message)

    assert messages == [
        "Usenet: not reachable",
        "Usenet: the address does not answer like SABnzbd",
        "Usenet: response is not valid JSON",
        "Usenet: server error (HTTP 502)",
    ]


async def test_status_keeps_the_version_when_the_queue_fails(fake: FakeSabnzbd) -> None:
    def no_queue(request: httpx.Request) -> httpx.Response:
        if request.url.params["mode"] == "queue":
            return httpx.Response(500)
        return fake.handle(request)

    async with answering(no_queue) as adapter:
        status = await adapter.status()

    assert (status.ok, status.version) == (False, "4.5.1")
    assert status.message == "Usenet: server error (HTTP 500)"


# --- downloads -----------------------------------------------------------------------------


async def test_downloads_are_the_queue_and_then_the_history(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    downloads = await sabnzbd.downloads()

    assert [download.download_id for download in downloads] == [
        MOVIE,
        EPISODE,
        DUPLICATE,
        FOREIGN,
        BY_HAND,
        UNPACKING,
        DONE,
        FAILED,
        FOREIGN_DONE,
        OLD_EPISODE,
    ]
    assert [(download.state, download.client_state, download.stage) for download in downloads] == [
        (DownloadState.DOWNLOADING, "Downloading", None),
        (DownloadState.QUEUED, "Queued", None),
        (DownloadState.PAUSED, "Paused", None),
        (DownloadState.QUEUED, "Queued", None),
        (DownloadState.QUEUED, "Propagating", None),
        (DownloadState.PROCESSING, "Extracting", DownloadStage.UNPACKING),
        (DownloadState.COMPLETED, "Completed", None),
        (DownloadState.ERROR, "Failed", None),
        (DownloadState.COMPLETED, "Completed", None),
        (DownloadState.COMPLETED, "Completed", None),
    ]
    assert {download.protocol for download in downloads} == {DownloadProtocol.USENET}
    assert all(download.torrent is None for download in downloads)
    assert fake.calls == [QUEUE, history_call()], "the queue is read before the history"


async def test_a_job_of_the_queue(sabnzbd: Sabnzbd) -> None:
    movie, _, duplicate, _, by_hand = (await sabnzbd.downloads())[:5]

    assert movie.model_dump(exclude={"progress"}) == {
        "download_id": MOVIE,
        "protocol": DownloadProtocol.USENET,
        "name": "Big.Buck.Bunny.2008.1080p.BluRay.x264-DEMO",
        "category": "movies",
        "state": DownloadState.DOWNLOADING,
        "client_state": "Downloading",
        "stage": None,
        "size_bytes": 1_339_713_126,
        "remaining_bytes": 529_604_280,
        "download_speed": None,
        "eta": timedelta(minutes=6, seconds=30),
        "added_at": datetime(2026, 12, 9, 21, 0, tzinfo=UTC),
        "completed_at": None,
        "error": None,
        "torrent": None,
        "usenet": {"labels": (), "action": None, "can_retry": False},
    }
    assert movie.progress == pytest.approx(0.6047, abs=0.0001)
    assert duplicate.usenet == UsenetDetails(labels=("DUPLICATE",))
    assert (duplicate.progress, duplicate.eta) == (0.0, timedelta(hours=1, minutes=11, seconds=28))
    assert (by_hand.category, by_hand.usenet) == (
        "",
        UsenetDetails(labels=("PROPAGATING 12 min",)),
    )


async def test_a_job_of_the_history(sabnzbd: Sabnzbd) -> None:
    unpacking, done, failed = (await sabnzbd.downloads())[5:8]

    assert done.model_dump() == {
        "download_id": DONE,
        "protocol": DownloadProtocol.USENET,
        "name": "Tears.of.Steel.2012.1080p.BluRay.x264-DEMO",
        "category": "movies",
        "state": DownloadState.COMPLETED,
        "client_state": "Completed",
        "stage": None,
        "progress": 1.0,
        "size_bytes": 1_988_236_279,
        "remaining_bytes": 0,
        "download_speed": None,
        "eta": None,
        "added_at": datetime(2026, 12, 9, 19, 20, tzinfo=UTC),
        "completed_at": datetime(2026, 12, 9, 20, 0, tzinfo=UTC),
        "error": None,
        "torrent": None,
        "usenet": {"labels": (), "action": None, "can_retry": False},
    }
    assert (failed.progress, failed.remaining_bytes) == (0.0, None)
    assert failed.error == "Repair failed, not enough repair blocks (125 short)"
    assert failed.usenet == UsenetDetails(can_retry=True)
    assert failed.completed_at == datetime(2026, 12, 9, 19, 0, tzinfo=UTC)
    assert (unpacking.progress, unpacking.remaining_bytes) == (1.0, 0)
    assert unpacking.usenet == UsenetDetails(action="Unpacking: 03/12")
    assert unpacking.completed_at is None, "post-processing is not completed"


@pytest.mark.parametrize(
    ("word", "state", "stage"),
    [
        ("Downloading", DownloadState.DOWNLOADING, None),
        ("Fetching", DownloadState.DOWNLOADING, DownloadStage.REPAIRING),
        ("Queued", DownloadState.QUEUED, None),
        ("Grabbing", DownloadState.QUEUED, None),
        ("Propagating", DownloadState.QUEUED, None),
        ("Paused", DownloadState.PAUSED, None),
        ("Checking", DownloadState.PROCESSING, DownloadStage.VERIFYING),
        ("A word of a later version", DownloadState.QUEUED, None),
    ],
)
async def test_the_words_of_the_queue(
    fake: FakeSabnzbd,
    sabnzbd: Sabnzbd,
    word: str,
    state: DownloadState,
    stage: DownloadStage | None,
) -> None:
    fake.queue = [queue_slot("SABnzbd_nzo_word01", "A.Job", status=word)]
    fake.history = []

    (job,) = await sabnzbd.downloads()

    assert (job.state, job.stage, job.client_state) == (state, stage, word)


@pytest.mark.parametrize(
    ("word", "state", "stage"),
    [
        ("Completed", DownloadState.COMPLETED, None),
        ("Failed", DownloadState.ERROR, None),
        ("Queued", DownloadState.PROCESSING, None),
        ("QuickCheck", DownloadState.PROCESSING, DownloadStage.VERIFYING),
        ("Verifying", DownloadState.PROCESSING, DownloadStage.VERIFYING),
        ("Repairing", DownloadState.PROCESSING, DownloadStage.REPAIRING),
        ("Fetching", DownloadState.PROCESSING, DownloadStage.REPAIRING),
        ("Extracting", DownloadState.PROCESSING, DownloadStage.UNPACKING),
        ("Moving", DownloadState.PROCESSING, DownloadStage.MOVING),
        ("Running", DownloadState.PROCESSING, DownloadStage.SCRIPT),
        ("A word of a later version", DownloadState.PROCESSING, None),
    ],
)
async def test_the_words_of_the_history(
    fake: FakeSabnzbd,
    sabnzbd: Sabnzbd,
    word: str,
    state: DownloadState,
    stage: DownloadStage | None,
) -> None:
    fake.queue = []
    fake.history = [history_slot("SABnzbd_nzo_word01", "A.Job", status=word)]

    (job,) = await sabnzbd.downloads()

    assert (job.state, job.stage, job.client_state) == (state, stage, word)


async def test_a_failed_job_without_a_reason_still_has_an_error(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    fake.queue = []
    fake.history = [history_slot("SABnzbd_nzo_nowhy1", "A.Job", status="Failed")]

    (job,) = await sabnzbd.downloads()

    assert job.error == "SABnzbd reports the download as failed"
    assert job.usenet == UsenetDetails(can_retry=False)


async def test_a_job_on_its_way_to_the_history_shows_up_once(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    fake.history.insert(0, history_slot(MOVIE, "Big.Buck.Bunny", status="Verifying"))

    downloads = await sabnzbd.downloads()
    single = await sabnzbd.get(MOVIE)

    ours = [download for download in downloads if download.download_id == MOVIE]
    assert [download.state for download in ours] == [DownloadState.PROCESSING]
    assert single == ours[0]


async def test_a_job_that_leaves_the_queue_is_left_out(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    fake.queue = [queue_slot("SABnzbd_nzo_gone01", "A.Job", status="Deleted")]
    fake.history = []

    assert await sabnzbd.downloads() == []


async def test_odd_numbers_do_not_break_a_job(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    fake.queue = [
        queue_slot(
            "SABnzbd_nzo_odd001",
            "A.Job",
            mb="n/a",
            mbleft=None,
            timeleft="soon",
            time_added="yesterday",
            labels="none",
            cat=None,
        ),
        queue_slot("SABnzbd_nzo_odd002", "More.Left.Than.There.Is", mb="10", mbleft="25"),
        queue_slot("SABnzbd_nzo_odd003", "Days.Left", timeleft="1:02:03:04", time_added=0),
    ]
    fake.history = [
        history_slot("SABnzbd_nzo_odd004", "A.Job", bytes="many", completed=None, retry="x")
    ]

    odd, more_left, days_left, in_history = await sabnzbd.downloads()

    assert (odd.progress, odd.size_bytes, odd.remaining_bytes, odd.eta) == (0.0, None, None, None)
    assert (odd.added_at, odd.category, odd.usenet) == (None, "", UsenetDetails())
    assert (more_left.progress, more_left.remaining_bytes) == (0.0, 10 * 1024 * 1024)
    assert days_left.eta == timedelta(days=1, hours=2, minutes=3, seconds=4)
    assert days_left.added_at is None
    assert (in_history.size_bytes, in_history.completed_at) == (None, None)


async def test_links_with_credentials_never_leave_the_adapter(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    link = "https://indexer.test/api?t=get&id=4711&apikey=indexer-key-for-this-test"
    fake.queue = [queue_slot("SABnzbd_nzo_link01", link, status="Grabbing", labels=[link])]
    fake.history = [
        history_slot(
            "SABnzbd_nzo_link02",
            link,
            status="Failed",
            fail_message=f"URL Fetching failed; {link} see https://sabnzbd.org/not-complete",
            action_line=f"Trying to fetch NZB from {link}",
        )
    ]

    grabbing, failed = await sabnzbd.downloads()

    assert grabbing.name == failed.name == "https://indexer.test/[...]"
    assert failed.error == (
        "URL Fetching failed; https://indexer.test/[...] see https://sabnzbd.org/not-complete"
    )
    assert "indexer-key-for-this-test" not in f"{grabbing!r} {failed!r}"


# --- downloads of some categories ----------------------------------------------------------


@pytest.mark.parametrize("filters", [True, False])
async def test_downloads_of_categories_leave_out_everything_else(filters: bool) -> None:
    fake = FakeSabnzbd(filters=filters)
    async with build(connection(), transport=fake.transport) as adapter:
        downloads = await adapter.downloads(categories=OURS)

    # The queue in its order, then post-processing, then the newest of the history.
    assert [download.download_id for download in downloads] == [
        MOVIE,
        EPISODE,
        DUPLICATE,
        UNPACKING,
        DONE,
        FAILED,
        OLD_EPISODE,
    ]
    assert fake.calls == [QUEUE, history_call("movies"), history_call("tv")]


async def test_categories_are_compared_like_sabnzbd_writes_them(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    by_name = await sabnzbd.downloads(categories="Movies")
    by_list = await sabnzbd.downloads(categories=[" movies "])

    assert [job.download_id for job in by_name] == [MOVIE, DUPLICATE, DONE, FAILED]
    assert by_name == by_list
    assert fake.calls[1] == history_call("movies")


@pytest.mark.parametrize("name", ["", "*"])
async def test_no_category_can_be_asked_for(fake: FakeSabnzbd, sabnzbd: Sabnzbd, name: str) -> None:
    fake.history.append(history_slot("SABnzbd_nzo_nocat1", "Added.By.Hand.Too", category="*"))

    downloads = await sabnzbd.downloads(categories=[name])

    assert [job.download_id for job in downloads] == [BY_HAND, "SABnzbd_nzo_nocat1"]
    assert {job.category for job in downloads} == {""}
    assert fake.calls == [QUEUE, history_call("*")]


async def test_no_categories_mean_nothing_and_no_call(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    assert await sabnzbd.downloads(categories=[]) == []
    assert await sabnzbd.get(MOVIE, categories=()) is None
    assert fake.calls == []


# --- one download --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("job_id", "state"),
    [
        (MOVIE, DownloadState.DOWNLOADING),
        (EPISODE, DownloadState.QUEUED),
        (UNPACKING, DownloadState.PROCESSING),
        (DONE, DownloadState.COMPLETED),
        (FAILED, DownloadState.ERROR),
    ],
)
@pytest.mark.parametrize("filters", [True, False])
async def test_get_finds_a_job_in_the_queue_or_the_history(
    job_id: str, state: DownloadState, filters: bool
) -> None:
    fake = FakeSabnzbd(filters=filters)
    async with build(connection(), transport=fake.transport) as adapter:
        job = await adapter.get(job_id, categories=OURS)

    assert job is not None
    assert (job.download_id, job.state) == (job_id, state)
    assert fake.calls == [QUEUE | {"nzo_ids": job_id}, history_call(nzo_ids=job_id)]


async def test_get_sees_other_categories_only_when_asked(sabnzbd: Sabnzbd) -> None:
    assert await sabnzbd.get(FOREIGN, categories=OURS) is None
    assert await sabnzbd.get(FOREIGN_DONE, categories=OURS) is None

    foreign = await sabnzbd.get(FOREIGN)
    assert foreign is not None
    assert foreign.category == "audiobooks"


@pytest.mark.parametrize("job_id", ["SABnzbd_nzo_nosuch", "", "  ", f"{MOVIE},{FOREIGN}"])
async def test_get_answers_none_for_what_is_not_there(sabnzbd: Sabnzbd, job_id: str) -> None:
    assert await sabnzbd.get(job_id) is None


# --- changing one download ------------------------------------------------------------------


async def test_pause_and_resume_one_job(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    assert await sabnzbd.pause(EPISODE, categories=OURS) is True
    assert fake.word(EPISODE) == "Paused"

    assert await sabnzbd.resume(EPISODE, categories=["TV"]) is True
    assert fake.word(EPISODE) == "Queued"

    assert fake.changes == [
        {"mode": "queue", "output": "json", "name": "pause", "value": EPISODE},
        {"mode": "queue", "output": "json", "name": "resume", "value": EPISODE},
    ]


@pytest.mark.parametrize("job_id", [UNPACKING, DONE, FAILED])
async def test_a_job_of_the_history_cannot_be_paused(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, job_id: str
) -> None:
    assert await sabnzbd.pause(job_id, categories=OURS) is False
    assert await sabnzbd.resume(job_id, categories=OURS) is False
    assert fake.changes == []


@pytest.mark.parametrize("delete_files", [False, True])
async def test_remove_a_job_of_the_queue(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, delete_files: bool
) -> None:
    assert await sabnzbd.remove(MOVIE, categories=OURS, delete_files=delete_files) is True

    assert not fake.has(MOVIE)
    assert fake.changes == [
        {
            "mode": "queue",
            "output": "json",
            "name": "delete",
            "value": MOVIE,
            "del_files": "1" if delete_files else "0",
        }
    ]


@pytest.mark.parametrize("job_id", [DONE, FAILED, UNPACKING])
async def test_remove_a_job_of_the_history(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, job_id: str
) -> None:
    assert await sabnzbd.remove(job_id, categories=OURS) is True

    assert not fake.has(job_id)
    # No ``archive``: SABnzbd then keeps the job in its archive, as it does by default.
    assert fake.changes == [
        {"mode": "history", "output": "json", "name": "delete", "value": job_id, "del_files": "0"}
    ]


async def test_remove_says_no_when_the_job_is_gone_in_the_meantime(fake: FakeSabnzbd) -> None:
    def gone(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("name") == "delete":
            fake.queue = []
        return fake.handle(request)

    async with answering(gone) as adapter:
        assert await adapter.remove(MOVIE, categories=OURS) is False
        assert await adapter.pause(EPISODE, categories=OURS) is False


async def test_retry_gives_the_failed_job_a_new_id(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    new_id = await sabnzbd.retry(FAILED, categories=OURS)

    assert new_id == "SABnzbd_nzo_retry1"
    assert fake.changes == [{"mode": "retry", "output": "json", "value": FAILED}]
    again = await sabnzbd.get(new_id, categories=OURS)
    assert again is not None
    assert (again.state, again.name) == (
        DownloadState.QUEUED,
        "Cosmos.Laundromat.2015.1080p.WEB.x264-DEMO",
    )
    assert await sabnzbd.get(FAILED) is None


@pytest.mark.parametrize("job_id", [DONE, UNPACKING, MOVIE, "SABnzbd_nzo_nosuch"])
async def test_only_a_failed_job_is_retried(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, job_id: str
) -> None:
    assert await sabnzbd.retry(job_id, categories=OURS) is None
    assert fake.changes == []


async def test_retry_reports_a_job_sabnzbd_cannot_try_again(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    fake.job(FAILED)["retry"] = 0

    with pytest.raises(IntegrationResponseError, match="Usenet: the job cannot be tried again"):
        await sabnzbd.retry(FAILED, categories=OURS)


@pytest.mark.parametrize(
    "answer",
    [
        {"status": True, "nzo_id": "SABnzbd_nzo_again1"},
        {"status": {"nzo_id": "SABnzbd_nzo_again1"}},
        {"nzo_id": "SABnzbd_nzo_again1"},
    ],
)
async def test_retry_reads_the_new_id_wherever_the_version_puts_it(
    fake: FakeSabnzbd, answer: dict[str, Any]
) -> None:
    def retried(request: httpx.Request) -> httpx.Response:
        if request.url.params["mode"] == "retry":
            return httpx.Response(200, json=answer)
        return fake.handle(request)

    async with answering(retried) as adapter:
        assert await adapter.retry(FAILED, categories=OURS) == "SABnzbd_nzo_again1"


# --- nothing outside the categories ----------------------------------------------------------


@pytest.mark.parametrize("job_id", [FOREIGN, BY_HAND, FOREIGN_DONE])
async def test_changing_calls_leave_other_categories_alone(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, job_id: str
) -> None:
    before = (list(fake.queue), list(fake.history))

    assert await sabnzbd.pause(job_id, categories=OURS) is False
    assert await sabnzbd.resume(job_id, categories=OURS) is False
    assert await sabnzbd.remove(job_id, categories=OURS, delete_files=True) is False
    assert await sabnzbd.retry(job_id, categories=OURS) is None

    assert fake.changes == []
    assert (fake.queue, fake.history) == before


@pytest.mark.parametrize(
    "job_id",
    ["all", "ALL", "failed", "Completed", f"{MOVIE},{FOREIGN}", "", " ", "a b", "x" * 101, "ä"],
)
async def test_changing_calls_refuse_what_is_not_one_job_id(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, job_id: str
) -> None:
    for call in (sabnzbd.pause, sabnzbd.resume, sabnzbd.remove, sabnzbd.retry):
        with pytest.raises(InvalidDownloadIdError, match="not a SABnzbd job id"):
            await call(job_id, categories=OURS)

    assert fake.calls == [], "nothing was sent"


@pytest.mark.parametrize(
    "categories", [[], [""], ["  "], ["*"], ["Default"], ["none"], ["*", ""], ""]
)
async def test_changing_calls_need_a_category(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, categories: list[str] | str
) -> None:
    for call in (sabnzbd.pause, sabnzbd.resume, sabnzbd.remove, sabnzbd.retry):
        with pytest.raises(ValueError, match="a category is required"):
            await call(MOVIE, categories=categories)
    for switch in (sabnzbd.pause_all, sabnzbd.resume_all):
        with pytest.raises(ValueError, match="a category is required"):
            await switch(categories=categories)

    assert fake.calls == []


# --- changing many ---------------------------------------------------------------------------


async def test_pause_all_stops_what_runs_in_the_categories(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    assert await sabnzbd.pause_all(categories=OURS) == 2

    # Named one by one, never with the word "all". The duplicate was paused already.
    assert fake.changes == [
        {"mode": "queue", "output": "json", "name": "pause", "value": f"{MOVIE},{EPISODE}"}
    ]
    assert [slot["status"] for slot in fake.queue] == [
        "Paused",
        "Paused",
        "Paused",
        "Queued",
        "Propagating",
    ]


async def test_resume_all_starts_what_is_paused_in_the_categories(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    fake.job(FOREIGN)["status"] = "Paused"

    assert await sabnzbd.resume_all(categories=OURS) == 1

    assert fake.changes == [
        {"mode": "queue", "output": "json", "name": "resume", "value": DUPLICATE}
    ]
    assert fake.word(FOREIGN) == "Paused"


async def test_nothing_to_switch_sends_nothing(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    assert await sabnzbd.pause_all(categories=["radarr"]) == 0
    assert await sabnzbd.resume_all(categories=["tv"]) == 0
    assert fake.changes == []


async def test_many_jobs_are_switched_in_several_calls(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    count = 2 * IDS_PER_CALL + 20
    fake.queue = [queue_slot(f"SABnzbd_nzo_{number:06d}", "A.Job") for number in range(count)]

    assert await sabnzbd.pause_all(categories=["movies"]) == count

    assert [len(change["value"].split(",")) for change in fake.changes] == [
        IDS_PER_CALL,
        IDS_PER_CALL,
        20,
    ]


async def test_a_job_with_an_id_the_api_would_misread_is_never_named(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd
) -> None:
    fake.queue = [queue_slot("all", "A.Job"), queue_slot("SABnzbd_nzo_fine01", "Another.Job")]

    assert await sabnzbd.pause_all(categories=["movies"]) == 1

    assert [change["value"] for change in fake.changes] == ["SABnzbd_nzo_fine01"]


async def test_the_whole_client_is_paused_and_resumed(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    await sabnzbd.pause_queue()
    assert (await sabnzbd.overview()).paused is True

    await sabnzbd.resume_queue()
    assert (await sabnzbd.overview()).paused is False

    assert fake.changes == [
        {"mode": "pause", "output": "json"},
        {"mode": "resume", "output": "json"},
    ]


# --- the client as a whole -------------------------------------------------------------------


async def test_overview(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    overview = await sabnzbd.overview()

    assert overview == ClientOverview(
        download_speed=1_327_124,
        upload_speed=None,
        paused=False,
        pause_ends_in=None,
        free_space_bytes=173_044_232_356,  # the smaller of the two folders
        total_space_bytes=499_515_433_943,  # and the size of its disk
        connection=ConnectionState.CONNECTED,
    )
    assert fake.calls == [
        {"mode": "queue", "output": "json", "limit": "1"},
        {"mode": "fullstatus", "output": "json", "skip_dashboard": "1"},
    ]


@pytest.mark.parametrize(
    ("header", "paused", "rest"),
    [
        ({"paused": True, "pause_int": "0"}, True, None),
        ({"paused": True, "pause_int": "4:30"}, True, timedelta(minutes=4, seconds=30)),
        ({"paused": True, "pause_int": "-0:02"}, True, None),
        ({"paused": False, "paused_all": True}, True, None),
        ({"paused": False, "pause_int": "4:30"}, False, None),
        ({"paused": "nonsense", "pause_int": None}, False, None),
    ],
)
async def test_overview_of_a_paused_client(
    header: dict[str, Any], paused: bool, rest: timedelta | None
) -> None:
    fake = FakeSabnzbd(header=header)
    async with build(connection(), transport=fake.transport) as adapter:
        overview = await adapter.overview()

    assert (overview.paused, overview.pause_ends_in) == (paused, rest)


async def test_overview_survives_a_header_without_numbers() -> None:
    fake = FakeSabnzbd(header={"kbpersec": "", "diskspace1": None, "diskspace2": "n/a"})
    async with build(connection(), transport=fake.transport) as adapter:
        overview = await adapter.overview()

    assert (overview.download_speed, overview.free_space_bytes) == (0, None)


@pytest.mark.parametrize(
    ("servers", "connection_state"),
    [
        ([{"serveractive": True, "servererror": ""}], ConnectionState.CONNECTED),
        (
            [
                {"serveractive": True, "servererror": "Cannot connect to server"},
                {"serveractive": True, "servererror": ""},
            ],
            ConnectionState.CONNECTED,
        ),
        (
            [
                {"serveractive": True, "servererror": "Cannot connect to server"},
                {"serveractive": False, "servererror": ""},
            ],
            ConnectionState.DISCONNECTED,
        ),
        ([{"serveractive": False, "servererror": ""}], ConnectionState.UNKNOWN),
        ("no list", ConnectionState.UNKNOWN),
    ],
)
async def test_the_connection_is_what_the_news_servers_say(
    fake: FakeSabnzbd, sabnzbd: Sabnzbd, servers: Any, connection_state: ConnectionState
) -> None:
    fake.servers = servers

    assert (await sabnzbd.overview()).connection is connection_state


# --- errors --------------------------------------------------------------------------------


def _calls(adapter: Sabnzbd) -> list[Callable[[], Any]]:
    """Every call of the interface but ``status``."""
    return [
        adapter.downloads,
        lambda: adapter.downloads(categories=OURS),
        lambda: adapter.get(MOVIE),
        adapter.overview,
        lambda: adapter.pause(MOVIE, categories=OURS),
        lambda: adapter.resume(MOVIE, categories=OURS),
        lambda: adapter.remove(MOVIE, categories=OURS),
        lambda: adapter.retry(FAILED, categories=OURS),
        lambda: adapter.pause_all(categories=OURS),
        lambda: adapter.resume_all(categories=OURS),
        adapter.pause_queue,
        adapter.resume_queue,
    ]


@pytest.mark.parametrize("old_refusal", [False, True])
async def test_a_wrong_key_raises_everywhere_and_stays_secret(old_refusal: bool) -> None:
    key = "wrong-key-only-this-test-knows"
    fake = FakeSabnzbd(old_refusal=old_refusal)
    async with build(connection(api_key=SecretStr(key)), transport=fake.transport) as adapter:
        for call in _calls(adapter):
            with pytest.raises(IntegrationAuthError) as caught:
                await call()
            assert str(caught.value).startswith("Usenet: access denied (")
            assert key not in f"{caught.value} {caught.value!r} {caught.value.__cause__!r}"

    assert redact(f"GET /api?mode=queue&apikey={key}") == "GET /api?mode=queue&apikey=***"


@pytest.mark.parametrize(
    ("answer", "error", "message"),
    [
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("refused", request=request)),
            IntegrationUnavailableError,
            "Usenet: not reachable",
        ),
        (
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request)),
            IntegrationUnavailableError,
            "Usenet: request timed out",
        ),
        (
            lambda _: httpx.Response(503),
            IntegrationUnavailableError,
            "Usenet: server error (HTTP 503)",
        ),
        (
            lambda _: httpx.Response(200, text="<html>login</html>"),
            IntegrationResponseError,
            "Usenet: response is not valid JSON",
        ),
        (
            lambda _: httpx.Response(200, json={"status": False, "error": "not implemented"}),
            IntegrationResponseError,
            "Usenet: request refused (not implemented)",
        ),
    ],
)
async def test_a_failing_service_raises_everywhere(
    answer: Callable[[httpx.Request], httpx.Response],
    error: type[IntegrationError],
    message: str,
) -> None:
    async with answering(answer) as adapter:
        for call in _calls(adapter):
            with pytest.raises(error) as caught:
                await call()
            assert str(caught.value) == message
            assert API_KEY not in f"{caught.value!r} {caught.value.__cause__!r}"


@pytest.mark.parametrize(
    ("mode", "answer", "what"),
    [
        ("queue", {"queue": []}, "queue"),
        ("queue", {"slots": []}, "queue"),
        ("queue", {"queue": {"slots": {"nzo_id": "x"}}}, "queue"),
        ("queue", {"queue": {"slots": [{"filename": "no id"}, "text"]}}, "queue"),
        ("history", {"history": None}, "history"),
        ("history", {"history": {"slots": "none"}}, "history"),
        ("history", {"history": {"slots": [{"name": "no id"}]}}, "history"),
        ("history", ["history"], "history"),
    ],
)
async def test_an_answer_in_an_unknown_shape_raises(
    fake: FakeSabnzbd, mode: str, answer: Any, what: str
) -> None:
    def odd(request: httpx.Request) -> httpx.Response:
        if request.url.params["mode"] == mode:
            return httpx.Response(200, json=answer)
        return fake.handle(request)

    async with answering(odd) as adapter:
        with pytest.raises(IntegrationResponseError, match=f"Usenet: unexpected {what}"):
            await adapter.downloads()


async def test_one_odd_job_does_not_hide_the_others(fake: FakeSabnzbd, sabnzbd: Sabnzbd) -> None:
    fake.queue = [{"filename": "no id"}, queue_slot(MOVIE, "Big.Buck.Bunny"), {"nzo_id": ""}]
    fake.history = [history_slot(DONE, "Tears.of.Steel"), {"nzo_id": None, "name": "no id"}]

    downloads = await sabnzbd.downloads()

    assert [job.download_id for job in downloads] == [MOVIE, DONE]


async def test_empty_lists_are_fine(fake: FakeSabnzbd) -> None:
    def empty(request: httpx.Request) -> httpx.Response:
        mode = request.url.params["mode"]
        return httpx.Response(200, json={mode: {"noofslots": 0}})

    async with answering(empty) as adapter:
        assert await adapter.downloads() == []
        assert await adapter.get(MOVIE) is None
        assert await adapter.pause_all(categories=OURS) == 0


async def test_a_refusal_in_the_words_of_sabnzbd_is_never_passed_on() -> None:
    def refuses(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": False, "error": "API Key Incorrect: abc123"})

    async with answering(refuses) as adapter:
        with pytest.raises(IntegrationAuthError) as caught:
            await adapter.downloads()

    assert str(caught.value) == "Usenet: access denied (API key incorrect)"


async def test_the_adapter_keeps_its_key_out_of_logs_when_built_directly() -> None:
    key = "key-of-an-adapter-built-directly"
    adapter = Sabnzbd(connection(api_key=SecretStr(key)))
    await adapter.aclose()

    assert redact(f"apikey={key}") == "apikey=***"
    assert key not in repr(adapter.config)
