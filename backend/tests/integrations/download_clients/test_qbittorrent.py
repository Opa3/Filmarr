"""The qBittorrent adapter against a stand-in for qBittorrent's WebAPI."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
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
from filmarr.integrations.download_clients import qbittorrent as module
from filmarr.integrations.download_clients.base import (
    ClientOverview,
    ConnectionState,
    DownloadClient,
    DownloadProtocol,
    DownloadStage,
    DownloadState,
    InvalidDownloadIdError,
    UsenetClient,
)
from filmarr.integrations.download_clients.qbittorrent import (
    LOGIN_COOLDOWN,
    QBittorrent,
    build,
    forget_refusals,
)
from filmarr.integrations.registry import adapter_available, build_adapter
from filmarr.logging import redact
from tests.integrations.download_clients.fake_qbittorrent import (
    API_KEY,
    PASSWORD,
    QBITTORRENT_URL,
    USERNAME,
    FakeQBittorrent,
    torrent,
)

OURS = ("radarr", "sonarr")
"""The categories of Radarr and Sonarr. Everything else in the client belongs to others."""

# The torrents of the fixtures, newest first.
MOVIE = "1" * 40  # radarr, downloading
BY_HAND = "7" * 40  # no category, queued
STALLED = "2" * 40  # sonarr, stalled
SEEDING = "3" * 40  # radarr, complete and seeding
STOPPED = "5" * 40  # radarr, stopped half way
DONE = "4" * 40  # sonarr, complete and stopped
FOREIGN = "6" * 40  # audiobooks, seeding

KEY: dict[str, Any] = {"api_key": SecretStr(API_KEY)}
LOGIN: dict[str, Any] = {"username": USERNAME, "password": SecretStr(PASSWORD)}


def connection(**values: Any) -> ConnectionConfig:
    defaults: dict[str, Any] = {
        "id": 8,
        "kind": ServiceKind.QBITTORRENT,
        "name": "Torrents",
        "base_url": QBITTORRENT_URL,
    }
    return ConnectionConfig(**{**defaults, **values})


@pytest.fixture(autouse=True)
def no_remembered_refusals() -> Iterator[None]:
    forget_refusals()
    yield
    forget_refusals()


@pytest.fixture
def fake() -> FakeQBittorrent:
    return FakeQBittorrent()


@pytest.fixture
async def qbittorrent(fake: FakeQBittorrent) -> AsyncIterator[QBittorrent]:
    """Logged in with user name and password, as most installations are."""
    async with build(connection(**LOGIN), transport=fake.transport) as adapter:
        yield adapter


class Clock:
    """Stands in for the monotonic clock of the adapter."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 1000.0
        monkeypatch.setattr(module, "monotonic", lambda: self.now)

    def advance(self, delta: timedelta) -> None:
        self.now += delta.total_seconds()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    return Clock(monkeypatch)


def answering(answer: Callable[[httpx.Request], httpx.Response], **values: Any) -> QBittorrent:
    return build(connection(**values), transport=httpx.MockTransport(answer))


def ids(downloads: list[Any]) -> list[str]:
    return [download.download_id.lower() for download in downloads]


# --- the contract --------------------------------------------------------------------------


async def test_the_registry_builds_the_adapter(fake: FakeQBittorrent) -> None:
    assert adapter_available(ServiceKind.QBITTORRENT)

    async with build_adapter(connection(**KEY), transport=fake.transport) as adapter:
        assert isinstance(adapter, QBittorrent)
        assert isinstance(adapter, DownloadClient)
        assert not isinstance(adapter, UsenetClient)
        assert adapter.kind is ServiceKind.QBITTORRENT
        assert adapter.protocol is DownloadProtocol.TORRENT
        status = await adapter.status()

    assert status.model_dump() == {
        "ok": True,
        "version": "5.2.0",
        "instance_name": None,
        "message": "",
        "auth_failed": False,
    }


# --- getting in: API key -------------------------------------------------------------------


async def test_an_api_key_is_sent_with_every_request_and_needs_no_login(
    fake: FakeQBittorrent,
) -> None:
    async with build(connection(**KEY), transport=fake.transport) as adapter:
        assert (await adapter.status()).ok
        await adapter.downloads()

    assert fake.logins == []
    assert {call.headers["authorization"] for call in fake.calls} == {f"Bearer {API_KEY}"}
    assert {call.headers["referer"] for call in fake.calls} == {QBITTORRENT_URL}


async def test_an_api_key_wins_over_a_user_name(fake: FakeQBittorrent) -> None:
    async with build(connection(**KEY, **LOGIN), transport=fake.transport) as adapter:
        assert (await adapter.status()).ok

    assert fake.logins == []


@pytest.mark.parametrize(("knows_api_keys", "code"), [(True, 401), (False, 403)])
async def test_a_refused_api_key_points_to_the_version(knows_api_keys: bool, code: int) -> None:
    key = "qbt_wrongwrongwrongwrongwrongwro"
    fake = FakeQBittorrent(knows_api_keys=knows_api_keys)
    async with build(connection(api_key=SecretStr(key)), transport=fake.transport) as adapter:
        status = await adapter.status()

    assert status.ok is False
    assert status.message == (
        f"Torrents: access denied (HTTP {code}). API keys need qBittorrent 5.2.0 or newer."
    )
    assert key not in status.message


# --- getting in: user name and password ------------------------------------------------------


async def test_a_session_is_opened_once_and_used_for_every_request(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    assert (await qbittorrent.status()).ok
    await qbittorrent.downloads()
    await qbittorrent.overview()

    (login,) = fake.logins
    assert login.method == "POST"
    assert login.form == {"username": USERNAME, "password": PASSWORD}
    assert login.params == {}, "the password travels in the body, never in the address"
    assert all("authorization" not in call.headers for call in fake.calls)
    assert all(PASSWORD not in str(call.params) for call in fake.calls)


@pytest.mark.parametrize("fails_with_text", [False, True])
async def test_the_login_of_old_and_new_versions(fails_with_text: bool) -> None:
    fake = FakeQBittorrent(fails_with_text=fails_with_text, knows_api_keys=not fails_with_text)
    async with build(connection(**LOGIN), transport=fake.transport) as adapter:
        assert (await adapter.status()).ok


async def test_an_expired_session_is_renewed_without_anyone_noticing(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    await qbittorrent.downloads()
    fake.expire_sessions()

    assert len(await qbittorrent.downloads()) == 7
    assert len(fake.logins) == 2


async def test_parallel_requests_renew_the_session_once(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    await qbittorrent.downloads()
    fake.expire_sessions()

    answers = await asyncio.gather(*(qbittorrent.downloads() for _ in range(5)))

    assert [len(answer) for answer in answers] == [7] * 5
    assert len(fake.logins) == 2


async def test_the_session_cookie_is_kept_out_of_logs(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    await qbittorrent.downloads()

    (session,) = fake.sessions
    assert redact(f"Cookie: QBT_SID_8080={session}") == "Cookie: QBT_SID_8080=***"


@pytest.mark.parametrize(
    ("fails_with_text", "message"),
    [
        (False, "Torrents: user name or password rejected (HTTP 401)"),
        (True, "Torrents: user name or password rejected"),
    ],
)
async def test_a_wrong_password_is_reported_and_stays_secret(
    fails_with_text: bool, message: str
) -> None:
    password = "wrong-password-only-this-test-knows"
    fake = FakeQBittorrent(fails_with_text=fails_with_text)
    async with build(
        connection(username=USERNAME, password=SecretStr(password)), transport=fake.transport
    ) as adapter:
        status = await adapter.status()
        with pytest.raises(IntegrationAuthError) as caught:
            await adapter.downloads()

    assert (status.ok, status.message) == (False, message)
    assert str(caught.value).startswith(f"{message}. Filmarr tries these credentials again in")
    assert password not in f"{status!r} {caught.value!r} {caught.value.__cause__!r}"
    assert redact(f"password={password}") == "password=***"


async def test_rejected_credentials_are_not_tried_again_for_a_while(clock: Clock) -> None:
    fake = FakeQBittorrent()
    wrong = connection(username=USERNAME, password=SecretStr("a-wrong-password"))

    # Adapters live for one piece of work. The pause holds for all of them.
    for _ in range(4):
        async with build(wrong, transport=fake.transport) as adapter:
            status = await adapter.status()
            assert status.ok is False
            with pytest.raises(IntegrationAuthError):
                await adapter.downloads()
    assert len(fake.logins) == 1, "one failed login, not one per request"
    assert status.message == (
        "Torrents: user name or password rejected (HTTP 401). Filmarr tries these credentials "
        "again in 5 min, so that qBittorrent does not ban it"
    )

    clock.advance(LOGIN_COOLDOWN - timedelta(seconds=61))
    async with build(wrong, transport=fake.transport) as adapter:
        assert "again in 2 min" in (await adapter.status()).message
    assert len(fake.logins) == 1

    clock.advance(timedelta(seconds=62))
    async with build(wrong, transport=fake.transport) as adapter:
        assert (await adapter.status()).message.endswith("rejected (HTTP 401)")
    assert len(fake.logins) == 2


async def test_other_credentials_are_tried_at_once(fake: FakeQBittorrent) -> None:
    wrong = connection(username=USERNAME, password=SecretStr("a-wrong-password"))
    async with build(wrong, transport=fake.transport) as adapter:
        assert (await adapter.status()).ok is False

    async with build(connection(**LOGIN), transport=fake.transport) as adapter:
        assert (await adapter.status()).ok is True
    async with build(connection(**KEY), transport=fake.transport) as adapter:
        assert (await adapter.status()).ok is True


async def test_a_refused_api_key_is_not_tried_again_for_a_while(clock: Clock) -> None:
    fake = FakeQBittorrent()
    wrong = connection(api_key=SecretStr("qbt_wrongwrongwrongwrongwrongwro"))

    for _ in range(3):
        async with build(wrong, transport=fake.transport) as adapter:
            assert (await adapter.status()).ok is False
    assert len(fake.calls) == 1

    clock.advance(LOGIN_COOLDOWN + timedelta(seconds=1))
    async with build(wrong, transport=fake.transport) as adapter:
        assert (await adapter.status()).ok is False
    assert len(fake.calls) == 2


async def test_a_banned_address_is_told_apart_from_a_wrong_password() -> None:
    fake = FakeQBittorrent(banned=True)
    async with build(connection(**LOGIN), transport=fake.transport) as adapter:
        first = await adapter.status()
        second = await adapter.status()

    assert first.message == (
        "Torrents: login refused (HTTP 403). qBittorrent bans an address after several failed "
        "logins"
    )
    assert second.message.startswith(f"{first.message}. Filmarr tries these credentials again")
    assert len(fake.logins) == 1


async def test_a_session_that_is_refused_right_after_the_login_raises(
    fake: FakeQBittorrent,
) -> None:
    def forgets_sessions(request: httpx.Request) -> httpx.Response:
        response = fake.handle(request)
        fake.expire_sessions()
        return response

    async with answering(forgets_sessions, **LOGIN) as adapter:
        with pytest.raises(IntegrationAuthError, match=r"Torrents: access denied \(HTTP 403\)"):
            await adapter.downloads()
        # The login itself was accepted, so nothing is remembered as rejected.
        with pytest.raises(IntegrationAuthError, match=r"Torrents: access denied \(HTTP 403\)"):
            await adapter.downloads()

    assert len(fake.logins) == 3


# --- getting in: neither -------------------------------------------------------------------


async def test_without_credentials_requests_go_out_as_they_are() -> None:
    open_door = FakeQBittorrent(no_login_needed=True)
    async with build(connection(), transport=open_door.transport) as adapter:
        assert (await adapter.status()).ok
        assert len(await adapter.downloads()) == 7
    assert open_door.logins == []

    closed_door = FakeQBittorrent()
    async with build(connection(), transport=closed_door.transport) as adapter:
        first = await adapter.status()
        second = await adapter.status()
    assert first.message == (
        "Torrents: access denied (HTTP 403). Enter an API key or a user name and password."
    )
    assert second == first
    assert len(closed_door.calls) == 2, "nothing to protect from a ban, so no pause"


# --- status --------------------------------------------------------------------------------


async def test_status_reports_problems_instead_of_raising() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    def a_web_page(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body>router</body></html>")

    def broken(_: httpx.Request) -> httpx.Response:
        return httpx.Response(502)

    messages = []
    for answer in (down, a_web_page, broken):
        async with answering(answer) as adapter:
            status = await adapter.status()
        assert status.ok is False
        messages.append(status.message)

    assert messages == [
        "Torrents: not reachable",
        "Torrents: the address does not answer like qBittorrent",
        "Torrents: server error (HTTP 502)",
    ]


@pytest.mark.parametrize(
    ("text", "version"), [("v5.1.2", "5.1.2"), ("v4.6.7", "4.6.7"), ("5.2.0beta1", "5.2.0beta1")]
)
async def test_status_shows_the_version_without_the_v(text: str, version: str) -> None:
    fake = FakeQBittorrent(version=text)
    async with build(connection(**KEY), transport=fake.transport) as adapter:
        assert (await adapter.status()).version == version


# --- downloads -----------------------------------------------------------------------------


async def test_downloads_are_all_torrents_newest_first(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    downloads = await qbittorrent.downloads()

    assert ids(downloads) == [MOVIE, BY_HAND, STALLED, SEEDING, STOPPED, DONE, FOREIGN]
    assert [(download.state, download.client_state) for download in downloads] == [
        (DownloadState.DOWNLOADING, "downloading"),
        (DownloadState.QUEUED, "queuedDL"),
        (DownloadState.STALLED, "stalledDL"),
        (DownloadState.SEEDING, "uploading"),
        (DownloadState.PAUSED, "stoppedDL"),
        (DownloadState.COMPLETED, "stoppedUP"),
        (DownloadState.SEEDING, "uploading"),
    ]
    assert {download.protocol for download in downloads} == {DownloadProtocol.TORRENT}
    assert all(download.usenet is None and download.stage is None for download in downloads)
    (listing,) = fake.calls_to("torrents/info")
    assert (listing.method, listing.params) == ("GET", {})


async def test_a_torrent_that_downloads(qbittorrent: QBittorrent) -> None:
    movie = (await qbittorrent.downloads())[0]

    assert movie.model_dump() == {
        # As Radarr and Sonarr write it.
        "download_id": "1" * 40,
        "protocol": DownloadProtocol.TORRENT,
        "name": "Big.Buck.Bunny.2008.1080p.BluRay.x264-DEMO",
        "category": "radarr",
        "state": DownloadState.DOWNLOADING,
        "client_state": "downloading",
        "stage": None,
        "progress": 0.4375,
        "size_bytes": 2_147_483_648,
        "remaining_bytes": 1_207_959_552,
        "download_speed": 2_400_000,
        "eta": timedelta(seconds=503),
        "added_at": datetime(2026, 12, 9, 21, 0, tzinfo=UTC),
        "completed_at": None,
        "error": None,
        "torrent": {
            "seeders": 4,
            "seeders_total": 12,
            "leechers": 2,
            "leechers_total": 5,
            "availability": 3.2,
            "ratio": 0.05,
            "upload_speed": 120_000,
            "seeding_time": timedelta(0),
            "last_activity_at": datetime(2026, 12, 9, 21, 5, tzinfo=UTC),
            "content_path": "/downloads/torrents/radarr/Big.Buck.Bunny.2008.1080p.BluRay.x264-DEMO",
            "downloaded_bytes": 939524096,
            "uploaded_bytes": 46976204,
        },
        "usenet": None,
    }


async def test_the_hash_is_written_like_radarr_and_sonarr_write_it(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    info_hash = "0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"
    fake.torrents = [torrent(info_hash, category="radarr")]

    (download,) = await qbittorrent.downloads()

    assert download.download_id == "0A1B2C3D4E5F60718293A4B5C6D7E8F901234567"
    assert await qbittorrent.get(download.download_id) == download
    assert await qbittorrent.get(info_hash) == download
    assert await qbittorrent.pause(download.download_id, categories=OURS) is True
    assert fake.changes == [("torrents/stop", {"hashes": info_hash})]


async def test_torrents_that_stand_seed_and_rest(qbittorrent: QBittorrent) -> None:
    _, _, stalled, seeding, stopped, done, _ = await qbittorrent.downloads()

    assert (stalled.eta, stalled.download_speed) == (None, 0), "qBittorrent cannot tell the time"
    assert stalled.torrent is not None
    assert (stalled.torrent.seeders, stalled.torrent.availability) == (0, 0.12)

    assert (seeding.progress, seeding.remaining_bytes) == (1.0, 0)
    assert seeding.completed_at == datetime(2026, 12, 9, 15, 26, 40, tzinfo=UTC)
    assert seeding.eta is None, "the countdown to the seeding limit is not a time left"
    assert seeding.torrent is not None
    assert seeding.torrent.model_dump() == {
        "seeders": 0,
        "seeders_total": 31,
        "leechers": 1,
        "leechers_total": 3,
        "availability": None,
        "ratio": 1.5,
        "upload_speed": 350_000,
        "seeding_time": timedelta(seconds=20_000),
        "last_activity_at": datetime(2026, 12, 9, 21, 5, tzinfo=UTC),
        "content_path": "/downloads/torrents/radarr/Tears.of.Steel.2012.1080p.BluRay.x264-DEMO",
        "downloaded_bytes": 1988236279,
        "uploaded_bytes": 2982354418,
    }

    assert (stopped.progress, stopped.completed_at) == (0.5, None)
    assert done.torrent is not None
    assert (done.torrent.ratio, done.torrent.seeding_time) == (2.0, timedelta(days=2))


@pytest.mark.parametrize(
    ("word", "state", "stage"),
    [
        ("allocating", DownloadState.DOWNLOADING, None),
        ("downloading", DownloadState.DOWNLOADING, None),
        ("forcedDL", DownloadState.DOWNLOADING, None),
        ("metaDL", DownloadState.DOWNLOADING, None),
        ("forcedMetaDL", DownloadState.DOWNLOADING, None),
        ("stalledDL", DownloadState.STALLED, None),
        ("queuedDL", DownloadState.QUEUED, None),
        ("stoppedDL", DownloadState.PAUSED, None),
        ("pausedDL", DownloadState.PAUSED, None),
        ("checkingDL", DownloadState.PROCESSING, DownloadStage.VERIFYING),
        ("checkingUP", DownloadState.PROCESSING, DownloadStage.VERIFYING),
        ("checkingResumeData", DownloadState.PROCESSING, DownloadStage.VERIFYING),
        ("moving", DownloadState.PROCESSING, DownloadStage.MOVING),
        ("uploading", DownloadState.SEEDING, None),
        ("forcedUP", DownloadState.SEEDING, None),
        ("stalledUP", DownloadState.SEEDING, None),
        ("queuedUP", DownloadState.SEEDING, None),
        ("stoppedUP", DownloadState.COMPLETED, None),
        ("pausedUP", DownloadState.COMPLETED, None),
        ("error", DownloadState.ERROR, None),
        ("missingFiles", DownloadState.ERROR, None),
        ("unknown", DownloadState.ERROR, None),
        # Words of a later version are read by their ending.
        ("somethingNewDL", DownloadState.DOWNLOADING, None),
        ("somethingNewUP", DownloadState.SEEDING, None),
        ("somethingNew", DownloadState.PROCESSING, None),
    ],
)
async def test_the_words_of_qbittorrent(
    fake: FakeQBittorrent,
    qbittorrent: QBittorrent,
    word: str,
    state: DownloadState,
    stage: DownloadStage | None,
) -> None:
    fake.torrents = [torrent(MOVIE, state=word)]

    (download,) = await qbittorrent.downloads()

    assert (download.state, download.stage, download.client_state) == (state, stage, word)
    assert (download.error is not None) == (state is DownloadState.ERROR)


async def test_a_broken_torrent_says_why(fake: FakeQBittorrent, qbittorrent: QBittorrent) -> None:
    fake.torrents = [
        torrent("a" * 40, "A", state="error", added_on=3),
        torrent("b" * 40, "B", state="missingFiles", added_on=2),
        torrent("c" * 40, "C", state=None, added_on=1),
    ]

    assert [download.error for download in await qbittorrent.downloads()] == [
        "qBittorrent reports an error for this torrent",
        "The files of this torrent are missing in the download folder",
        "qBittorrent cannot tell the state of this torrent",
    ]


async def test_odd_values_do_not_break_a_torrent(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    fake.torrents = [
        {"hash": "a" * 40, "added_on": 3},
        torrent(
            "b" * 40,
            "Too.Much",
            added_on=2,
            progress=1.7,
            size=-1,
            total_size=1234,
            amount_left="none",
            dlspeed=None,
            eta=-5,
            completion_on=4294967295,
            num_complete=-1,
            num_incomplete=-1,
            ratio=-1,
            seeding_time=-1,
            last_activity=0,
            category=None,
        ),
        torrent(
            "c" * 40, "Half.Way", added_on=1, state="stalledDL", progress=0.5, completion_on=-3600
        ),
    ]

    bare, too_much, half_way = await qbittorrent.downloads()

    assert bare.model_dump(exclude={"torrent"}) == {
        "download_id": "A" * 40,
        "protocol": DownloadProtocol.TORRENT,
        "name": "",
        "category": "",
        "state": DownloadState.ERROR,
        "client_state": "unknown",
        "stage": None,
        "progress": 0.0,
        "size_bytes": None,
        "remaining_bytes": None,
        "download_speed": None,
        "eta": None,
        "added_at": datetime(1970, 1, 1, 0, 0, 3, tzinfo=UTC),
        "completed_at": None,
        "error": "qBittorrent cannot tell the state of this torrent",
        "usenet": None,
    }
    assert (too_much.progress, too_much.size_bytes, too_much.remaining_bytes) == (1.0, 1234, None)
    assert (too_much.download_speed, too_much.eta, too_much.category) == (None, None, "")
    assert too_much.completed_at == datetime.fromtimestamp(4294967295, UTC)
    assert too_much.torrent is not None
    assert too_much.torrent.model_dump(exclude={"seeders", "leechers", "upload_speed"}) == {
        "seeders_total": None,
        "leechers_total": None,
        "availability": 3.2,
        "ratio": None,
        "seeding_time": None,
        "last_activity_at": None,
        "content_path": "/downloads/torrents/radarr/Big.Buck.Bunny.2008.1080p.BluRay.x264-DEMO",
        "downloaded_bytes": 939524096,
        "uploaded_bytes": 46976204,
    }
    assert half_way.completed_at is None


async def test_what_carries_a_passkey_never_leaves_the_adapter(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    passkey = "passkey-only-this-test-knows"
    fake.torrents = [
        torrent(
            MOVIE,
            f"https://tracker.test/download.php?id=4711&passkey={passkey}",
            tracker=f"https://tracker.test/{passkey}/announce",
            magnet_uri=f"magnet:?xt=urn:btih:{MOVIE}&tr=https://tracker.test/{passkey}/announce",
            category="radarr",
        )
    ]
    fake.server_state["last_external_address_v4"] = "203.0.113.7"

    (download,) = await qbittorrent.downloads()
    overview = await qbittorrent.overview()

    assert download.name == "https://tracker.test/[...]"
    assert passkey not in repr(download)
    assert "203.0.113.7" not in repr(overview)


# --- downloads of some categories ----------------------------------------------------------


@pytest.mark.parametrize("filters", [True, False])
async def test_downloads_of_categories_leave_out_everything_else(filters: bool) -> None:
    fake = FakeQBittorrent(filters=filters)
    async with build(connection(**KEY), transport=fake.transport) as adapter:
        downloads = await adapter.downloads(categories=OURS)

    assert ids(downloads) == [MOVIE, STALLED, SEEDING, STOPPED, DONE]
    assert [call.params for call in fake.calls] == [{"category": "radarr"}, {"category": "sonarr"}]


async def test_categories_are_compared_exactly(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    fake.torrents.append(torrent("8" * 40, "In.A.Subcategory", category="radarr/4k", added_on=1))

    assert ids(await qbittorrent.downloads(categories="radarr")) == [MOVIE, SEEDING, STOPPED]
    assert ids(await qbittorrent.downloads(categories=[" radarr "])) == [MOVIE, SEEDING, STOPPED]
    assert await qbittorrent.downloads(categories=["Radarr"]) == []
    assert ids(await qbittorrent.downloads(categories=["radarr/4k"])) == ["8" * 40]


async def test_torrents_without_a_category_can_be_asked_for(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    downloads = await qbittorrent.downloads(categories=[""])

    assert ids(downloads) == [BY_HAND]
    assert fake.calls_to("torrents/info")[0].params == {"category": ""}


async def test_no_categories_mean_nothing_and_no_call(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    assert await qbittorrent.downloads(categories=[]) == []
    assert await qbittorrent.get(MOVIE, categories=()) is None
    assert fake.calls == []


# --- one download --------------------------------------------------------------------------


@pytest.mark.parametrize("filters", [True, False])
async def test_get_finds_a_torrent_by_its_hash(filters: bool) -> None:
    fake = FakeQBittorrent(filters=filters)
    async with build(connection(**KEY), transport=fake.transport) as adapter:
        download = await adapter.get(STALLED.upper(), categories=OURS)

    assert download is not None
    assert (download.download_id, download.state) == (STALLED.upper(), DownloadState.STALLED)
    assert [call.params for call in fake.calls] == [{"hashes": STALLED}]


async def test_get_sees_other_categories_only_when_asked(qbittorrent: QBittorrent) -> None:
    assert await qbittorrent.get(FOREIGN, categories=OURS) is None
    assert await qbittorrent.get(BY_HAND, categories=OURS) is None

    foreign = await qbittorrent.get(FOREIGN)
    assert foreign is not None
    assert foreign.category == "audiobooks"


@pytest.mark.parametrize("info_hash", ["9" * 40, "9" * 64])
async def test_get_answers_none_for_a_torrent_that_is_not_there(
    qbittorrent: QBittorrent, info_hash: str
) -> None:
    assert await qbittorrent.get(info_hash) is None


@pytest.mark.parametrize("download_id", ["", "all", "xyz", f"{MOVIE}|{FOREIGN}", "1" * 41])
async def test_get_answers_none_for_what_is_no_hash_without_asking(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, download_id: str
) -> None:
    assert await qbittorrent.get(download_id) is None
    assert fake.calls == []


# --- the files of a torrent -----------------------------------------------------------------


async def test_file_names_lists_the_files_of_any_category(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    fake.files[FOREIGN] = ["Book/01.m4b", "Book/cover.jpg"]

    assert await qbittorrent.file_names(FOREIGN.upper()) == ["Book/01.m4b", "Book/cover.jpg"]
    assert [call.params for call in fake.calls_to("torrents/files")] == [{"hash": FOREIGN}]


@pytest.mark.parametrize("info_hash", ["9" * 40, MOVIE])
async def test_file_names_answers_none_for_an_unknown_torrent_or_one_without_metadata(
    qbittorrent: QBittorrent, info_hash: str
) -> None:
    # ``9...`` is not there (404), ``1...`` is there but has no files yet (409).
    assert await qbittorrent.file_names(info_hash) is None


@pytest.mark.parametrize("download_id", ["", "all", "xyz", f"{MOVIE}|{FOREIGN}", "1" * 41])
async def test_file_names_asks_nothing_for_what_is_no_hash(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, download_id: str
) -> None:
    assert await qbittorrent.file_names(download_id) is None
    assert fake.calls == []


async def test_file_names_fails_on_an_answer_it_does_not_know() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"name": "not a list"})

    async with answering(answer, **KEY) as adapter:
        with pytest.raises(IntegrationResponseError):
            await adapter.file_names(MOVIE)


# --- changing one download ------------------------------------------------------------------


async def test_pause_and_resume_one_torrent(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    assert await qbittorrent.pause(MOVIE.upper(), categories=OURS) is True
    assert fake.word(MOVIE) == "stoppedDL"

    assert await qbittorrent.resume(MOVIE, categories=["radarr"]) is True
    assert fake.word(MOVIE) == "stalledDL"

    assert fake.changes == [
        ("torrents/stop", {"hashes": MOVIE}),
        ("torrents/start", {"hashes": MOVIE}),
    ]


async def test_a_complete_torrent_can_be_stopped_when_it_is_named(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    assert await qbittorrent.pause(SEEDING, categories=OURS) is True
    assert fake.word(SEEDING) == "stoppedUP"


async def test_before_qbittorrent_5_the_calls_had_other_names() -> None:
    fake = FakeQBittorrent(old_names=True, fails_with_text=True, knows_api_keys=False)
    async with build(connection(**LOGIN), transport=fake.transport) as adapter:
        assert await adapter.pause(MOVIE, categories=OURS) is True
        assert fake.word(MOVIE) == "pausedDL"
        assert await adapter.resume(MOVIE, categories=OURS) is True
        assert await adapter.pause_all(categories=OURS) == 2

    assert [endpoint for endpoint, _ in fake.changes] == [
        "torrents/stop",
        "torrents/pause",
        "torrents/start",
        "torrents/resume",
        "torrents/stop",
        "torrents/pause",
    ]


@pytest.mark.parametrize("delete_files", [False, True])
async def test_remove_deletes_files_only_when_told_to(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, delete_files: bool
) -> None:
    assert await qbittorrent.remove(DONE, categories=OURS, delete_files=delete_files) is True

    assert not fake.has(DONE)
    assert fake.changes == [
        ("torrents/delete", {"hashes": DONE, "deleteFiles": "true" if delete_files else "false"})
    ]
    assert fake.deleted_with_files == ([DONE] if delete_files else [])


async def test_remove_keeps_the_files_by_default(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    assert await qbittorrent.remove(MOVIE, categories=OURS) is True

    assert fake.changes == [("torrents/delete", {"hashes": MOVIE, "deleteFiles": "false"})]


# --- nothing outside the categories ----------------------------------------------------------


@pytest.mark.parametrize("info_hash", [FOREIGN, BY_HAND, "9" * 40])
async def test_changing_calls_leave_other_categories_alone(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, info_hash: str
) -> None:
    before = list(fake.torrents)

    assert await qbittorrent.pause(info_hash, categories=OURS) is False
    assert await qbittorrent.resume(info_hash, categories=OURS) is False
    assert await qbittorrent.remove(info_hash, categories=OURS, delete_files=True) is False

    assert fake.changes == []
    assert fake.torrents == before


@pytest.mark.parametrize(
    "download_id",
    ["all", "ALL", f"{MOVIE}|{FOREIGN}", "", " ", "xyz", "1" * 39, "1" * 41, "g" * 40],
)
async def test_changing_calls_refuse_what_is_not_one_hash(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, download_id: str
) -> None:
    for call in (qbittorrent.pause, qbittorrent.resume, qbittorrent.remove):
        with pytest.raises(InvalidDownloadIdError, match="not a torrent info hash"):
            await call(download_id, categories=OURS)

    assert fake.calls == [], "nothing was sent"


@pytest.mark.parametrize("categories", [[], [""], ["  "], ""])
async def test_changing_calls_need_a_category(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, categories: list[str] | str
) -> None:
    for call in (qbittorrent.pause, qbittorrent.resume, qbittorrent.remove):
        with pytest.raises(ValueError, match="a category is required"):
            await call(BY_HAND, categories=categories)
    for switch in (qbittorrent.pause_all, qbittorrent.resume_all):
        with pytest.raises(ValueError, match="a category is required"):
            await switch(categories=categories)

    assert fake.calls == []


# --- changing many ---------------------------------------------------------------------------


async def test_pause_all_stops_what_still_loads_in_the_categories(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    fake.torrents += [
        torrent("a" * 40, "Checking.Half", state="checkingDL", progress=0.5, added_on=2),
        torrent("b" * 40, "Checking.Done", state="checkingUP", progress=1, added_on=1),
    ]

    assert await qbittorrent.pause_all(categories=OURS) == 3

    # Named one by one, never with the word "all". What is complete keeps seeding.
    assert fake.changes == [("torrents/stop", {"hashes": f"{MOVIE}|{STALLED}|{'a' * 40}"})]
    assert [fake.word(info_hash) for info_hash in (SEEDING, DONE, FOREIGN, BY_HAND)] == [
        "uploading",
        "stoppedUP",
        "uploading",
        "queuedDL",
    ]


async def test_resume_all_starts_what_was_stopped_half_way(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    fake.torrent(BY_HAND)["state"] = "stoppedDL"

    assert await qbittorrent.resume_all(categories=OURS) == 1

    assert fake.changes == [("torrents/start", {"hashes": STOPPED})]
    assert fake.word(DONE) == "stoppedUP", "a complete torrent that was stopped stays stopped"
    assert fake.word(BY_HAND) == "stoppedDL"


async def test_nothing_to_switch_sends_nothing(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    assert await qbittorrent.pause_all(categories=["audiobooks"]) == 0
    assert await qbittorrent.resume_all(categories=["sonarr"]) == 0
    assert fake.changes == []


# --- the client as a whole -------------------------------------------------------------------


async def test_overview(fake: FakeQBittorrent, qbittorrent: QBittorrent) -> None:
    overview = await qbittorrent.overview()

    assert overview == ClientOverview(
        download_speed=2_400_000,
        upload_speed=490_000,
        paused=False,
        pause_ends_in=None,
        free_space_bytes=502_000_001_024,
        connection=ConnectionState.CONNECTED,
    )
    (call,) = fake.calls_to("sync/maindata")
    assert (call.method, call.params) == ("GET", {"rid": "0"})


@pytest.mark.parametrize(
    ("word", "state"),
    [
        ("connected", ConnectionState.CONNECTED),
        ("firewalled", ConnectionState.FIREWALLED),
        ("disconnected", ConnectionState.DISCONNECTED),
        ("something new", ConnectionState.UNKNOWN),
        (None, ConnectionState.UNKNOWN),
    ],
)
async def test_the_connection_is_what_the_status_bar_shows(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, word: str | None, state: ConnectionState
) -> None:
    fake.server_state["connection_status"] = word

    assert (await qbittorrent.overview()).connection is state


async def test_overview_survives_a_state_without_numbers(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    fake.server_state = {"dl_info_speed": "fast", "free_space_on_disk": -1}

    overview = await qbittorrent.overview()

    assert overview == ClientOverview(download_speed=0, upload_speed=0, free_space_bytes=None)


@pytest.mark.parametrize("answer", [{"rid": 1}, {"server_state": []}, ["no", "object"]])
async def test_an_overview_in_an_unknown_shape_raises(fake: FakeQBittorrent, answer: Any) -> None:
    def odd(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("sync/maindata"):
            return httpx.Response(200, json=answer)
        return fake.handle(request)

    async with answering(odd, **KEY) as adapter:
        with pytest.raises(IntegrationResponseError, match="unexpected state of the client"):
            await adapter.overview()


# --- errors --------------------------------------------------------------------------------


def _calls(adapter: QBittorrent) -> list[Callable[[], Any]]:
    """Every call of the interface but ``status``."""
    return [
        adapter.downloads,
        lambda: adapter.downloads(categories=OURS),
        lambda: adapter.get(MOVIE),
        adapter.overview,
        lambda: adapter.pause(MOVIE, categories=OURS),
        lambda: adapter.resume(MOVIE, categories=OURS),
        lambda: adapter.remove(MOVIE, categories=OURS),
        lambda: adapter.pause_all(categories=OURS),
        lambda: adapter.resume_all(categories=OURS),
    ]


@pytest.mark.parametrize(
    ("answer", "error", "message"),
    [
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("refused", request=request)),
            IntegrationUnavailableError,
            "Torrents: not reachable",
        ),
        (
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request)),
            IntegrationUnavailableError,
            "Torrents: request timed out",
        ),
        (
            lambda _: httpx.Response(503),
            IntegrationUnavailableError,
            "Torrents: server error (HTTP 503)",
        ),
        (
            lambda _: httpx.Response(200, text="<html>a login page</html>"),
            IntegrationResponseError,
            "Torrents: response is not valid JSON",
        ),
        (
            lambda _: httpx.Response(200, json={"torrents": []}),
            IntegrationResponseError,
            "Torrents: unexpected torrent list",
        ),
    ],
)
@pytest.mark.parametrize("credentials", [KEY, LOGIN])
async def test_a_failing_service_raises_everywhere(
    answer: Callable[[httpx.Request], httpx.Response],
    error: type[IntegrationError],
    message: str,
    credentials: dict[str, Any],
) -> None:
    def after_the_login(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("auth/login"):
            return httpx.Response(204, headers={"set-cookie": "QBT_SID_8080=a-session-token"})
        return answer(request)

    async with answering(after_the_login, **credentials) as adapter:
        for call in _calls(adapter):
            if call == adapter.overview and "torrent list" in message:
                continue
            with pytest.raises(error) as caught:
                await call()
            assert str(caught.value) == message
            assert PASSWORD not in f"{caught.value!r} {caught.value.__cause__!r}"
            assert API_KEY not in f"{caught.value!r} {caught.value.__cause__!r}"


async def test_a_failing_login_raises_like_a_failing_request() -> None:
    async with answering(lambda _: httpx.Response(500), **LOGIN) as adapter:
        with pytest.raises(IntegrationUnavailableError, match="server error"):
            await adapter.downloads()
        status = await adapter.status()

    assert status.message == "Torrents: server error (HTTP 500)"


async def test_one_odd_torrent_does_not_hide_the_others(
    fake: FakeQBittorrent, qbittorrent: QBittorrent
) -> None:
    fake.torrents = [{"name": "no hash"}, torrent(MOVIE), {"hash": "all"}, {"hash": None}]

    assert ids(await qbittorrent.downloads()) == [MOVIE]


@pytest.mark.parametrize("torrents", [[{"name": "no hash"}], ["text"], [{"hash": "xyz"}]])
async def test_a_list_without_any_hash_is_an_unknown_shape(
    fake: FakeQBittorrent, qbittorrent: QBittorrent, torrents: list[Any]
) -> None:
    fake.torrents = torrents

    with pytest.raises(IntegrationResponseError, match="Torrents: unexpected torrent list"):
        await qbittorrent.downloads()


async def test_an_empty_client_is_fine(fake: FakeQBittorrent, qbittorrent: QBittorrent) -> None:
    fake.torrents = []

    assert await qbittorrent.downloads() == []
    assert await qbittorrent.get(MOVIE) is None
    assert await qbittorrent.pause_all(categories=OURS) == 0
    assert await qbittorrent.remove(MOVIE, categories=OURS) is False


async def test_a_refused_change_raises(fake: FakeQBittorrent) -> None:
    def no_deleting(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("torrents/delete"):
            return httpx.Response(409)
        if request.url.path.endswith(("torrents/stop", "torrents/pause")):
            return httpx.Response(404)
        return fake.handle(request)

    async with answering(no_deleting, **KEY) as adapter:
        with pytest.raises(IntegrationResponseError, match="Torrents: unexpected HTTP 409"):
            await adapter.remove(MOVIE, categories=OURS)
        with pytest.raises(IntegrationResponseError, match="Torrents: unexpected HTTP 404"):
            await adapter.pause(MOVIE, categories=OURS)
