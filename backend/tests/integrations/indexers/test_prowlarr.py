"""The Prowlarr adapter against a stand-in for Prowlarr's API."""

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
from filmarr.integrations.indexers import prowlarr as module
from filmarr.integrations.indexers.base import (
    ApplicationInfo,
    ApplicationSyncLevel,
    HealthLevel,
    HealthMessage,
    IndexerFailureKind,
    IndexerInfo,
    IndexerManager,
    IndexerPrivacy,
    IndexerProtocol,
    IndexerStats,
    IndexerTestResult,
)
from filmarr.integrations.indexers.prowlarr import Prowlarr, build, failure_reasons
from filmarr.integrations.registry import adapter_available, build_adapter
from filmarr.logging import redact
from tests.integrations.indexers.fake_prowlarr import (
    API_KEY,
    PROWLARR_URL,
    FakeProwlarr,
    failure,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
WIKI = "https://wiki.servarr.com/prowlarr/system"


def connection(**values: Any) -> ConnectionConfig:
    defaults: dict[str, Any] = {
        "id": 9,
        "kind": ServiceKind.PROWLARR,
        "name": "Indexers",
        "base_url": PROWLARR_URL,
        "api_key": SecretStr(API_KEY),
    }
    return ConnectionConfig(**{**defaults, **values})


@pytest.fixture(autouse=True)
def now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_now", lambda: NOW)


@pytest.fixture
def fake() -> FakeProwlarr:
    return FakeProwlarr()


@pytest.fixture
async def prowlarr(fake: FakeProwlarr) -> AsyncIterator[Prowlarr]:
    async with build(connection(), transport=fake.transport) as adapter:
        yield adapter


def answering(answer: Callable[[httpx.Request], httpx.Response]) -> Prowlarr:
    return build(connection(), transport=httpx.MockTransport(answer))


# --- the contract --------------------------------------------------------------------------


async def test_the_registry_builds_the_adapter(fake: FakeProwlarr) -> None:
    assert adapter_available(ServiceKind.PROWLARR)

    async with build_adapter(connection(), transport=fake.transport) as adapter:
        assert isinstance(adapter, Prowlarr)
        assert isinstance(adapter, IndexerManager)
        assert adapter.kind is ServiceKind.PROWLARR
        status = await adapter.status()

    assert status.model_dump() == {
        "ok": True,
        "version": "2.3.0.5236",
        "instance_name": "Prowlarr",
        "message": "",
        "auth_failed": False,
    }


async def test_the_key_travels_in_a_header_and_never_in_the_address(
    fake: FakeProwlarr,
) -> None:
    async with build(
        connection(base_url=f"{PROWLARR_URL}/prowlarr/"), transport=fake.transport
    ) as adapter:
        await adapter.status()
        await adapter.indexers()

    assert [call.request.url.path for call in fake.calls][:2] == [
        "/prowlarr/api/v1/system/status",
        "/prowlarr/api/v1/indexer",
    ]
    assert all(API_KEY not in str(call.request.url) for call in fake.calls)
    assert {call.request.headers["x-api-key"] for call in fake.calls} == {API_KEY}


# --- status --------------------------------------------------------------------------------


async def test_status_reports_problems_instead_of_raising() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    def lidarr(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"appName": "Lidarr", "version": "2.9.6"})

    def nothing_known(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["not", "prowlarr"])

    def a_login_page(_: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/login"})

    def a_web_page(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>router</html>")

    messages = []
    for answer in (down, lidarr, nothing_known, a_login_page, a_web_page):
        async with answering(answer) as adapter:
            status = await adapter.status()
        assert status.ok is False
        messages.append(status.message)

    assert messages == [
        "Indexers: not reachable",
        "Indexers: the address answers, but it is not Prowlarr (it is Lidarr)",
        "Indexers: the address answers, but it is not Prowlarr",
        "Indexers: the address redirects (HTTP 302), check the address and the URL base",
        "Indexers: response is not valid JSON",
    ]


async def test_status_with_a_wrong_key_keeps_the_key_secret(fake: FakeProwlarr) -> None:
    key = "wrong-key-only-this-test-knows"
    async with build(connection(api_key=SecretStr(key)), transport=fake.transport) as adapter:
        status = await adapter.status()
        with pytest.raises(IntegrationAuthError) as caught:
            await adapter.indexers()

    assert (status.ok, status.message) == (False, "Indexers: access denied (HTTP 401)")
    assert key not in f"{status!r} {caught.value!r}"
    assert redact(f"X-Api-Key: {key}") == "X-Api-Key: ***"


# --- health --------------------------------------------------------------------------------


async def test_health(prowlarr: Prowlarr) -> None:
    assert await prowlarr.health() == [
        HealthMessage(
            source="IndexerStatusCheck",
            level=HealthLevel.WARNING,
            message="Indexers unavailable due to failures: Movie Tracker, Movie Tracker VIP",
            wiki_url=f"{WIKI}#indexers-are-unavailable-due-to-failures",
        ),
        HealthMessage(
            source="ApplicationStatusCheck",
            level=HealthLevel.WARNING,
            message="Applications unavailable due to failures: Sonarr",
            wiki_url=f"{WIKI}#applications-are-unavailable-due-to-failures",
        ),
        HealthMessage(
            source="UpdateCheck", level=HealthLevel.NOTICE, message="A new update is available"
        ),
    ]


async def test_nothing_to_report_is_an_empty_list(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    fake.answers["health"] = []

    assert await prowlarr.health() == []


# --- indexers ------------------------------------------------------------------------------


async def test_indexers(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    usenet, tracker, vip, public, series = await prowlarr.indexers()

    assert usenet == IndexerInfo(
        id=1,
        name="Usenet Indexer",
        protocol=IndexerProtocol.USENET,
        privacy=IndexerPrivacy.PRIVATE,
        enabled=True,
        priority=25,
        definition="Newznab",
        added_at=datetime(2026, 11, 1, 10, 0, tzinfo=UTC),
    )
    assert not usenet.blocked
    assert (public.enabled, public.privacy, public.priority) == (False, IndexerPrivacy.PUBLIC, 40)
    assert (series.privacy, series.added_at) == (IndexerPrivacy.SEMI_PRIVATE, None)
    assert fake.paths() == ["indexer", "indexerstatus", "log"]
    assert fake.calls[-1].params == {
        "page": "1",
        "pageSize": "100",
        "sortKey": "time",
        "sortDirection": "descending",
        "level": "warn",
    }
    assert {indexer.protocol for indexer in (tracker, vip)} == {IndexerProtocol.TORRENT}


async def test_a_blocked_indexer_says_until_when_and_why(prowlarr: Prowlarr) -> None:
    _, tracker, vip, *_ = await prowlarr.indexers()

    assert tracker.blocked
    assert tracker.model_dump(
        include={
            "disabled_till",
            "first_failure_at",
            "last_failure_at",
            "failure_kind",
            "failure_message",
        }
    ) == {
        "disabled_till": datetime(2026, 12, 10, 15, 0, tzinfo=UTC),
        "first_failure_at": datetime(2026, 12, 10, 8, 0, tzinfo=UTC),
        "last_failure_at": datetime(2026, 12, 10, 11, 40, tzinfo=UTC),
        # The newest entry about it, not the one about "Movie Tracker VIP" above it.
        "failure_kind": IndexerFailureKind.AUTH,
        "failure_message": "Invalid Credentials for Movie Tracker [https://movietracker.example]: "
        "[401 Unauthorized] - passkey invalid",
    }
    assert (vip.failure_kind, vip.failure_message) == (
        IndexerFailureKind.RATE_LIMIT,
        # The detail of the error adds nothing new here.
        "Request Limit reached for Movie Tracker VIP. Disabled for 01:00:00",
    )
    assert vip.disabled_till == datetime(2026, 12, 10, 13, 0, tzinfo=UTC)
    assert "passkey-in-the-log" not in repr(tracker)


async def test_a_block_that_is_over_is_no_block(prowlarr: Prowlarr) -> None:
    series = (await prowlarr.indexers())[4]

    assert not series.blocked
    assert series.disabled_till is None
    assert series.last_failure_at == datetime(2026, 12, 10, 8, 59, tzinfo=UTC)
    assert (series.failure_kind, series.failure_message) == (None, None)


async def test_the_log_is_read_only_when_an_indexer_is_blocked(
    fake: FakeProwlarr, prowlarr: Prowlarr
) -> None:
    fake.answers["indexerstatus"] = []
    for entry in fake.answers["indexer"]:
        entry.pop("status", None)

    indexers = await prowlarr.indexers()

    assert not any(indexer.blocked for indexer in indexers)
    assert fake.paths() == ["indexer", "indexerstatus"]


@pytest.mark.parametrize(
    "log",
    [
        httpx.Response(500),
        httpx.Response(403),
        httpx.Response(200, text="not json"),
        {"records": "none"},
        ["records"],
    ],
)
async def test_a_log_that_cannot_be_read_leaves_out_the_reasons(
    fake: FakeProwlarr, prowlarr: Prowlarr, log: Any
) -> None:
    fake.answers["log"] = log

    tracker = (await prowlarr.indexers())[1]

    assert tracker.blocked
    assert (tracker.failure_kind, tracker.failure_message) == (None, None)


async def test_without_the_status_list_the_status_in_the_indexer_list_counts(
    fake: FakeProwlarr, prowlarr: Prowlarr
) -> None:
    fake.answers["indexerstatus"] = httpx.Response(404)

    blocked = [indexer.name for indexer in await prowlarr.indexers() if indexer.blocked]

    assert blocked == ["Movie Tracker"]


@pytest.mark.parametrize(
    ("record", "kind"),
    [
        ({"message": "Invalid Credentials for X"}, IndexerFailureKind.AUTH),
        (
            {"message": "X failed", "exceptionType": "IndexerAuthException"},
            IndexerFailureKind.AUTH,
        ),
        (
            {"message": "Request Limit reached for X. Disabled for 1h"},
            IndexerFailureKind.RATE_LIMIT,
        ),
        ({"message": "X: HTTP 429 Too Many Requests"}, IndexerFailureKind.RATE_LIMIT),
        ({"message": "Cloudflare protection detected for X"}, IndexerFailureKind.PROTECTION),
        ({"message": "X server is currently unavailable."}, IndexerFailureKind.UNREACHABLE),
        (
            {"message": "Unable to connect to X at [https://x.example]"},
            IndexerFailureKind.UNREACHABLE,
        ),
        (
            {"message": "X https://x.example/api The operation has timed out."},
            IndexerFailureKind.UNREACHABLE,
        ),
        ({"message": "X returned something odd"}, IndexerFailureKind.OTHER),
    ],
)
def test_the_kinds_of_failure(record: dict[str, str], kind: IndexerFailureKind) -> None:
    (indexer,) = [IndexerInfo(id=1, name="X", protocol=IndexerProtocol.TORRENT, enabled=True)]

    assert failure_reasons([record], [indexer])[1][0] is kind


def test_names_are_matched_as_a_whole() -> None:
    indexers = [
        IndexerInfo(id=1, name="Demo", protocol=IndexerProtocol.TORRENT, enabled=True),
        IndexerInfo(id=2, name="Demo VIP", protocol=IndexerProtocol.TORRENT, enabled=True),
        IndexerInfo(id=3, name="Tracker-2", protocol=IndexerProtocol.TORRENT, enabled=True),
    ]
    records = [
        {"message": "Invalid Credentials for DEMOS [https://demos.example]"},
        {"message": "Invalid Credentials for Tracker-22"},
        {"message": "Request Limit reached for Demo VIP. Disabled for 01:00:00"},
        {"message": "Invalid Credentials for Demo [https://demo.example]"},
        {"message": "Invalid Credentials for Demo, again"},
        "not a record",
    ]

    reasons = failure_reasons(records, indexers)

    assert reasons == {
        2: (
            IndexerFailureKind.RATE_LIMIT,
            "Request Limit reached for Demo VIP. Disabled for 01:00:00",
        ),
        1: (IndexerFailureKind.AUTH, "Invalid Credentials for Demo [https://demo.example]"),
    }


async def test_odd_entries_do_not_break_the_list(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    fake.answers["indexer"] = [
        {"name": "no id"},
        {"id": 6, "protocol": "carrier pigeon", "privacy": "secret", "priority": "high"},
        "text",
    ]
    fake.answers["indexerstatus"] = [{"indexerId": 6, "disabledTill": "soon"}, {"id": 1}]

    (odd,) = await prowlarr.indexers()

    assert odd == IndexerInfo(
        id=6, name="Indexer 6", protocol=IndexerProtocol.UNKNOWN, privacy=None, enabled=True
    )


# --- statistics ----------------------------------------------------------------------------


async def test_stats(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    usenet, tracker = await prowlarr.stats()

    assert usenet == IndexerStats(
        indexer_id=1,
        indexer_name="Usenet Indexer",
        queries=120,
        failed_queries=2,
        rss_queries=288,
        failed_rss_queries=1,
        auth_queries=0,
        failed_auth_queries=0,
        grabs=14,
        failed_grabs=0,
        average_response_time=timedelta(milliseconds=412),
        average_grab_response_time=timedelta(milliseconds=950),
    )
    assert (tracker.failed_auth_queries, tracker.average_grab_response_time) == (4, None)
    assert fake.calls[-1].params == {}


async def test_stats_of_a_time(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    await prowlarr.stats(
        since=datetime(2026, 12, 3, 13, 0, tzinfo=UTC) + timedelta(hours=0),
        until=datetime(2026, 12, 10, 14, 30, tzinfo=UTC).astimezone(),
    )
    await prowlarr.stats(since=datetime(2026, 12, 1))

    assert [call.params for call in fake.calls] == [
        {"startDate": "2026-12-03T13:00:00Z", "endDate": "2026-12-10T14:30:00Z"},
        {"startDate": "2026-12-01T00:00:00Z"},
    ]


@pytest.mark.parametrize("answer", [[], {"indexers": None}, {"indexers": [{"indexerName": "x"}]}])
async def test_stats_in_an_unknown_shape_raise(
    fake: FakeProwlarr, prowlarr: Prowlarr, answer: Any
) -> None:
    fake.answers["indexerstats"] = answer

    with pytest.raises(
        IntegrationResponseError, match=r"Indexers: unexpected answer \(indexer stats\)"
    ):
        await prowlarr.stats()


# --- tests of indexers ---------------------------------------------------------------------


async def test_a_test_that_passes(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    result = await prowlarr.test_indexer(2)

    assert result == IndexerTestResult(indexer_id=2, ok=True)
    get, post = fake.calls
    assert (get.method, get.path, post.method, post.path) == (
        "GET",
        "indexer/2",
        "POST",
        "indexer/test",
    )
    # The indexer goes back as Prowlarr gave it, masked secrets included.
    assert post.body == fake.answers["indexer"][1]
    assert post.request.extensions["timeout"]["read"] == 120.0


async def test_a_test_that_finds_errors(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    fake.failures[2] = [
        failure(
            "Unable to connect to indexer, check the log above the ValidationFailure for more "
            "details. https://movietracker.example/api?passkey=passkey-of-the-test"
        ),
        failure("Search capabilities are limited", warning=True),
    ]

    result = await prowlarr.test_indexer(2)

    assert result == IndexerTestResult(
        indexer_id=2,
        ok=False,
        messages=(
            "Unable to connect to indexer, check the log above the ValidationFailure for more "
            "details. https://movietracker.example",
            "Search capabilities are limited",
        ),
    )


async def test_a_test_with_warnings_only_passes(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    fake.failures[1] = [failure("Search capabilities are limited", warning=True)]

    result = await prowlarr.test_indexer(1)

    assert result == IndexerTestResult(
        indexer_id=1, ok=True, messages=("Search capabilities are limited",)
    )


@pytest.mark.parametrize(
    "answer", [httpx.Response(400, text="no json"), httpx.Response(400, json=["text"])]
)
async def test_a_failed_test_without_reasons(fake: FakeProwlarr, answer: httpx.Response) -> None:
    def refuses(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return answer
        return fake.handle(request)

    async with answering(refuses) as adapter:
        result = await adapter.test_indexer(2)

    assert result == IndexerTestResult(
        indexer_id=2,
        ok=False,
        messages=("Prowlarr reports the test as failed without saying why",),
    )


async def test_a_test_of_an_indexer_that_is_not_there(
    fake: FakeProwlarr, prowlarr: Prowlarr
) -> None:
    assert await prowlarr.test_indexer(77) is None
    assert fake.paths() == ["indexer/77"]


async def test_testing_all_indexers(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    assert await prowlarr.test_all_indexers() == [
        IndexerTestResult(indexer_id=indexer_id, ok=True) for indexer_id in (1, 2, 3, 5)
    ]

    fake.failures[2] = [failure("Invalid passkey"), failure("Odd", warning=True)]
    fake.failures[5] = [failure("Limited", warning=True)]
    results = await prowlarr.test_all_indexers()

    assert results == [
        IndexerTestResult(indexer_id=1, ok=True),
        IndexerTestResult(indexer_id=2, ok=False, messages=("Invalid passkey",)),
        IndexerTestResult(indexer_id=3, ok=True),
        IndexerTestResult(indexer_id=5, ok=True),
    ]
    post = fake.calls[-1]
    assert (post.method, post.path, post.body) == ("POST", "indexer/testall", None)
    assert post.request.extensions["timeout"]["read"] == 600.0


async def test_testing_all_with_an_unreadable_refusal_raises(fake: FakeProwlarr) -> None:
    def refuses(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"message": "nope"})

    async with answering(refuses) as adapter:
        with pytest.raises(
            IntegrationResponseError, match=r"Indexers: the test failed \(HTTP 400\)"
        ):
            await adapter.test_all_indexers()


# --- applications --------------------------------------------------------------------------


async def test_applications(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    assert await prowlarr.applications() == [
        ApplicationInfo(
            id=1,
            name="Radarr",
            implementation="Radarr",
            sync_level=ApplicationSyncLevel.FULL_SYNC,
            base_url="http://radarr:7878",
        ),
        ApplicationInfo(
            id=2,
            name="Sonarr",
            implementation="Sonarr",
            sync_level=ApplicationSyncLevel.ADD_ONLY,
            base_url="http://sonarr:8989/",
            unavailable=True,
        ),
        ApplicationInfo(
            id=3,
            name="Lidarr",
            implementation="Lidarr",
            sync_level=ApplicationSyncLevel.DISABLED,
            # Without the user name and password in the address.
            base_url="http://lidarr:8686/lidarr",
        ),
    ]
    assert fake.paths() == ["applications", "health"]


async def test_when_no_application_is_reached(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    fake.answers["health"] = [
        {
            "source": "ApplicationLongTermStatusCheck",
            "type": "error",
            "message": "All applications are unavailable due to failures for more than 6 hours",
        }
    ]

    unavailable = [app.name for app in await prowlarr.applications() if app.unavailable]

    assert unavailable == ["Radarr", "Sonarr"], "an application that does not sync is not missed"


async def test_no_applications_need_no_health_check(fake: FakeProwlarr, prowlarr: Prowlarr) -> None:
    fake.answers["applications"] = []

    assert await prowlarr.applications() == []
    assert fake.paths() == ["applications"]


# --- errors --------------------------------------------------------------------------------


def _calls(adapter: Prowlarr) -> list[Callable[[], Any]]:
    """Every call of the interface but ``status``."""
    return [
        adapter.health,
        adapter.indexers,
        adapter.stats,
        lambda: adapter.test_indexer(1),
        adapter.test_all_indexers,
        adapter.applications,
    ]


@pytest.mark.parametrize(
    ("answer", "error", "message"),
    [
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("refused", request=request)),
            IntegrationUnavailableError,
            "Indexers: not reachable",
        ),
        (
            lambda _: httpx.Response(503),
            IntegrationUnavailableError,
            "Indexers: server error (HTTP 503)",
        ),
        (lambda _: httpx.Response(401), IntegrationAuthError, "Indexers: access denied (HTTP 401)"),
        (
            lambda _: httpx.Response(307, headers={"location": "/login"}),
            IntegrationResponseError,
            "Indexers: the address redirects (HTTP 307), check the address and the URL base",
        ),
        (
            lambda _: httpx.Response(200, text="<html></html>"),
            IntegrationResponseError,
            "Indexers: response is not valid JSON",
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
    ("path", "answer", "what"),
    [
        ("health", {"health": []}, "health"),
        ("indexer", {"indexers": []}, "indexer list"),
        ("indexer", [{"name": "no id"}], "indexer list"),
        ("applications", None, "applications"),
        ("applications", [{"name": "no id"}], "applications"),
    ],
)
async def test_an_answer_in_an_unknown_shape_raises(
    fake: FakeProwlarr, prowlarr: Prowlarr, path: str, answer: Any, what: str
) -> None:
    fake.answers[path] = answer if answer is not None else {"x": 1}

    call = {"health": prowlarr.health, "indexer": prowlarr.indexers}.get(
        path, prowlarr.applications
    )
    with pytest.raises(IntegrationResponseError, match=rf"Indexers: unexpected answer \({what}\)"):
        await call()


async def test_secrets_of_the_log_never_leave_the_adapter(
    fake: FakeProwlarr, prowlarr: Prowlarr
) -> None:
    fake.answers["health"].append(
        {
            "source": "IndexerSearchCheck",
            "type": "warning",
            "message": "Check https://usenet.example/api?apikey=key-in-the-health-check now",
        }
    )

    everything = repr([await prowlarr.indexers(), await prowlarr.health()])

    assert "passkey-in-the-log" not in everything
    assert "key-in-the-health-check" not in everything
    assert "Check https://usenet.example now" in everything
