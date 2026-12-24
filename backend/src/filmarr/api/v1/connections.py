"""Connections to the services: list, create, change, switch off, delete, test.

One connection per kind of service. Credentials go in and never come back: the answer says
only whether one is stored (``api_key_set``, ``password_set``). The secret for incoming
webhooks is Filmarr's own and is shown on request, so it can be copied into a service.
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel

from filmarr.api.deps import (
    CipherDep,
    ContextDep,
    CurrentUserDep,
    JobsDep,
    SessionDep,
    SettingsStoreDep,
)
from filmarr.connections import CheckOutcome, adapter_available, get_connections
from filmarr.core.connections.hooks import WEBHOOK_USER, webhook_path
from filmarr.core.connections.kinds import KINDS, Authentication, kind_info
from filmarr.core.connections.store import (
    ConnectionChanges,
    ConnectionDraft,
    ConnectionExistsError,
    ConnectionNotFoundError,
    InvalidConnectionError,
    UnreadableCredentialsError,
    changed_config,
    create_connection,
    delete_connection,
    draft_config,
    get_connection,
    list_connections,
    renew_webhook_secret,
    to_config,
    update_connection,
    webhook_secret,
)
from filmarr.core.events import record
from filmarr.core.settings.base import BaseUrl
from filmarr.core.settings.sections.general import GeneralSettings
from filmarr.db.models.connections import Connection, ConnectionState
from filmarr.integrations.base import ServiceKind, ServiceStatus
from filmarr.jobs import JobQueue

router = APIRouter(prefix="/connections", tags=["connections"])

CHECK_JOB = "connections.check"


class KindOut(BaseModel):
    kind: ServiceKind
    label: str
    authentication: Authentication
    default_port: int
    options: dict[str, Any]
    """JSON schema of the options of this kind."""
    webhooks: bool
    installs_webhook: bool
    """Filmarr can enter its webhook in the service (``POST /{id}/webhook/install``)."""
    adapter_available: bool
    """This version of Filmarr can talk to the service."""


class ConnectionOut(BaseModel):
    id: int
    kind: ServiceKind
    name: str
    base_url: str
    public_url: str | None
    link_url: str
    """Where links to the service point: ``public_url``, otherwise ``base_url``."""
    username: str | None
    api_key_set: bool
    password_set: bool
    options: dict[str, Any]
    enabled: bool
    state: ConnectionState
    checked_at: datetime | None
    last_ok_at: datetime | None
    failures: int
    """Failed checks in a row."""
    version: str | None
    """What the service reported at the last check that reached it."""
    instance_name: str | None
    last_error: str | None
    webhook_path: str | None
    """Where the service sends its webhooks. ``None``: this kind sends none Filmarr reads."""
    last_webhook_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ConnectionTestOut(ServiceStatus):
    state: ConnectionState
    """``no_adapter``: this version of Filmarr cannot talk to the service yet."""


class WebhookOut(BaseModel):
    """What a service needs to send webhooks to Filmarr. Either of the two ways works."""

    path: str
    """Put the address of Filmarr (as the service reaches it) in front."""
    authorization: str
    """Value of the header ``Authorization`` (Seerr, Jellyfin's webhook plugin)."""
    username: str
    password: str
    """HTTP Basic, for Radarr and Sonarr. Only the password counts."""


class WebhookInstallIn(BaseModel):
    address: BaseUrl = ""
    """Address of Filmarr as the service reaches it, without ``/api/hooks/...``. Empty: the
    address from the general settings, else the one of this request."""
    replace: bool = False
    """Seerr: take over its one webhook even if it calls somewhere else."""


class WebhookInstallOut(BaseModel):
    ok: bool
    message: str
    """Written for a person, never contains credentials."""
    in_use: bool
    """Seerr's webhook calls somewhere else; nothing was changed. Send ``replace`` to take
    it over."""
    url: str
    """The address the service calls now (or would have called)."""


def _out(connection: Connection) -> ConnectionOut:
    webhooks = kind_info(connection.kind).webhooks
    return ConnectionOut(
        id=connection.id,
        kind=connection.kind,
        name=connection.name,
        base_url=connection.base_url,
        public_url=connection.public_url,
        link_url=(connection.public_url or connection.base_url).rstrip("/"),
        username=connection.username,
        api_key_set=connection.api_key is not None,
        password_set=connection.password is not None,
        options=dict(connection.options),
        enabled=connection.enabled,
        state=connection.state,
        checked_at=connection.checked_at,
        last_ok_at=connection.last_ok_at,
        failures=connection.failures,
        version=connection.version,
        instance_name=connection.instance_name,
        last_error=connection.last_error,
        webhook_path=webhook_path(connection.kind) if webhooks else None,
        last_webhook_at=connection.last_webhook_at,
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )


def _rejected(errors: dict[str, str]) -> RequestValidationError:
    """In the shape of FastAPI's own 422, without the rejected values."""
    return RequestValidationError(
        [
            {"type": "value_error", "loc": ("body", *name.split(".")), "msg": reason}
            for name, reason in errors.items()
        ]
    )


async def _connection(session: SessionDep, connection_id: int) -> Connection:
    try:
        return await get_connection(session, connection_id)
    except ConnectionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such connection") from None


async def _check_soon(jobs: JobQueue, connection: Connection, session: SessionDep) -> None:
    await jobs.enqueue(
        CHECK_JOB,
        {"connection_id": connection.id},
        dedupe_key=f"{CHECK_JOB}:{connection.id}",
        priority=1,
        session=session,
    )


def _test_out(result: tuple[ServiceStatus, CheckOutcome]) -> ConnectionTestOut:
    service_status, outcome = result
    return ConnectionTestOut(**service_status.model_dump(), state=outcome.state)


@router.get("/kinds")
async def list_kinds() -> list[KindOut]:
    """Every kind of service Filmarr knows, in the order the web UI shows them."""
    return [
        KindOut(
            kind=info.kind,
            label=info.label,
            authentication=info.authentication,
            default_port=info.default_port,
            options=info.options.model_json_schema(),
            webhooks=info.webhooks,
            installs_webhook=info.installs_webhook,
            adapter_available=adapter_available(info.kind),
        )
        for info in KINDS
    ]


@router.post("/test")
async def test_new_connection(draft: ConnectionDraft, context: ContextDep) -> ConnectionTestOut:
    """Try values before saving them. Nothing is stored."""
    try:
        config = draft_config(draft)
    except InvalidConnectionError as error:
        raise _rejected(error.errors) from None
    return _test_out(await get_connections(context).test(config))


@router.get("")
async def list_all(session: SessionDep) -> list[ConnectionOut]:
    """All connections, in the order of the kinds."""
    return [_out(connection) for connection in await list_connections(session)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(
    draft: ConnectionDraft,
    session: SessionDep,
    cipher: CipherDep,
    jobs: JobsDep,
    user: CurrentUserDep,
) -> ConnectionOut:
    """Add the connection of a kind (409 if it has one) and check it soon."""
    try:
        connection = await create_connection(session, cipher, draft, actor=user.actor)
    except InvalidConnectionError as error:
        raise _rejected(error.errors) from None
    except ConnectionExistsError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"there is a {draft.kind.value} connection already"
        ) from None
    if connection.enabled:
        await _check_soon(jobs, connection, session)
    await session.commit()
    return _out(connection)


@router.get("/{connection_id}")
async def get_one(connection_id: int, session: SessionDep) -> ConnectionOut:
    return _out(await _connection(session, connection_id))


@router.patch("/{connection_id}")
async def change(
    connection_id: int,
    changes: ConnectionChanges,
    session: SessionDep,
    cipher: CipherDep,
    jobs: JobsDep,
    user: CurrentUserDep,
) -> ConnectionOut:
    """Change some fields. A credential that is left out keeps its value; ``null`` or ``""``
    removes it. An address of another server needs the credentials again (422 without them).
    ``{"enabled": false}`` switches the connection off."""
    connection = await _connection(session, connection_id)
    try:
        check = await update_connection(session, cipher, connection, changes, actor=user.actor)
    except InvalidConnectionError as error:
        raise _rejected(error.errors) from None
    if check:
        await _check_soon(jobs, connection, session)
    await session.commit()
    return _out(connection)


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(connection_id: int, session: SessionDep, user: CurrentUserDep) -> Response:
    """Delete the connection. Switching it off (``PATCH``) keeps everything for later."""
    connection = await _connection(session, connection_id)
    await delete_connection(session, connection, actor=user.actor)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{connection_id}/test")
async def test_connection(
    connection_id: int,
    session: SessionDep,
    cipher: CipherDep,
    context: ContextDep,
    changes: Annotated[ConnectionChanges | None, Body()] = None,
) -> ConnectionTestOut:
    """Test the stored connection now and store the result. With changes in the body, test
    those instead and store nothing. A credential that is left out is the stored one, unless
    the address leads to another server: then it has to be sent (422)."""
    connection = await _connection(session, connection_id)
    connections = get_connections(context)
    if changes is None or not changes.model_fields_set:
        return _test_out(await connections.check_now(connection.id))
    try:
        config = changed_config(connection, cipher, changes)
    except InvalidConnectionError as error:
        raise _rejected(error.errors) from None
    return _test_out(await connections.test(config))


def _webhook_out(connection: Connection, secret: str) -> WebhookOut:
    return WebhookOut(
        path=webhook_path(connection.kind),
        authorization=f"Bearer {secret}",
        username=WEBHOOK_USER,
        password=secret,
    )


def _with_webhooks(connection: Connection) -> None:
    if not kind_info(connection.kind).webhooks:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"Filmarr reads no webhooks of {connection.kind.value}"
        )


@router.get("/{connection_id}/webhook")
async def get_webhook(connection_id: int, session: SessionDep, cipher: CipherDep) -> WebhookOut:
    """Address and secret for the webhook of the service, to copy them into it."""
    connection = await _connection(session, connection_id)
    _with_webhooks(connection)
    secret = webhook_secret(connection, cipher)
    if secret is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "the webhook secret cannot be decrypted with the current key, renew it",
        )
    return _webhook_out(connection, secret)


@router.post("/{connection_id}/webhook/renew")
async def renew_webhook(
    connection_id: int, session: SessionDep, cipher: CipherDep, user: CurrentUserDep
) -> WebhookOut:
    """A new secret. The service has to get it, until then its webhooks are refused."""
    connection = await _connection(session, connection_id)
    _with_webhooks(connection)
    secret = renew_webhook_secret(connection, cipher, actor=user.actor, session=session)
    await session.commit()
    return _webhook_out(connection, secret)


@router.post("/{connection_id}/webhook/install")
async def install_webhook(
    connection_id: int,
    request: Request,
    session: SessionDep,
    cipher: CipherDep,
    context: ContextDep,
    store: SettingsStoreDep,
    user: CurrentUserDep,
    body: Annotated[WebhookInstallIn | None, Body()] = None,
) -> WebhookInstallOut:
    """Enter Filmarr's webhook in Radarr, Sonarr or Seerr. Radarr and Sonarr call the address
    once to try it and refuse when Filmarr does not answer there."""
    wish = body or WebhookInstallIn()
    connection = await _connection(session, connection_id)
    if not kind_info(connection.kind).installs_webhook:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"Filmarr cannot enter its webhook in {connection.kind.value}",
        )
    secret = webhook_secret(connection, cipher)
    if secret is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "the webhook secret cannot be decrypted with the current key, renew it",
        )
    try:
        config = to_config(connection, cipher)
    except UnreadableCredentialsError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
    base = (
        wish.address or store.get(GeneralSettings).public_url or str(request.base_url).rstrip("/")
    )
    url = f"{base}{webhook_path(connection.kind)}"
    # End the read: Radarr and Sonarr call the webhook while this waits, and that call writes.
    await session.commit()

    result = await get_connections(context).install_webhook(
        config, url, secret, replace=wish.replace
    )
    if result.ok:
        record(
            session,
            "action.webhook_installed",
            f"Webhook von Filmarr in {connection.name} eingetragen",
            actor=user.actor,
            connection_id=connection.id,
            data={"kind": connection.kind.value},
        )
        await session.commit()
    return WebhookInstallOut(ok=result.ok, message=result.message, in_use=result.in_use, url=url)
