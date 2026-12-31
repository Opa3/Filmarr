"""Stored connections: one per kind, credentials encrypted, changes recorded."""

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.connections.kinds import KINDS, check_options, kind_info
from filmarr.core.connections.store import (
    ConnectionChanges,
    ConnectionDraft,
    ConnectionExistsError,
    InvalidConnectionError,
    UnreadableCredentialsError,
    changed_config,
    connection_of_kind,
    create_connection,
    delete_connection,
    draft_config,
    list_connections,
    renew_webhook_secret,
    to_config,
    update_connection,
    webhook_secret,
)
from filmarr.core.crypto import SecretCipher
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.db.models.events import Event
from filmarr.integrations.base import ServiceKind
from tests.connections.support import RADARR_KEY, cipher, radarr_draft

pytestmark = pytest.mark.usefixtures("session")


@pytest.fixture
def secrets() -> SecretCipher:
    return cipher()


async def _events(session: AsyncSession) -> list[tuple[str, str, str]]:
    rows = (await session.scalars(select(Event).order_by(Event.id))).all()
    return [(row.event_type, row.actor, row.message or "") for row in rows]


# ------------------------------------------------------------------------------- catalog


def test_the_catalog_knows_every_kind_once_in_the_order_of_the_page() -> None:
    assert [info.kind for info in KINDS] == [
        ServiceKind.SEERR,
        ServiceKind.RADARR,
        ServiceKind.SONARR,
        ServiceKind.SABNZBD,
        ServiceKind.QBITTORRENT,
        ServiceKind.PROWLARR,
        ServiceKind.JELLYFIN,
        ServiceKind.BAZARR,
        ServiceKind.TDARR,
    ]
    assert {info.kind: info.default_port for info in KINDS}[ServiceKind.BAZARR] == 6767
    assert {info.kind for info in KINDS if info.webhooks} == {
        ServiceKind.SEERR,
        ServiceKind.RADARR,
        ServiceKind.SONARR,
        ServiceKind.JELLYFIN,
    }


def test_categories_of_download_clients_are_cleaned_and_others_have_no_options() -> None:
    assert check_options(ServiceKind.SABNZBD, {}) == {"categories": []}
    assert check_options(
        ServiceKind.QBITTORRENT, {"categories": [" radarr ", "", "tv-sonarr", "Radarr"]}
    ) == {"categories": ["radarr", "tv-sonarr"]}
    assert check_options(ServiceKind.RADARR, {}) == {}
    assert kind_info(ServiceKind.RADARR).options.model_fields == {}


# -------------------------------------------------------------------------------- create


async def test_a_connection_is_stored_with_encrypted_credentials(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft(), actor="user:alex")
    await session.commit()

    assert connection.id == 1
    assert connection.name == "Radarr"
    assert connection.base_url == "http://radarr:7878"
    assert connection.state is ConnectionState.UNKNOWN
    assert connection.api_key is not None
    assert RADARR_KEY not in connection.api_key
    assert secrets.decrypt(connection.api_key) == RADARR_KEY
    assert connection.webhook_secret
    assert webhook_secret(connection, secrets) != secrets.decrypt(connection.api_key)
    assert await _events(session) == [
        ("connection.created", "user:alex", "Verbindung zu Radarr angelegt")
    ]


async def test_there_is_one_connection_per_kind(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    await create_connection(session, secrets, radarr_draft())

    with pytest.raises(ConnectionExistsError):
        await create_connection(session, secrets, radarr_draft(name="Radarr 4K"))


@pytest.mark.parametrize(
    ("draft", "errors"),
    [
        (
            ConnectionDraft(kind=ServiceKind.RADARR, base_url=""),
            {"base_url": "an address is needed", "api_key": "an API key is needed"},
        ),
        (
            ConnectionDraft(
                kind=ServiceKind.QBITTORRENT,
                base_url="http://qbittorrent:8080",
                password=SecretStr("only a password"),
                options={"categories": "radarr"},
            ),
            {
                "username": "a password needs a user name",
                "options.categories": "Input should be a valid list",
            },
        ),
    ],
)
async def test_values_that_cannot_work_are_refused(
    session: AsyncSession,
    secrets: SecretCipher,
    draft: ConnectionDraft,
    errors: dict[str, str],
) -> None:
    with pytest.raises(InvalidConnectionError) as error:
        await create_connection(session, secrets, draft)

    assert error.value.errors == errors
    assert await list_connections(session) == []


def test_an_address_needs_a_scheme() -> None:
    with pytest.raises(ValidationError):
        ConnectionDraft(kind=ServiceKind.RADARR, base_url="radarr:7878")


async def test_qbittorrent_needs_no_credentials(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    draft = ConnectionDraft(kind=ServiceKind.QBITTORRENT, base_url="http://qbittorrent:8080")

    connection = await create_connection(session, secrets, draft)

    assert (connection.api_key, connection.username, connection.password) == (None, None, None)
    assert connection.options == {"categories": []}


async def test_connections_are_listed_in_the_order_of_the_catalog(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    for kind in (ServiceKind.BAZARR, ServiceKind.SEERR, ServiceKind.RADARR):
        await create_connection(
            session,
            secrets,
            ConnectionDraft(kind=kind, base_url="http://service", api_key=SecretStr("k")),
        )

    assert [row.kind for row in await list_connections(session)] == [
        ServiceKind.SEERR,
        ServiceKind.RADARR,
        ServiceKind.BAZARR,
    ]


# ---------------------------------------------------------------------------- the config


async def test_an_adapter_gets_the_decrypted_values(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(
        session, secrets, radarr_draft(public_url="https://radarr.example.org/")
    )

    config = to_config(connection, secrets)

    assert config.id == connection.id
    assert config.kind is ServiceKind.RADARR
    assert config.api_key is not None
    assert config.api_key.get_secret_value() == RADARR_KEY
    assert config.link_url == "https://radarr.example.org"
    assert RADARR_KEY not in repr(config)


async def test_credentials_of_another_key_are_reported(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft())

    with pytest.raises(UnreadableCredentialsError, match="enter them again"):
        to_config(connection, cipher())


def test_new_values_are_checked_before_they_are_tried() -> None:
    config = draft_config(radarr_draft(name=" "))

    assert (config.id, config.name, config.base_url) == (0, "Radarr", "http://radarr:7878")
    with pytest.raises(InvalidConnectionError):
        draft_config(radarr_draft(api_key=None))


async def test_changes_are_tried_with_the_stored_key(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft())

    moved = ConnectionChanges(base_url="http://radarr:7878/films")
    config = changed_config(connection, secrets, moved)

    assert config.base_url == "http://radarr:7878/films"
    assert config.api_key is not None
    assert config.api_key.get_secret_value() == RADARR_KEY
    assert connection.base_url == "http://radarr:7878"


@pytest.mark.parametrize(
    "address", ["http://other:7878", "https://radarr:7878", "http://radarr:7879"]
)
async def test_a_stored_credential_stays_with_its_server(
    session: AsyncSession, secrets: SecretCipher, address: str
) -> None:
    connection = await create_connection(
        session,
        secrets,
        ConnectionDraft(
            kind=ServiceKind.QBITTORRENT,
            base_url="http://radarr:7878",
            username="alex",
            password=SecretStr("a-password-0123456789"),
        ),
    )
    moved = ConnectionChanges(base_url=address)

    with pytest.raises(InvalidConnectionError) as tested:
        changed_config(connection, secrets, moved)
    with pytest.raises(InvalidConnectionError) as saved:
        await update_connection(session, secrets, connection, moved)

    assert set(tested.value.errors) == set(saved.value.errors) == {"password"}
    assert connection.base_url == "http://radarr:7878"
    for password in (SecretStr("another-one-0123456789"), None):
        entered = ConnectionChanges(base_url=address, password=password)
        assert changed_config(connection, secrets, entered).base_url == address


# -------------------------------------------------------------------------------- change


async def test_a_credential_that_is_left_out_stays(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft())
    stored_key = connection.api_key
    created = connection.updated_at

    check = await update_connection(
        session, secrets, connection, ConnectionChanges(name="Filme"), actor="user:alex"
    )

    assert check is False
    assert connection.name == "Filme"
    assert connection.api_key == stored_key
    assert connection.updated_at >= created
    assert (await _events(session))[-1] == (
        "connection.changed",
        "user:alex",
        "Verbindung zu Filme geändert",
    )


async def test_a_new_address_or_key_asks_for_a_check_and_restarts_the_pause(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft())
    connection.failures = 4

    check = await update_connection(
        session, secrets, connection, ConnectionChanges(api_key=SecretStr("new-key"))
    )

    assert check is True
    assert connection.failures == 0
    assert connection.api_key is not None
    assert secrets.decrypt(connection.api_key) == "new-key"


async def test_a_credential_sent_empty_is_removed(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(
        session,
        secrets,
        ConnectionDraft(
            kind=ServiceKind.QBITTORRENT,
            base_url="http://qbittorrent:8080",
            username="admin",
            password=SecretStr("adminadmin"),
        ),
    )

    await update_connection(
        session,
        secrets,
        connection,
        ConnectionChanges(api_key=SecretStr("qbt-key"), username=None, password=SecretStr("")),
    )

    assert (connection.username, connection.password) == (None, None)
    assert connection.api_key is not None


async def test_the_key_of_radarr_cannot_be_removed(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft())

    with pytest.raises(InvalidConnectionError) as error:
        await update_connection(session, secrets, connection, ConnectionChanges(api_key=None))

    assert error.value.errors == {"api_key": "an API key is needed"}


async def test_switching_off_and_on(session: AsyncSession, secrets: SecretCipher) -> None:
    connection = await create_connection(session, secrets, radarr_draft())

    off = await update_connection(
        session, secrets, connection, ConnectionChanges(enabled=False), actor="user:alex"
    )
    on = await update_connection(
        session, secrets, connection, ConnectionChanges(enabled=True), actor="user:alex"
    )

    assert (off, on) == (False, True)
    assert [event[0] for event in await _events(session)] == [
        "connection.created",
        "connection.disabled",
        "connection.enabled",
    ]


# ---------------------------------------------------------------------- delete, webhooks


async def test_deleting_keeps_the_history_and_never_hands_out_the_id_again(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft())
    await session.commit()

    await delete_connection(session, connection, actor="user:alex")
    await session.commit()
    again = await create_connection(session, secrets, radarr_draft())

    assert await connection_of_kind(session, ServiceKind.RADARR) is again
    assert again.id == 2
    assert [event[0] for event in await _events(session)] == [
        "connection.created",
        "connection.deleted",
        "connection.created",
    ]


async def test_a_new_webhook_secret_replaces_the_old_one(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    connection = await create_connection(session, secrets, radarr_draft())
    old = webhook_secret(connection, secrets)

    new = renew_webhook_secret(connection, secrets, actor="user:alex", session=session)

    assert new != old
    assert webhook_secret(connection, secrets) == new
    assert len(new) >= 40
    assert webhook_secret(connection, cipher()) is None


async def test_the_table_takes_one_row_per_kind(
    session: AsyncSession, secrets: SecretCipher
) -> None:
    await create_connection(session, secrets, radarr_draft())
    session.add(
        Connection(
            kind=ServiceKind.RADARR, name="x", base_url="http://x", webhook_secret="x", options={}
        )
    )

    with pytest.raises(Exception, match="UNIQUE"):
        await session.flush()
