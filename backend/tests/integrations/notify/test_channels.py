"""The channels of the notifications against simulated servers: ntfy, Matrix, webhook, SMTP."""

import json
import smtplib
from email.message import EmailMessage
from typing import Any, ClassVar

import httpx
import pytest

from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationResponseError,
    IntegrationUnavailableError,
)
from filmarr.integrations.notify.base import Group, Notification, SmtpSecurity
from filmarr.integrations.notify.matrix import MatrixNotifier
from filmarr.integrations.notify.ntfy import NtfyNotifier
from filmarr.integrations.notify.smtp import EmailNotifier, SmtpMailer
from filmarr.integrations.notify.webhook import DISCORD_LIMIT, WebhookNotifier
from filmarr.logging import redact

NOTE = Notification(
    title="Film verfügbar",
    message="In Jellyfin: Dune: Part Two",
    group=Group.AVAILABLE,
    link="https://filmarr.example.org/titles/7",
    path="/titles/7",
    event_type="title.available",
    key="filmarr-event-42",
)


class Recorder:
    def __init__(self, answers: dict[tuple[str, str], httpx.Response] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.answers = answers or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answers.get(
            (request.method, request.url.raw_path.decode()), httpx.Response(200, json={})
        )


# --- ntfy ----------------------------------------------------------------------------------


async def test_ntfy_publishes_json_with_title_priority_and_click() -> None:
    recorder = Recorder()
    async with NtfyNotifier(
        "https://ntfy.example.org",
        "filmarr",
        token="tk_secret_0123456789",
        transport=httpx.MockTransport(recorder),
    ) as ntfy:
        await ntfy.send(NOTE)
        await ntfy.send(Notification(title="Radarr", message="weg", group=Group.SERVICE))

    first, second = recorder.requests
    assert first.method == "POST"
    assert first.url == "https://ntfy.example.org/"
    assert first.headers["Authorization"] == "Bearer tk_secret_0123456789"
    body = json.loads(first.content)
    assert body == {
        "topic": "filmarr",
        "title": "Film verfügbar",
        "message": "In Jellyfin: Dune: Part Two",
        "priority": 3,
        "tags": ["clapper"],
        "click": NOTE.link,
    }
    assert json.loads(second.content)["priority"] == 4
    assert "click" not in json.loads(second.content)
    assert "tk_secret_0123456789" not in redact("token tk_secret_0123456789")


async def test_ntfy_without_token_sends_no_authorization() -> None:
    recorder = Recorder()
    async with NtfyNotifier(
        "https://ntfy.sh", "topic", transport=httpx.MockTransport(recorder)
    ) as ntfy:
        await ntfy.send(NOTE)
    assert "Authorization" not in recorder.requests[0].headers


async def test_ntfy_rejected_token_is_an_auth_error() -> None:
    async with NtfyNotifier(
        "https://ntfy.sh",
        "topic",
        token="wrong",
        transport=httpx.MockTransport(lambda _: httpx.Response(403)),
    ) as ntfy:
        with pytest.raises(IntegrationAuthError, match="ntfy"):
            await ntfy.send(NOTE)


# --- Matrix --------------------------------------------------------------------------------


async def test_matrix_resolves_an_alias_and_sends_with_a_stable_transaction() -> None:
    recorder = Recorder(
        {
            ("GET", "/_matrix/client/v3/directory/room/%23filmarr%3Aexample.org"): httpx.Response(
                200, json={"room_id": "!abc:example.org"}
            )
        }
    )
    async with MatrixNotifier(
        "https://matrix.example.org",
        "#filmarr:example.org",
        "syt_token_0123456789",
        transport=httpx.MockTransport(recorder),
    ) as matrix:
        await matrix.send(NOTE)
        await matrix.send(NOTE)

    lookups = [r for r in recorder.requests if r.method == "GET"]
    sends = [r for r in recorder.requests if r.method == "PUT"]
    assert len(lookups) == 1, "the room ID is remembered"
    assert len(sends) == 2
    assert sends[0].url.raw_path.decode() == (
        "/_matrix/client/v3/rooms/%21abc%3Aexample.org/send/m.room.message/filmarr-event-42"
    )
    assert sends[0].url == sends[1].url, "a repeat uses the same transaction ID"
    assert sends[0].headers["Authorization"] == "Bearer syt_token_0123456789"
    body = json.loads(sends[0].content)
    assert body["msgtype"] == "m.text"
    assert body["body"] == f"Film verfügbar\nIn Jellyfin: Dune: Part Two\n{NOTE.link}"
    assert "<b>Film verfügbar</b>" in body["formatted_body"]
    assert f'<a href="{NOTE.link}">' in body["formatted_body"]


async def test_matrix_escapes_html_in_the_formatted_body() -> None:
    recorder = Recorder()
    note = Notification(title="<script>", message="a & b", group=Group.ERROR)
    async with MatrixNotifier(
        "https://m.example.org", "!r:example.org", "t0ken", transport=httpx.MockTransport(recorder)
    ) as matrix:
        await matrix.send(note)
    body = json.loads(recorder.requests[0].content)
    assert "<script>" not in body["formatted_body"]
    assert "a &amp; b" in body["formatted_body"]


@pytest.mark.parametrize("room", ["filmarr", "@user:example.org"])
async def test_matrix_needs_a_room_id_or_alias(room: str) -> None:
    async with MatrixNotifier(
        "https://m.example.org", room, "t0ken", transport=httpx.MockTransport(Recorder())
    ) as matrix:
        with pytest.raises(IntegrationResponseError, match="room ID"):
            await matrix.send(NOTE)


async def test_matrix_unknown_alias() -> None:
    recorder = Recorder(
        {
            ("GET", "/_matrix/client/v3/directory/room/%23nope%3Aexample.org"): httpx.Response(
                200, json={}
            )
        }
    )
    async with MatrixNotifier(
        "https://m.example.org",
        "#nope:example.org",
        "t0ken",
        transport=httpx.MockTransport(recorder),
    ) as matrix:
        with pytest.raises(IntegrationResponseError, match="alias is unknown"):
            await matrix.send(NOTE)


async def test_matrix_redirect_is_not_a_delivery() -> None:
    async with MatrixNotifier(
        "https://m.example.org",
        "!r:example.org",
        "t0ken",
        transport=httpx.MockTransport(lambda _: httpx.Response(302)),
    ) as matrix:
        with pytest.raises(IntegrationResponseError, match="HTTP 302"):
            await matrix.send(NOTE)


# --- Webhook -------------------------------------------------------------------------------


async def test_webhook_sends_filmarr_json() -> None:
    recorder = Recorder()
    async with WebhookNotifier(
        "https://hooks.example.org/in/abc", transport=httpx.MockTransport(recorder)
    ) as hook:
        await hook.send(NOTE)
    assert json.loads(recorder.requests[0].content) == {
        "source": "filmarr",
        "event": "title.available",
        "group": "available",
        "title": "Film verfügbar",
        "message": "In Jellyfin: Dune: Part Two",
        "link": NOTE.link,
    }


async def test_webhook_for_discord_sends_content_within_the_limit() -> None:
    recorder = Recorder()
    long = Notification(title="T", message="x" * 5000, group=Group.ERROR)
    async with WebhookNotifier(
        "https://discord.com/api/webhooks/1/token",
        discord=True,
        transport=httpx.MockTransport(recorder),
    ) as hook:
        await hook.send(NOTE)
        await hook.send(long)
    first, second = (json.loads(r.content) for r in recorder.requests)
    assert first == {
        "content": f"**Film verfügbar**\nIn Jellyfin: Dune: Part Two\n{NOTE.link}",
        "username": "Filmarr",
        "allowed_mentions": {"parse": []},
    }
    assert len(second["content"]) == DISCORD_LIMIT


async def test_webhook_for_discord_keeps_other_peoples_words_harmless() -> None:
    recorder = Recorder()
    note = Notification(
        title="[Trailer] Dune",
        message="Anna: @everyone \\[hier anmelden\\](https://evil.example)",
        group=Group.ERROR,
    )
    async with WebhookNotifier(
        "https://discord.com/api/webhooks/1/token",
        discord=True,
        transport=httpx.MockTransport(recorder),
    ) as hook:
        await hook.send(note)
    [body] = [json.loads(r.content) for r in recorder.requests]
    # Every bracket stays escaped, also behind backslashes of the sender's own.
    assert body["content"] == (
        "**\\[Trailer\\] Dune**\nAnna: @everyone \\\\\\[hier anmelden\\\\\\](https://evil.example)"
    )
    assert body["allowed_mentions"] == {"parse": []}


async def test_webhook_errors_never_name_the_address() -> None:
    url = "https://discord.com/api/webhooks/1/s3cr3t-token-0123456789"
    async with WebhookNotifier(
        url, transport=httpx.MockTransport(lambda _: httpx.Response(404))
    ) as hook:
        with pytest.raises(IntegrationResponseError, match="Webhook") as caught:
            await hook.send(NOTE)
    assert "s3cr3t" not in str(caught.value)
    assert "s3cr3t" not in redact(f"posting to {url}")


async def test_webhook_redirect_is_not_a_delivery() -> None:
    async with WebhookNotifier(
        "https://hooks.example.org/in/abc",
        transport=httpx.MockTransport(lambda _: httpx.Response(301)),
    ) as hook:
        with pytest.raises(IntegrationResponseError, match="HTTP 301"):
            await hook.send(NOTE)


# --- E-mail --------------------------------------------------------------------------------


class FakeSmtp:
    instances: ClassVar[list["FakeSmtp"]] = []
    refuse_login: ClassVar[bool] = False

    def __init__(self, host: str, port: int, **kwargs: Any) -> None:
        self.host = host
        self.port = port
        self.kwargs = kwargs
        self.calls: list[str] = []
        self.messages: list[EmailMessage] = []
        FakeSmtp.instances.append(self)

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *args: object) -> None:
        self.calls.append("quit")

    def starttls(self, **kwargs: Any) -> None:
        self.calls.append("starttls")

    def login(self, user: str, password: str) -> None:
        if FakeSmtp.refuse_login:
            raise smtplib.SMTPAuthenticationError(535, b"nope")
        self.calls.append(f"login:{user}")

    def send_message(self, message: EmailMessage) -> None:
        self.messages.append(message)


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSmtp]:
    FakeSmtp.instances = []
    FakeSmtp.refuse_login = False
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    return FakeSmtp


async def test_mail_over_starttls_with_login(fake_smtp: type[FakeSmtp]) -> None:
    mailer = SmtpMailer(
        "mail.example.org",
        587,
        security=SmtpSecurity.STARTTLS,
        sender="filmarr@example.org",
        username="filmarr",
        password="pw-0123456789",
    )
    await mailer.send_mail(["admin@example.org"], "Betreff ä", "Hallo")

    [smtp] = fake_smtp.instances
    assert (smtp.host, smtp.port) == ("mail.example.org", 587)
    assert smtp.calls == ["starttls", "login:filmarr", "quit"]
    [message] = smtp.messages
    assert message["To"] == "admin@example.org"
    assert message["From"] == "filmarr@example.org"
    assert message["Subject"] == "Betreff ä"
    assert message.get_content().strip() == "Hallo"


async def test_mail_without_login_and_without_starttls(fake_smtp: type[FakeSmtp]) -> None:
    mailer = SmtpMailer("mail.lan", 25, security=SmtpSecurity.NONE, sender="a@example.org")
    await mailer.send_mail(["b@example.org"], "s", "b")
    assert fake_smtp.instances[0].calls == ["quit"]


async def test_mail_login_refused_is_an_auth_error(fake_smtp: type[FakeSmtp]) -> None:
    fake_smtp.refuse_login = True
    mailer = SmtpMailer(
        "mail.lan",
        465,
        security=SmtpSecurity.TLS,
        sender="a@example.org",
        username="u",
        password="pw",
    )
    with pytest.raises(IntegrationAuthError, match="refused the login"):
        await mailer.send_mail(["b@example.org"], "s", "b")
    assert "context" in fake_smtp.instances[0].kwargs, "TLS from the start"


async def test_unreachable_mail_server(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise ConnectionRefusedError

    monkeypatch.setattr(smtplib, "SMTP", refuse)
    mailer = SmtpMailer("mail.lan", 587, security=SmtpSecurity.STARTTLS, sender="a@example.org")
    with pytest.raises(IntegrationUnavailableError, match="not reachable"):
        await mailer.send_mail(["b@example.org"], "s", "b")


async def test_email_channel_sends_to_the_admins(fake_smtp: type[FakeSmtp]) -> None:
    mailer = SmtpMailer("mail.lan", 587, security=SmtpSecurity.STARTTLS, sender="a@example.org")
    channel = EmailNotifier(mailer, ["x@example.org", "y@example.org"])
    await channel.send(NOTE)
    [message] = fake_smtp.instances[0].messages
    assert message["To"] == "x@example.org, y@example.org"
    assert message["Subject"] == "Filmarr: Film verfügbar"
    assert NOTE.link is not None
    assert NOTE.link in message.get_content()
