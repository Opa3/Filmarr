"""``filmarr.connections``: the one place that builds adapters, checks services, takes webhooks."""

from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.connections import Connections, NoConnectionError
from filmarr.core.connections.hooks import IncomingWebhook
from filmarr.core.connections.state import CHECK_EVERY
from filmarr.core.connections.store import (
    ConnectionChanges,
    ConnectionDraft,
    create_connection,
    draft_config,
    update_connection,
    webhook_secret,
)
from filmarr.core.crypto import SecretCipher
from filmarr.db.base import utcnow
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.events import Event
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import MovieManager, WebhookEvent, WebhookEventKind
from filmarr.integrations.registry import ADAPTER_MODULES
from tests.connections.support import FakeRadarr, cipher, radarr_draft
from tests.integrations.portal.fake_seerr import API_KEY as SEERR_KEY
from tests.integrations.portal.fake_seerr import FakeSeerr, FakeWebhookSettings
from tests.integrations.portal.fake_seerr import fixture as seerr_fixture


@pytest.fixture
def secrets() -> SecretCipher:
    return cipher()


@pytest.fixture
def fake() -> FakeRadarr:
    return FakeRadarr()


@pytest.fixture
def connections(
    session_factory: async_sessionmaker[AsyncSession], secrets: SecretCipher, fake: FakeRadarr
) -> Connections:
    service = Connections(session_factory, secrets)
    service.use_transport(ServiceKind.RADARR, fake.transport)
    return service


@pytest.fixture
async def radarr(
    session_factory: async_sessionmaker[AsyncSession], secrets: SecretCipher
) -> AsyncIterator[int]:
    async with session_factory() as session:
        connection = await create_connection(session, secrets, radarr_draft())
        await session.commit()
        yield connection.id


async def _row(session_factory: async_sessionmaker[AsyncSession], connection_id: int) -> Connection:
    async with session_factory() as session:
        row = await session.get(Connection, connection_id)
        assert row is not None
        return row


async def _change(
    session_factory: async_sessionmaker[AsyncSession],
    secrets: SecretCipher,
    connection_id: int,
    changes: ConnectionChanges,
) -> None:
    async with session_factory() as session:
        row = await session.get(Connection, connection_id)
        assert row is not None
        await update_connection(session, secrets, row, changes)
        await session.commit()


# ------------------------------------------------------------------- the active connection


@pytest.mark.usefixtures("radarr")
async def test_the_connection_of_a_kind_becomes_an_adapter(
    connections: Connections, fake: FakeRadarr
) -> None:
    config = await connections.require(ServiceKind.RADARR)

    async with connections.radarr() as radarr:
        assert radarr.kind is ServiceKind.RADARR
        movies: MovieManager = radarr
        assert movies is radarr
        status = await radarr.status()
        client: httpx.AsyncClient = radarr._client  # type: ignore[attr-defined]

    assert config.name == "Radarr"
    assert status.ok
    assert status.version == fake.version
    assert client.is_closed


async def test_without_a_connection_there_is_nothing_to_open(connections: Connections) -> None:
    assert await connections.config(ServiceKind.SONARR) is None
    with pytest.raises(NoConnectionError) as error:
        async with connections.sonarr():
            pass

    assert error.value.kind is ServiceKind.SONARR


async def test_a_switched_off_connection_is_not_handed_out(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    secrets: SecretCipher,
    radarr: int,
) -> None:
    await _change(session_factory, secrets, radarr, ConnectionChanges(enabled=False))

    assert await connections.config(ServiceKind.RADARR) is None
    assert await connections.config_by_id(radarr) is None
    with pytest.raises(NoConnectionError):
        await connections.require(ServiceKind.RADARR)


# ------------------------------------------------------------------------------- checks


async def test_a_check_stores_state_version_and_errors(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    fake: FakeRadarr,
    radarr: int,
) -> None:
    assert await connections.check() == {"checked": 1, "down": 0, "up": 0}
    row = await _row(session_factory, radarr)
    assert (row.state, row.version, row.instance_name) == (
        ConnectionState.OK,
        fake.version,
        "Radarr",
    )

    fake.up = False
    later = utcnow() + CHECK_EVERY
    assert await connections.check(now=later) == {"checked": 1, "down": 1, "up": 0}
    row = await _row(session_factory, radarr)
    assert (row.state, row.failures, row.last_error) == (
        ConnectionState.DOWN,
        1,
        "Radarr: not reachable",
    )

    fake.up = True
    assert await connections.check(now=later + CHECK_EVERY) == {"checked": 1, "down": 0, "up": 1}


async def test_a_connection_that_is_not_due_is_left_alone(
    connections: Connections, fake: FakeRadarr, radarr: int
) -> None:
    await connections.check()

    assert await connections.check(now=utcnow() + timedelta(seconds=30)) == {
        "checked": 0,
        "down": 0,
        "up": 0,
    }
    # Asked for by name, it is checked at once.
    assert (await connections.check(radarr))["checked"] == 1
    assert fake.calls == 2


async def test_a_wrong_key_is_a_refusal(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    fake: FakeRadarr,
    radarr: int,
) -> None:
    fake.key = "another-key"

    status, outcome = await connections.check_now(radarr)

    assert outcome.state is ConnectionState.AUTH_FAILED
    assert status.auth_failed
    assert status.message == "Radarr: access denied (HTTP 401)"
    assert (await _row(session_factory, radarr)).state is ConnectionState.AUTH_FAILED


async def test_unreadable_credentials_are_a_refusal_without_asking_the_service(
    session_factory: async_sessionmaker[AsyncSession], fake: FakeRadarr, radarr: int
) -> None:
    other_key = Connections(session_factory, cipher())
    other_key.use_transport(ServiceKind.RADARR, fake.transport)

    await other_key.check()

    row = await _row(session_factory, radarr)
    assert row.state is ConnectionState.AUTH_FAILED
    assert row.last_error is not None and "enter them again" in row.last_error
    assert fake.calls == 0


async def test_a_kind_without_adapter_says_so(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    radarr: int,
) -> None:
    monkeypatch.setitem(ADAPTER_MODULES, ServiceKind.RADARR, "filmarr.integrations.not_there")

    await connections.check()

    row = await _row(session_factory, radarr)
    assert row.state is ConnectionState.NO_ADAPTER
    assert row.last_error == "Radarr: this version of Filmarr cannot talk to it yet"


async def test_a_switched_off_connection_is_not_checked(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    secrets: SecretCipher,
    fake: FakeRadarr,
    radarr: int,
) -> None:
    await _change(session_factory, secrets, radarr, ConnectionChanges(enabled=False))

    assert (await connections.check())["checked"] == 0
    assert (await connections.check(radarr))["checked"] == 0
    assert fake.calls == 0


async def test_testing_unsaved_values_stores_nothing(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    radarr: int,
) -> None:
    status, outcome = await connections.test(
        draft_config(radarr_draft(base_url="http://other:7878"))
    )

    assert status.ok
    assert outcome.state is ConnectionState.OK
    assert (await _row(session_factory, radarr)).state is ConnectionState.UNKNOWN
    async with session_factory() as session:
        assert (await session.scalars(select(Event.event_type))).all() == ["connection.created"]


# ------------------------------------------------------------------------------ webhooks


async def test_a_webhook_is_read_by_the_adapter_and_handed_on(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    secrets: SecretCipher,
    radarr: int,
) -> None:
    heard: list[IncomingWebhook] = []

    async def receiver(message: IncomingWebhook) -> None:
        heard.append(message)

    connections.webhooks.subscribe(receiver, ServiceKind.RADARR)
    secret = webhook_secret(await _row(session_factory, radarr), secrets)

    target = await connections.webhook_sender(ServiceKind.RADARR, f"Bearer {secret}")
    assert target is not None
    message = await connections.receive_webhook(
        target, {"eventType": "Test", "instanceName": "Radarr", "movie": {"id": 1}}
    )

    assert message is not None and heard == [message]
    assert message.connection_id == radarr
    assert isinstance(message.event, WebhookEvent)
    assert message.event.kind is WebhookEventKind.TEST
    assert (await _row(session_factory, radarr)).last_webhook_at == message.received_at


async def test_a_webhook_without_the_secret_has_no_sender(
    connections: Connections, radarr: int
) -> None:
    assert await connections.webhook_sender(ServiceKind.RADARR, "Bearer wrong") is None
    assert await connections.webhook_sender(ServiceKind.RADARR, None) is None
    assert await connections.webhook_sender(ServiceKind.SONARR, "Bearer wrong") is None
    # Prowlarr sends nothing Filmarr reads, whatever it carries.
    assert await connections.webhook_sender(ServiceKind.PROWLARR, "Bearer x") is None


async def test_webhooks_of_a_switched_off_connection_are_taken_but_not_handed_on(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    secrets: SecretCipher,
    radarr: int,
) -> None:
    heard: list[IncomingWebhook] = []

    async def receiver(message: IncomingWebhook) -> None:
        heard.append(message)

    connections.webhooks.subscribe(receiver)
    await _change(session_factory, secrets, radarr, ConnectionChanges(enabled=False))
    secret = webhook_secret(await _row(session_factory, radarr), secrets)

    target = await connections.webhook_sender(ServiceKind.RADARR, f"Bearer {secret}")
    assert target is not None
    assert await connections.receive_webhook(target, {"eventType": "Test"}) is None
    assert heard == []


@pytest.mark.usefixtures("radarr")
async def test_a_kind_without_connection_is_refused_for_every_secret(
    connections: Connections,
    session_factory: async_sessionmaker[AsyncSession],
    secrets: SecretCipher,
) -> None:
    async with session_factory() as session:
        jellyfin = await create_connection(
            session,
            secrets,
            ConnectionDraft(
                kind=ServiceKind.JELLYFIN, base_url="http://jellyfin:8096", api_key="j" * 32
            ),
        )
        await session.commit()
        secret = webhook_secret(jellyfin, secrets)

    assert await connections.webhook_sender(ServiceKind.SEERR, f"Bearer {secret}") is None
    assert await connections.webhook_sender(ServiceKind.JELLYFIN, f"Bearer {secret}") is not None


# ------------------------------------------------------------- entering the webhook


HOOK = "http://filmarr:8585/api/hooks/radarr"
HOOK_SECRET = "webhook-secret-of-the-install-tests"


async def test_the_webhook_is_entered_in_radarr_and_replaces_an_earlier_one(
    connections: Connections, fake: FakeRadarr
) -> None:
    fake.webhook("Filmarr", "http://old-address:8585/api/hooks/radarr")
    fake.webhook("Same address", HOOK)
    other = fake.webhook("Jellyfin aktualisieren", "http://jellyfin-hook:9000/refresh")

    result = await connections.install_webhook(draft_config(radarr_draft()), HOOK, HOOK_SECRET)

    assert result.ok, result.message
    assert result.message == "Radarr sends its webhooks to Filmarr now"
    kept, entered = fake.notifications
    assert kept == other
    assert entered["name"] == "Filmarr"
    assert fake.field(entered, "url") == HOOK
    assert fake.field(entered, "username") == "filmarr"
    assert fake.field(entered, "password") == HOOK_SECRET
    # Radarr tries the address before it saves the entry.
    assert fake.saved_unseen == [False]


async def test_radarr_that_cannot_reach_filmarr_refuses_the_webhook(
    connections: Connections, fake: FakeRadarr
) -> None:
    fake.refuse_webhooks = "Unable to post to webhook: Connection refused"

    result = await connections.install_webhook(draft_config(radarr_draft()), HOOK, HOOK_SECRET)

    assert not result.ok
    assert not result.in_use
    assert "Unable to post to webhook: Connection refused" in result.message
    assert HOOK_SECRET not in result.message
    assert fake.notifications == []


async def test_a_kind_without_adapter_gets_no_webhook(
    connections: Connections, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(ADAPTER_MODULES, ServiceKind.RADARR, "filmarr.integrations.not_there")

    result = await connections.install_webhook(draft_config(radarr_draft()), HOOK, HOOK_SECRET)

    assert not result.ok
    assert result.message == "Radarr: this version of Filmarr cannot talk to it yet"


def _seerr(
    connections: Connections, initial: dict[str, object] | None = None
) -> tuple[FakeWebhookSettings, ConnectionDraft]:
    seerr = FakeSeerr()
    settings = FakeWebhookSettings(
        seerr, stringifies=True, initial=initial or seerr_fixture("webhook_settings")
    )
    connections.use_transport(ServiceKind.SEERR, seerr.transport())
    draft = ConnectionDraft(
        kind=ServiceKind.SEERR, base_url="http://seerr:5055", api_key=SecretStr(SEERR_KEY)
    )
    return settings, draft


async def test_the_webhook_is_entered_in_seerr_with_the_secret_as_header(
    connections: Connections,
) -> None:
    settings, draft = _seerr(connections)
    hook = "http://filmarr:8585/api/hooks/seerr"

    result = await connections.install_webhook(draft_config(draft), hook, HOOK_SECRET)

    assert result.ok, result.message
    assert settings.enabled
    assert settings.options["webhookUrl"] == hook
    assert settings.options["authHeader"] == f"Bearer {HOOK_SECRET}"


async def test_seerr_whose_webhook_calls_elsewhere_is_only_taken_over_when_asked(
    connections: Connections,
) -> None:
    initial = seerr_fixture("webhook_settings")
    initial["enabled"] = True
    initial["options"]["webhookUrl"] = "https://hooks.example.test/notify"
    settings, draft = _seerr(connections, initial)
    hook = "http://filmarr:8585/api/hooks/seerr"

    refused = await connections.install_webhook(draft_config(draft), hook, HOOK_SECRET)
    taken = await connections.install_webhook(draft_config(draft), hook, HOOK_SECRET, replace=True)

    assert (refused.ok, refused.in_use) == (False, True)
    assert "hooks.example.test" in refused.message
    assert (taken.ok, taken.in_use) == (True, False)
    assert settings.options["webhookUrl"] == hook
