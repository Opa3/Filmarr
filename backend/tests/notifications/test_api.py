"""The page of the notifications through ``/api/v1/notifications``, with the real channels.

No test talks to a real server: HTTP goes to ``httpx.MockTransport``, mail to a fake mailer.
"""

import asyncio
import json
from dataclasses import dataclass, field

import httpx
import pytest
from fastapi import FastAPI

from filmarr.channels import ChannelSet, channel_set
from filmarr.core.events import record
from filmarr.core.notifications.dispatch import SEND_KIND
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.notifications import EmailSettings, VapidSettings
from filmarr.db.base import utcnow
from filmarr.db.models.jobs import JobSchedule, JobStatus
from filmarr.db.models.notifications import NotificationCursor
from filmarr.integrations.base import IntegrationUnavailableError
from filmarr.integrations.notify.webpush import VapidKeys
from filmarr.jobs import JobQueue, JobRegistry
from filmarr.jobs.handlers import notify
from filmarr.jobs.handlers.notify import COLLECT_KIND
from filmarr.jobs.registry import JobContext, RetryLater
from tests.support import job_done

PUSH_ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc:def"
UA_PUBLIC = (
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
)
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
DEVICE = {"endpoint": PUSH_ENDPOINT, "keys": {"p256dh": UA_PUBLIC, "auth": AUTH}, "device": "Handy"}


@dataclass
class Network:
    """Answers every HTTP request of the channels with ``status`` and keeps the requests."""

    status: int = 200
    requests: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json={"event_id": "$1", "room_id": "!r:x"})


@dataclass
class FakeMailer:
    sent: list[tuple[list[str], str, str]]
    fail: bool = False

    async def send_mail(self, to: list[str], subject: str, body: str) -> None:
        if self.fail:
            raise IntegrationUnavailableError("smtp: connection refused")
        self.sent.append((to, subject, body))


@dataclass
class Mails:
    sent: list[tuple[list[str], str, str]] = field(default_factory=list)
    settings: list[EmailSettings] = field(default_factory=list)
    fail: bool = False

    def __call__(self, settings: EmailSettings) -> FakeMailer:
        self.settings.append(settings)
        return FakeMailer(self.sent, fail=self.fail)


def _channels(app: FastAPI) -> ChannelSet:
    channels: ChannelSet = app.state.context.service(channel_set)
    return channels


def _store(app: FastAPI) -> SettingsStore:
    store: SettingsStore = app.state.settings_store
    return store


@pytest.fixture
def network(app: FastAPI) -> Network:
    network = Network()
    _channels(app).tools.transport = httpx.MockTransport(network)
    return network


@pytest.fixture
def mails(app: FastAPI) -> Mails:
    mails = Mails()
    _channels(app).tools.mailer = mails
    return mails


# --- Channels ------------------------------------------------------------------------------


async def test_the_channels_start_switched_off(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/notifications/channels")

    assert response.status_code == 200
    channels = response.json()
    assert [channel["name"] for channel in channels] == [
        "push",
        "email",
        "matrix",
        "ntfy",
        "webhook",
    ]
    for channel in channels:
        assert channel["enabled"] is False
        assert channel["groups"] == [
            "available",
            "approval",
            "attention",
            "service",
            "error",
            "summary",
        ]
    unready = {channel["name"]: channel["unready"] for channel in channels}
    assert unready == {
        "push": ["devices"],
        "email": ["host", "sender", "to"],
        "matrix": ["homeserver_url", "room", "access_token"],
        "ntfy": ["topic"],
        "webhook": ["url"],
    }


async def test_groups_are_chosen_per_channel(client: httpx.AsyncClient) -> None:
    changed = await client.patch(
        "/api/v1/settings/ntfy", json={"groups": ["activity", "error", "error"]}
    )
    refused = await client.patch("/api/v1/settings/ntfy", json={"groups": ["test"]})
    unknown = await client.patch("/api/v1/settings/matrix", json={"groups": ["everything"]})

    assert changed.status_code == 200
    assert changed.json()["groups"] == ["error", "activity"]
    assert refused.status_code == 422
    assert unknown.status_code == 422


async def test_mail_addresses_are_checked(client: httpx.AsyncClient) -> None:
    fine = await client.patch(
        "/api/v1/settings/email",
        json={"sender": "filmarr@example.org", "to": "a@example.org, b@example.org"},
    )
    broken = await client.patch("/api/v1/settings/email", json={"to": "a@example.org, nope"})

    assert fine.status_code == 200
    assert fine.json()["to"] == "a@example.org, b@example.org"
    assert broken.status_code == 422


async def test_secrets_of_the_channels_are_not_shown(client: httpx.AsyncClient) -> None:
    await client.patch(
        "/api/v1/settings/webhook", json={"url": "https://discord.com/api/webhooks/1/geheim"}
    )

    webhook = (await client.get("/api/v1/settings/webhook")).json()

    assert webhook["url_set"] is True
    assert "url" not in webhook
    assert "geheim" not in json.dumps((await client.get("/api/v1/settings")).json())


async def test_the_test_message_uses_the_values_of_the_form(
    app: FastAPI, client: httpx.AsyncClient, network: Network
) -> None:
    await client.patch("/api/v1/settings/general", json={"public_url": "https://filmarr.example"})

    response = await client.post(
        "/api/v1/notifications/channels/ntfy/test",
        json={"url": "https://ntfy.example.org", "topic": "filme", "token": "tk_123"},
    )

    assert response.json() == {"ok": True, "message": "ntfy: test message sent"}
    [request] = network.requests
    assert str(request.url) == "https://ntfy.example.org/"
    assert request.headers["authorization"] == "Bearer tk_123"
    sent = json.loads(request.content)
    assert sent["topic"] == "filme"
    assert sent["title"] == "Testnachricht von Filmarr"
    assert sent["click"] == "https://filmarr.example/settings/notifications"
    # Nothing was saved, and the channel stays off.
    ntfy = (await client.get("/api/v1/settings/ntfy")).json()
    assert ntfy["topic"] == ""
    assert ntfy["enabled"] is False


async def test_a_saved_secret_is_used_when_the_form_leaves_it_out(
    client: httpx.AsyncClient, network: Network
) -> None:
    await client.patch(
        "/api/v1/settings/webhook",
        json={"url": "https://discord.com/api/webhooks/1/geheim", "format": "discord"},
    )

    response = await client.post("/api/v1/notifications/channels/webhook/test", json={})

    assert response.json()["ok"] is True
    [request] = network.requests
    assert str(request.url) == "https://discord.com/api/webhooks/1/geheim"
    assert json.loads(request.content)["username"] == "Filmarr"


async def test_a_test_says_what_is_missing_or_what_went_wrong(
    client: httpx.AsyncClient, network: Network, mails: Mails
) -> None:
    incomplete = await client.post("/api/v1/notifications/channels/matrix/test", json={})
    network.status = 401
    refused = await client.post("/api/v1/notifications/channels/ntfy/test", json={"topic": "filme"})
    mails.fail = True
    unreachable = await client.post(
        "/api/v1/notifications/channels/email/test",
        json={"host": "mail.example.org", "sender": "f@example.org", "to": "a@example.org"},
    )

    assert incomplete.json() == {
        "ok": False,
        "message": "matrix: not filled in: homeserver_url, room, access_token",
    }
    assert refused.json()["ok"] is False
    assert "401" in refused.json()["message"]
    assert unreachable.json() == {"ok": False, "message": "smtp: connection refused"}


async def test_the_test_mail_goes_to_every_address(client: httpx.AsyncClient, mails: Mails) -> None:
    await client.patch("/api/v1/settings/notifications", json={"language": "en"})

    response = await client.post(
        "/api/v1/notifications/channels/email/test",
        json={
            "host": "mail.example.org",
            "port": 465,
            "security": "tls",
            "sender": "filmarr@example.org",
            "to": "a@example.org, b@example.org",
        },
    )

    assert response.json() == {"ok": True, "message": "email: test message sent"}
    [(to, subject, body)] = mails.sent
    assert to == ["a@example.org", "b@example.org"]
    assert subject == "Filmarr: Test message from Filmarr"
    assert "Filmarr" in body
    [settings] = mails.settings
    assert (settings.port, settings.security) == (465, "tls")


async def test_unknown_channels_and_broken_values(client: httpx.AsyncClient) -> None:
    unknown = await client.post("/api/v1/notifications/channels/fax/test", json={})
    broken = await client.post("/api/v1/notifications/channels/email/test", json={"port": "many"})
    stranger = await client.post(
        "/api/v1/notifications/channels/email/test", json={"colour": "blue"}
    )

    assert unknown.status_code == 404
    assert broken.status_code == 422
    assert broken.json()["detail"][0]["loc"] == ["body", "port"]
    assert stranger.status_code == 422


# --- Events and log ------------------------------------------------------------------------


async def test_the_events_that_can_be_reported(client: httpx.AsyncClient) -> None:
    events = {
        event["event_type"]: event
        for event in (await client.get("/api/v1/notifications/events")).json()
    }

    assert events["job.failed"] == {
        "event_type": "job.failed",
        "group": "error",
        "title_de": "Aufgabe fehlgeschlagen",
        "title_en": "Task failed",
    }
    assert events["connection.down"]["group"] == "service"
    assert events["connection.up"]["group"] == "service"


async def _event(app: FastAPI, event_type: str, message: str) -> int:
    async with app.state.session_factory() as session:
        event = record(session, event_type, message)
        await session.commit()
        return event.id


async def _send(app: FastAPI, event_id: int) -> JobStatus:
    queue: JobQueue = app.state.jobs
    # One attempt: the retries of the queue are tested with the queue.
    job = await queue.enqueue(SEND_KIND, {"event_id": event_id}, max_attempts=1)
    return (await job_done(queue, job.id)).status


async def test_a_wanted_event_is_sent_and_logged(
    app: FastAPI, client: httpx.AsyncClient, network: Network
) -> None:
    await client.patch(
        "/api/v1/settings/ntfy", json={"enabled": True, "topic": "filme", "groups": ["service"]}
    )
    await client.patch("/api/v1/settings/webhook", json={"enabled": True, "groups": ["service"]})
    event_id = await _event(app, "connection.down", "Radarr antwortet nicht: timeout")

    assert await _send(app, event_id) == JobStatus.FAILED  # the webhook has no address

    [request] = network.requests
    sent = json.loads(request.content)
    assert sent["title"] == "Dienst ausgefallen"
    assert sent["message"] == "Radarr antwortet nicht: timeout"
    assert "click" not in sent, "without Filmarr's own address there is no link"

    log = (await client.get("/api/v1/notifications/deliveries")).json()
    assert {(row["channel"], row["status"]) for row in log} == {
        ("ntfy", "sent"),
        ("webhook", "failed"),
    }
    failed = (await client.get("/api/v1/notifications/deliveries?status=failed")).json()
    [row] = failed
    assert row["error"] == "webhook: not filled in: url"
    assert row["event_type"] == "connection.down"
    assert row["recipient"] == "admins"
    assert row["title"] == "Dienst ausgefallen"
    assert (await client.get("/api/v1/notifications/deliveries?limit=1&offset=5")).json() == []


async def test_the_log_refuses_unknown_filters(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/notifications/deliveries?status=lost")

    assert response.status_code == 422


# --- Web Push ------------------------------------------------------------------------------


async def test_the_key_pair_is_created_once_and_its_private_half_stays_inside(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    first = (await client.get("/api/v1/notifications/push")).json()
    second = (await client.get("/api/v1/notifications/push")).json()

    assert first == {"public_key": first["public_key"], "devices": []}
    assert second["public_key"] == first["public_key"]
    stored = _store(app).get(VapidSettings)
    assert stored.private_key is not None
    private = stored.private_key.get_secret_value()
    assert VapidKeys.from_private(private).public_key == first["public_key"]
    assert (await client.get("/api/v1/settings/vapid")).status_code == 404
    assert "vapid" not in (await client.get("/api/v1/settings")).json()
    assert private not in json.dumps((await client.get("/api/v1/settings")).json())


async def test_devices_are_subscribed_renewed_and_removed(client: httpx.AsyncClient) -> None:
    added = await client.post("/api/v1/notifications/push/devices", json=DEVICE)
    again = await client.post(
        "/api/v1/notifications/push/devices", json={**DEVICE, "device": "  Laptop  "}
    )

    assert added.status_code == 201
    assert again.json()["id"] == added.json()["id"]
    [device] = (await client.get("/api/v1/notifications/push")).json()["devices"]
    assert device["device"] == "Laptop"
    assert device["endpoint"] == PUSH_ENDPOINT
    assert device["login"]
    channels = (await client.get("/api/v1/notifications/channels")).json()
    assert channels[0] == {**channels[0], "name": "push", "unready": []}

    removed = await client.delete(f"/api/v1/notifications/push/devices/{device['id']}")
    missing = await client.delete(f"/api/v1/notifications/push/devices/{device['id']}")

    assert removed.status_code == 204
    assert missing.status_code == 404

    await client.post("/api/v1/notifications/push/devices", json=DEVICE)
    left = await client.post(
        "/api/v1/notifications/push/devices/remove", json={"endpoint": PUSH_ENDPOINT}
    )
    unknown = await client.post(
        "/api/v1/notifications/push/devices/remove", json={"endpoint": PUSH_ENDPOINT}
    )
    assert (left.status_code, unknown.status_code) == (204, 204)
    assert (await client.get("/api/v1/notifications/push")).json()["devices"] == []


@pytest.mark.parametrize(
    "subscription",
    [
        {**DEVICE, "endpoint": "https://192.168.1.10/push"},
        {**DEVICE, "endpoint": "http://fcm.googleapis.com/fcm/send/x"},
        {**DEVICE, "keys": {"p256dh": "abc", "auth": AUTH}},
    ],
)
async def test_only_known_push_services_are_subscribed(
    client: httpx.AsyncClient, subscription: dict[str, object]
) -> None:
    response = await client.post("/api/v1/notifications/push/devices", json=subscription)

    assert response.status_code == 422
    assert (await client.get("/api/v1/notifications/push")).json()["devices"] == []


async def test_a_push_test_reaches_every_device(
    client: httpx.AsyncClient, network: Network
) -> None:
    nothing = await client.post("/api/v1/notifications/channels/push/test", json={})
    await client.post("/api/v1/notifications/push/devices", json=DEVICE)
    network.status = 201

    response = await client.post("/api/v1/notifications/channels/push/test", json={})

    assert nothing.json() == {"ok": False, "message": "push: no device subscribed"}
    assert response.json() == {"ok": True, "message": "push: sent to 1 of 1 devices"}
    [request] = network.requests
    assert str(request.url) == PUSH_ENDPOINT
    assert request.headers["urgency"] == "normal"
    [device] = (await client.get("/api/v1/notifications/push")).json()["devices"]
    assert device["last_success_at"] is not None


async def test_a_device_that_left_is_forgotten(
    app: FastAPI, client: httpx.AsyncClient, network: Network
) -> None:
    await client.post("/api/v1/notifications/push/devices", json=DEVICE)
    await client.patch("/api/v1/settings/push", json={"enabled": True})
    network.status = 410
    event_id = await _event(app, "job.failed", "Aufgabe x ist fehlgeschlagen")

    assert await _send(app, event_id) == JobStatus.SUCCEEDED

    [request] = network.requests
    assert request.headers["urgency"] == "high", "errors wake the phone"
    assert (await client.get("/api/v1/notifications/push")).json()["devices"] == []
    [row] = (await client.get("/api/v1/notifications/deliveries")).json()
    assert (row["channel"], row["status"], row["device"]) == ("push", "gone", None)
    assert row["recipient"].startswith("device:")


async def test_a_device_that_does_not_answer_is_kept_and_tried_again(
    app: FastAPI, client: httpx.AsyncClient, network: Network
) -> None:
    await client.post("/api/v1/notifications/push/devices", json=DEVICE)
    await client.patch("/api/v1/settings/push", json={"enabled": True})
    network.status = 503
    event_id = await _event(app, "connection.down", "Sonarr antwortet nicht")

    assert await _send(app, event_id) == JobStatus.FAILED

    [device] = (await client.get("/api/v1/notifications/push")).json()["devices"]
    assert device["last_error"]
    [row] = (await client.get("/api/v1/notifications/deliveries?status=failed")).json()
    assert row["device"] == "Handy"
    assert row["attempts"] == 1


# --- The loop ------------------------------------------------------------------------------


async def test_the_history_is_read_from_the_start_of_filmarr(app: FastAPI) -> None:
    queue: JobQueue = app.state.jobs

    async def looked() -> bool:
        async with app.state.session_factory() as session:
            cursor = await session.get(NotificationCursor, "events")
        jobs = await queue.list(kind="notify.collect")
        return cursor is not None and [job.status for job in jobs] == [JobStatus.QUEUED]

    async with asyncio.timeout(5):
        while not await looked():  # noqa: ASYNC110 - the worker of the app writes it
            await asyncio.sleep(0.01)

    [job] = await queue.list(kind="notify.collect")
    assert job.attempts == 0, "coming back does not use up an attempt"


async def test_switching_the_schedule_off_stops_the_loop(app: FastAPI) -> None:
    registry = JobRegistry()
    notify.register(registry, app.state.context)
    collect = registry.require(COLLECT_KIND).handler
    job = JobContext(job_id=1, kind=COLLECT_KIND, payload={}, attempt=1, max_attempts=3)

    with pytest.raises(RetryLater):
        await collect(job)
    async with app.state.session_factory() as session:
        await session.merge(JobSchedule(name=COLLECT_KIND, next_run_at=utcnow(), enabled=False))
        await session.commit()

    assert await collect(job) == {"queued": 0, "stopped": "schedule switched off"}
