"""Who may send webhooks, and how they reach the receivers."""

import base64
from datetime import UTC, datetime

import pytest

from filmarr.core.connections.hooks import IncomingWebhook, WebhookHub, sender_is_authorized
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import WebhookEvent, WebhookEventKind

SECRET = "u7Xc-secret-of-the-webhook-tests"


def _basic(user: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


@pytest.mark.parametrize(
    "header",
    [
        f"Bearer {SECRET}",
        f"bearer   {SECRET} ",
        _basic("filmarr", SECRET),
        _basic("anybody", SECRET),
    ],
)
def test_the_secret_is_accepted_as_bearer_token_or_basic_password(header: str) -> None:
    assert sender_is_authorized(header, SECRET)


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        SECRET,
        f"Bearer {SECRET}x",
        "Bearer ",
        _basic(SECRET, "wrong"),
        "Basic not-base64!",
        f"Token {SECRET}",
    ],
)
def test_everything_else_is_refused(header: str | None) -> None:
    assert not sender_is_authorized(header, SECRET)


def test_an_empty_secret_lets_nobody_in() -> None:
    assert not sender_is_authorized("Bearer ", "")


def _message(kind: ServiceKind = ServiceKind.RADARR) -> IncomingWebhook:
    return IncomingWebhook(
        connection_id=1,
        kind=kind,
        event=WebhookEvent(kind=WebhookEventKind.TEST, event_type="Test"),
        received_at=datetime(2026, 12, 10, tzinfo=UTC),
    )


async def test_receivers_hear_about_the_kinds_they_asked_for() -> None:
    hub = WebhookHub()
    heard: list[str] = []

    async def radarr(message: IncomingWebhook) -> None:
        heard.append(f"radarr:{message.kind}")

    async def everything(message: IncomingWebhook) -> None:
        heard.append(f"all:{message.kind}")

    hub.subscribe(radarr, ServiceKind.RADARR)
    hub.subscribe(everything)

    assert await hub.dispatch(_message()) == 2
    assert await hub.dispatch(_message(ServiceKind.SONARR)) == 1
    assert heard == ["radarr:radarr", "all:radarr", "all:sonarr"]


async def test_a_failing_receiver_does_not_keep_the_others_from_hearing() -> None:
    hub = WebhookHub()
    heard: list[int] = []

    async def broken(_message: IncomingWebhook) -> None:
        raise RuntimeError("receiver is broken")

    async def fine(message: IncomingWebhook) -> None:
        heard.append(message.connection_id)

    hub.subscribe(broken)
    hub.subscribe(fine)

    assert await hub.dispatch(_message()) == 2
    assert heard == [1]


async def test_a_subscription_ends() -> None:
    hub = WebhookHub()
    heard: list[int] = []

    async def receiver(message: IncomingWebhook) -> None:
        heard.append(message.connection_id)

    unsubscribe = hub.subscribe(receiver)
    unsubscribe()
    unsubscribe()

    assert await hub.dispatch(_message()) == 0
    assert heard == []
