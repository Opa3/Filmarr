"""Webhooks of Radarr and Sonarr: reading what they send, and entering one in the service."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from pydantic import SecretStr

from filmarr.integrations.base import IntegrationResponseError, ServiceKind
from filmarr.integrations.managers import radarr as radarr_module
from filmarr.integrations.managers import sonarr as sonarr_module
from filmarr.integrations.managers.base import (
    DEFAULT_WEBHOOK_EVENTS,
    HealthLevel,
    StatusMessage,
    TrackedDownloadStatus,
    WebhookEpisode,
    WebhookEvent,
    WebhookEventKind,
    WebhookRegistration,
    WebhookSpec,
)
from filmarr.integrations.managers.radarr import Radarr
from filmarr.integrations.managers.sonarr import Sonarr
from tests.integrations.managers.support import (
    HASH_A,
    HASH_B,
    NZO_A,
    NZO_B,
    FakeArr,
    connection,
    fixture,
    utc,
)

RADARR_HOOKS: dict[str, dict[str, Any]] = fixture(ServiceKind.RADARR, "webhooks")
SONARR_HOOKS: dict[str, dict[str, Any]] = fixture(ServiceKind.SONARR, "webhooks")
NORDLICHT = "Nordlicht.2024.German.DL.1080p.WEB.H264-GROUP"
FERRY = "Die.letzte.Faehre.2025.German.1080p.BluRay.x264-OTHER"
PACK = "Polarnacht.S02E03-E04.German.1080p.WEB.h264-GROUP"
HOOK_URL = "http://filmarr:8586/api/v1/webhooks/radarr/1"
NEBEL = WebhookEpisode(
    id=2003,
    season_number=2,
    episode_number=3,
    title="Nebel",
    air_date_utc=utc(2026, 11, 28, 19, 15),
)
FROST = WebhookEpisode(
    id=2004,
    season_number=2,
    episode_number=4,
    title="Frost",
    air_date_utc=utc(2026, 12, 5, 19, 15),
)


def radarr_event(name: str) -> WebhookEvent:
    return radarr_module.parse_webhook(RADARR_HOOKS[name])


def sonarr_event(name: str) -> WebhookEvent:
    return sonarr_module.parse_webhook(SONARR_HOOKS[name])


@pytest.fixture
def radarr_api() -> FakeArr:
    return FakeArr(ServiceKind.RADARR)


@pytest.fixture
async def radarr(radarr_api: FakeArr) -> AsyncIterator[Radarr]:
    config = connection(ServiceKind.RADARR)
    async with radarr_module.build(config, transport=radarr_api.transport) as adapter:
        yield adapter


@pytest.fixture
def sonarr_api() -> FakeArr:
    return FakeArr(ServiceKind.SONARR)


@pytest.fixture
async def sonarr(sonarr_api: FakeArr) -> AsyncIterator[Sonarr]:
    config = connection(ServiceKind.SONARR)
    async with sonarr_module.build(config, transport=sonarr_api.transport) as adapter:
        yield adapter


# ------------------------------------------------------------------- what Radarr sends


def test_a_test_event_of_radarr_carries_no_title() -> None:
    # Radarr sends an invented film with the number 1 along. Nobody should take it for real.
    assert radarr_event("test") == WebhookEvent(
        kind=WebhookEventKind.TEST, event_type="Test", instance_name="Radarr 4K"
    )


def test_radarr_grabbed_a_release() -> None:
    event = radarr_event("grab")

    assert (event.kind, event.event_type, event.instance_name) == (
        WebhookEventKind.GRAB,
        "Grab",
        "Radarr 4K",
    )
    assert (event.movie_id, event.tmdb_id, event.imdb_id) == (14, 900001, "tt9000014")
    assert (event.title, event.year) == ("Nordlicht", 2024)
    assert (event.series_id, event.tvdb_id, event.episodes) == (None, None, ())
    assert (event.download_id, event.download_client) == (HASH_A, "qBittorrent")
    assert (event.release_title, event.indexer) == (NORDLICHT, "Movie Tracker (Prowlarr)")
    assert (event.quality, event.size_bytes) == ("WEBDL-1080p", 8589934592)
    assert (event.is_upgrade, event.file_paths) == (False, ())


def test_radarr_imported_a_file() -> None:
    event = radarr_event("download")

    assert (event.kind, event.event_type) == (WebhookEventKind.IMPORT, "Download")
    assert (event.movie_id, event.download_id, event.is_upgrade) == (14, HASH_A, True)
    assert event.file_paths == (
        "/data/media/movies/Nordlicht (2024)/Nordlicht (2024) WEBDL-1080p.mkv",
    )
    assert (event.quality, event.release_title) == ("WEBDL-1080p", NORDLICHT)
    # Here "deletedFiles" lists the files the upgrade replaced. It is not the switch of a
    # deleted title.
    assert event.files_deleted is False


def test_radarr_needs_a_person() -> None:
    event = radarr_event("manual_interaction")

    assert event.kind is WebhookEventKind.MANUAL_INTERACTION
    assert (event.movie_id, event.tmdb_id, event.title) == (15, 900002, "Die letzte Fähre")
    assert (event.download_id, event.download_client) == (NZO_A, "SABnzbd")
    assert event.tracked_status is TrackedDownloadStatus.WARNING
    assert event.status_messages == (
        StatusMessage(
            title=FERRY,
            messages=(
                "Movie title mismatch, automatic import is not possible. Manual Import required.",
            ),
        ),
    )
    assert (event.release_title, event.indexer) == (FERRY, "Usenet Indexer (Prowlarr)")
    assert (event.quality, event.size_bytes) == ("Bluray-1080p", 12884901888)


def test_radarr_added_and_removed_titles_and_files() -> None:
    added = radarr_event("movie_added")
    deleted = radarr_event("movie_delete")
    file_deleted = radarr_event("movie_file_delete")
    renamed = radarr_event("rename")

    assert (added.kind, added.tmdb_id, added.imdb_id) == (
        WebhookEventKind.TITLE_ADDED,
        900003,
        None,
    )
    assert (deleted.kind, deleted.movie_id, deleted.files_deleted) == (
        WebhookEventKind.TITLE_DELETED,
        14,
        True,
    )
    assert (file_deleted.kind, file_deleted.delete_reason) == (
        WebhookEventKind.FILE_DELETED,
        "upgrade",
    )
    assert file_deleted.file_paths == (
        "/data/media/movies/Nordlicht (2024)/Nordlicht (2024) HDTV-720p.mkv",
    )
    assert (file_deleted.quality, file_deleted.files_deleted) == ("HDTV-720p", False)
    assert (renamed.kind, renamed.movie_id) == (WebhookEventKind.RENAME, 14)


def test_radarr_reports_its_health_and_updates() -> None:
    health = radarr_event("health")
    restored = radarr_event("health_restored")
    update = radarr_event("application_update")

    assert (health.kind, health.health_level) == (WebhookEventKind.HEALTH, HealthLevel.WARNING)
    assert health.message == "Indexers unavailable due to failures: Usenet Indexer (Prowlarr)"
    assert health.wiki_url is not None
    assert (health.movie_id, health.title, health.download_id) == (None, None, None)
    assert (restored.kind, restored.message) == (WebhookEventKind.HEALTH_RESTORED, health.message)
    assert (update.kind, update.previous_version, update.new_version) == (
        WebhookEventKind.APPLICATION_UPDATE,
        "5.26.2.10099",
        "5.27.0.10101",
    )


def test_an_event_nobody_knows_yet_is_read_as_far_as_possible() -> None:
    event = radarr_event("something_new")

    assert (event.kind, event.event_type, event.movie_id) == (
        WebhookEventKind.UNKNOWN,
        "CollectionUpdated",
        14,
    )
    assert radarr_module.parse_webhook({}) == WebhookEvent(
        kind=WebhookEventKind.UNKNOWN, event_type=""
    )
    # A word of Sonarr means nothing to Radarr.
    assert radarr_module.parse_webhook({"eventType": "SeriesAdd"}).kind is WebhookEventKind.UNKNOWN


@pytest.mark.parametrize("body", [[], "Grab", None, 7])
def test_a_body_that_is_no_object_is_refused(body: Any) -> None:
    with pytest.raises(ValueError, match="JSON object"):
        radarr_module.parse_webhook(body)
    with pytest.raises(ValueError, match="JSON object"):
        sonarr_module.parse_webhook(body)


def test_the_adapter_reads_webhooks_like_its_module(radarr: Radarr, sonarr: Sonarr) -> None:
    assert radarr.parse_webhook(RADARR_HOOKS["grab"]) == radarr_event("grab")
    assert sonarr.parse_webhook(SONARR_HOOKS["grab"]) == sonarr_event("grab")


# ------------------------------------------------------------------- what Sonarr sends


def test_a_test_event_of_sonarr_carries_no_title() -> None:
    assert sonarr_event("test") == WebhookEvent(
        kind=WebhookEventKind.TEST, event_type="Test", instance_name="Sonarr"
    )


def test_sonarr_grabbed_a_release_with_two_episodes() -> None:
    event = sonarr_event("grab")

    assert (event.kind, event.instance_name) == (WebhookEventKind.GRAB, "Sonarr")
    assert (event.series_id, event.tvdb_id, event.tmdb_id, event.imdb_id) == (
        5,
        420001,
        230001,
        "tt9000001",
    )
    assert (event.title, event.year, event.movie_id) == ("Polarnacht", 2025, None)
    assert event.episodes == (NEBEL, FROST)
    assert (event.download_id, event.download_client) == (HASH_B, "qBittorrent")
    assert (event.release_title, event.quality, event.size_bytes) == (
        PACK,
        "WEBDL-1080p",
        4294967296,
    )


def test_sonarr_tells_one_file_from_the_whole_download() -> None:
    one = sonarr_event("download")
    whole = sonarr_event("import_complete")

    # Both say "Download". The whole download lists its files in the plural.
    assert (one.kind, one.event_type) == (WebhookEventKind.IMPORT, "Download")
    assert (whole.kind, whole.event_type) == (WebhookEventKind.IMPORT_COMPLETE, "Download")
    assert (one.episodes, one.is_upgrade, one.download_id) == ((NEBEL,), False, HASH_B)
    assert one.file_paths == (
        "/data/media/tv/Polarnacht/Season 02/Polarnacht - S02E03 - Nebel WEBDL-1080p.mkv",
    )
    assert whole.episodes == (NEBEL, FROST)
    assert whole.file_paths == (
        "/data/media/tv/Polarnacht/Season 02/Polarnacht - S02E03 - Nebel WEBDL-1080p.mkv",
        "/data/media/tv/Polarnacht/Season 02/Polarnacht - S02E04 - Frost WEBDL-1080p.mkv",
    )
    assert (whole.download_id, whole.release_title) == (HASH_B, PACK)


def test_sonarr_needs_a_person() -> None:
    event = sonarr_event("manual_interaction")

    assert event.kind is WebhookEventKind.MANUAL_INTERACTION
    assert (event.series_id, event.download_id) == (5, NZO_B)
    assert [episode.episode_number for episode in event.episodes] == [2]
    assert event.tracked_status is TrackedDownloadStatus.WARNING
    assert event.status_messages[0].messages[0].startswith("No files found are eligible")


def test_sonarr_added_and_removed_titles_and_files() -> None:
    added = sonarr_event("series_add")
    deleted = sonarr_event("series_delete")
    file_deleted = sonarr_event("episode_file_delete")
    restored = sonarr_event("health_restored")

    assert (added.kind, added.series_id, added.tvdb_id) == (
        WebhookEventKind.TITLE_ADDED,
        5,
        420001,
    )
    assert (deleted.kind, deleted.files_deleted) == (WebhookEventKind.TITLE_DELETED, False)
    assert (file_deleted.kind, file_deleted.delete_reason) == (
        WebhookEventKind.FILE_DELETED,
        "manual",
    )
    assert (file_deleted.episodes, len(file_deleted.file_paths)) == ((NEBEL,), 1)
    assert (restored.kind, restored.health_level) == (
        WebhookEventKind.HEALTH_RESTORED,
        HealthLevel.ERROR,
    )
    # A word of Radarr means nothing to Sonarr.
    assert sonarr_module.parse_webhook({"eventType": "MovieAdded"}).kind is (
        WebhookEventKind.UNKNOWN
    )


# ------------------------------------------------------- the webhook in the service


async def test_the_webhooks_entered_in_radarr(radarr_api: FakeArr, radarr: Radarr) -> None:
    radarr_api.serve("GET", "/notification", "notification")

    filmarr, other = await radarr.webhooks()

    # The Discord notification next to them is no webhook and is left out.
    assert filmarr == WebhookRegistration(
        id=3,
        name="Filmarr",
        url=HOOK_URL,
        method="POST",
        events=DEFAULT_WEBHOOK_EVENTS - {WebhookEventKind.IMPORT_COMPLETE},
        username="filmarr",
        has_password=True,
        header_names=("X-Filmarr-Token",),
    )
    assert (other.id, other.name, other.method) == (4, "Jellyfin aktualisieren", "PUT")
    assert other.url == "http://jellyfin-hook:9000/refresh"
    assert other.events == {WebhookEventKind.IMPORT, WebhookEventKind.RENAME}
    assert (other.username, other.has_password, other.header_names) == (None, False, ())
    shown = filmarr.model_dump_json() + other.model_dump_json()
    assert "not-for" not in shown
    assert "****" not in shown


async def test_entering_a_webhook_in_radarr(radarr_api: FakeArr, radarr: Radarr) -> None:
    created = fixture(ServiceKind.RADARR, "notification_created")
    radarr_api.on("POST", "/notification", created, status=201)
    spec = WebhookSpec(
        name="Filmarr",
        url=HOOK_URL,
        username="filmarr",
        password=SecretStr("webhook-password-0123456789"),
        headers={"X-Filmarr-Token": SecretStr("webhook-token-0123456789")},
    )

    entry = await radarr.create_webhook(spec)

    # Radarr calls the address before it saves the entry, and that can take a while.
    assert radarr_api.query() == {}
    assert radarr_api.read_timeout() == 120.0
    assert radarr_api.body() == {
        "name": "Filmarr",
        "implementation": "Webhook",
        "configContract": "WebhookSettings",
        "tags": [],
        "fields": [
            {"name": "url", "value": HOOK_URL},
            {"name": "method", "value": 1},
            {"name": "username", "value": "filmarr"},
            {"name": "password", "value": "webhook-password-0123456789"},
            {
                "name": "headers",
                "value": [{"key": "X-Filmarr-Token", "value": "webhook-token-0123456789"}],
            },
        ],
        "onGrab": True,
        "onDownload": True,
        "onUpgrade": True,
        "onRename": False,
        "onMovieAdded": True,
        "onMovieDelete": True,
        "onMovieFileDelete": True,
        "onMovieFileDeleteForUpgrade": True,
        "onHealthIssue": True,
        "includeHealthWarnings": True,
        "onHealthRestored": True,
        "onApplicationUpdate": False,
        "onManualInteractionRequired": True,
    }
    assert (entry.id, entry.name, entry.url, entry.has_password) == (5, "Filmarr", HOOK_URL, True)
    assert "webhook-password" not in repr(spec)
    assert "webhook-token" not in repr(spec)


async def test_entering_a_webhook_without_the_test_call(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    created = fixture(ServiceKind.RADARR, "notification_created")
    radarr_api.on("POST", "/notification", created, status=201)
    spec = WebhookSpec(name="Filmarr", url=HOOK_URL, events=frozenset({WebhookEventKind.GRAB}))

    await radarr.create_webhook(spec, test=False)

    body = radarr_api.body()
    assert radarr_api.query() == {"forceSave": "true"}
    assert body["fields"] == [
        {"name": "url", "value": HOOK_URL},
        {"name": "method", "value": 1},
        {"name": "username", "value": ""},
        {"name": "password", "value": ""},
    ]
    assert [name for name, on in body.items() if on is True] == ["onGrab"]


async def test_a_webhook_radarr_cannot_reach_is_refused_without_showing_the_token(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    said = "Unable to post to webhook: Connection refused, sent X-Filmarr-Token: hook-token-55555"
    radarr_api.on(
        "POST", "/notification", [{"propertyName": "Url", "errorMessage": said}], status=400
    )
    spec = WebhookSpec(
        name="Filmarr", url=HOOK_URL, headers={"X-Filmarr-Token": SecretStr("hook-token-55555")}
    )

    with pytest.raises(IntegrationResponseError) as error:
        await radarr.create_webhook(spec)

    assert error.value.status_code == 400
    assert str(error.value).startswith("Radarr 4K: Unable to post to webhook: Connection refused")
    assert "hook-token-55555" not in str(error.value)


async def test_removing_a_webhook_and_a_list_of_the_wrong_shape(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    radarr_api.on("DELETE", "/notification/5")
    radarr_api.on("GET", "/notification", {"records": []})

    await radarr.delete_webhook(5)

    assert (radarr_api.last.method, radarr_api.last.url.path) == (
        "DELETE",
        "/radarr/api/v3/notification/5",
    )
    with pytest.raises(IntegrationResponseError, match=r"unexpected answer \(notifications\)"):
        await radarr.webhooks()


async def test_a_webhook_in_sonarr_has_the_switches_of_sonarr(
    sonarr_api: FakeArr, sonarr: Sonarr
) -> None:
    sonarr_api.serve("GET", "/notification", "notification")
    created = fixture(ServiceKind.SONARR, "notification_created")
    sonarr_api.on("POST", "/notification", created, status=201)

    (found,) = await sonarr.webhooks()
    entry = await sonarr.create_webhook(WebhookSpec(name="Filmarr", url="http://filmarr:8586/hook"))

    assert (found.id, found.events, found.header_names) == (3, DEFAULT_WEBHOOK_EVENTS, ())
    assert entry.id == 6
    body = sonarr_api.body()
    assert {name: on for name, on in body.items() if isinstance(on, bool)} == {
        "onGrab": True,
        "onDownload": True,
        "onUpgrade": True,
        "onImportComplete": True,
        "onRename": False,
        "onSeriesAdd": True,
        "onSeriesDelete": True,
        "onEpisodeFileDelete": True,
        "onEpisodeFileDeleteForUpgrade": True,
        "onHealthIssue": True,
        "includeHealthWarnings": True,
        "onHealthRestored": True,
        "onApplicationUpdate": False,
        "onManualInteractionRequired": True,
    }
