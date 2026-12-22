"""Notifications: the channels and their state, test messages, the log of what was sent, the
events that can be reported, and the browsers that receive Web Push."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from sqlalchemy import select

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.channels import AdminChannel, channel_set
from filmarr.channels.push import InvalidDeviceError, NewSubscription, PushChannel
from filmarr.context import AppContext
from filmarr.core.notifications.catalog import event_specs
from filmarr.core.settings import InvalidSettingError, UnknownSettingError
from filmarr.db.models.notifications import NotificationDelivery, PushSubscription
from filmarr.integrations.notify.base import Group

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _channels(context: AppContext) -> list[AdminChannel[Any]]:
    return context.service(channel_set).admin_channels()


def _channel(context: AppContext, name: str) -> AdminChannel[Any]:
    channel = context.service(channel_set).admin_channel(name)
    if channel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no channel {name!r}")
    return channel


def _push(context: AppContext) -> PushChannel:
    channel = _channel(context, PushChannel.name)
    if not isinstance(channel, PushChannel):  # pragma: no cover - the module builds it
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no Web Push")
    return channel


# --- Channels ------------------------------------------------------------------------------


class ChannelOut(BaseModel):
    name: str
    """``push``, ``email``, ``matrix``, ``ntfy``, ``webhook``: also the settings section."""
    enabled: bool
    groups: list[Group]
    """What the channel reports."""
    unready: list[str]
    """What keeps it from sending: names of empty fields, ``devices`` for Web Push without a
    subscribed browser. Worth showing while the channel is switched on."""


@router.get("/channels")
async def list_channels(context: ContextDep, session: SessionDep) -> list[ChannelOut]:
    """The channels of the admins, in the order of the page."""
    answer = []
    for channel in _channels(context):
        settings = channel.current()
        answer.append(
            ChannelOut(
                name=channel.name,
                enabled=settings.enabled,
                groups=list(settings.groups),
                unready=await channel.unready(settings, session),
            )
        )
    return answer


_FORM = Body(
    description=(
        "Values of the form, like a change of the settings section of the channel. Left out: "
        "the saved values. A secret that is left out is the stored one. Nothing is saved."
    ),
)


class TestOut(BaseModel):
    ok: bool
    message: str
    """What happened, in English, as the server or the channel said it."""


@router.post("/channels/{name}/test")
async def test_channel(
    name: str,
    context: ContextDep,
    changes: Annotated[dict[str, Any] | None, _FORM] = None,
) -> TestOut:
    """Send a real test message over the channel, with the values of the form."""
    channel = _channel(context, name)
    try:
        settings = channel.preview(changes or {})
    except InvalidSettingError as error:
        raise RequestValidationError(
            [
                {"type": "value_error", "loc": ("body", *field.split(".")), "msg": reason}
                for field, reason in error.errors.items()
            ]
        ) from None
    except UnknownSettingError as error:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body",), "msg": str(error)}]
        ) from None
    result = await channel.test(settings)
    return TestOut(ok=result.ok, message=result.message)


# --- Events --------------------------------------------------------------------------------


class EventOut(BaseModel):
    event_type: str
    group: Group
    title_de: str
    title_en: str


@router.get("/events")
async def list_events() -> list[EventOut]:
    """Every event an area of Filmarr can report, with its group."""
    return [
        EventOut(
            event_type=spec.event_type,
            group=spec.group,
            title_de=spec.title.de,
            title_en=spec.title.en,
        )
        for spec in sorted(event_specs().values(), key=lambda spec: spec.event_type)
    ]


# --- Log -----------------------------------------------------------------------------------

DeliveryStatus = Literal["sent", "failed", "gone"]


class DeliveryOut(BaseModel):
    id: int
    event_id: int
    event_type: str
    channel: str
    recipient: str
    """``admins``, ``device:<id>`` for a browser, or what a channel of its own calls it."""
    device: str | None
    """Name of the browser for ``device:<id>``, while it is subscribed."""
    title: str
    status: DeliveryStatus
    error: str | None
    """Why the last attempt failed. Failed messages are tried again a few times."""
    attempts: int
    updated_at: datetime


@router.get("/deliveries")
async def list_deliveries(
    session: SessionDep,
    status: DeliveryStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DeliveryOut]:
    """Messages sent, failed and to devices that are gone, newest first."""
    query = select(NotificationDelivery)
    if status is not None:
        query = query.where(NotificationDelivery.status == status)
    rows = (
        await session.scalars(
            query.order_by(NotificationDelivery.updated_at.desc(), NotificationDelivery.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    names = {
        f"device:{device.id}": device.device
        for device in await session.scalars(select(PushSubscription))
    }
    return [
        DeliveryOut(
            id=row.id,
            event_id=row.event_id,
            event_type=row.event_type,
            channel=row.channel,
            recipient=row.recipient,
            device=names.get(row.recipient),
            title=row.title,
            status=row.status if row.status in ("sent", "gone") else "failed",
            error=row.error,
            attempts=row.attempts,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


# --- Web Push ------------------------------------------------------------------------------


class DeviceOut(BaseModel):
    id: int
    endpoint: str
    """Address at the push service. The page compares it with its own subscription to mark
    "this browser". Sending to it takes Filmarr's private key, which never leaves the server."""
    device: str
    login: str
    created_at: datetime
    last_success_at: datetime | None
    last_error: str | None


class PushOut(BaseModel):
    public_key: str
    """``applicationServerKey`` for ``pushManager.subscribe``."""
    devices: list[DeviceOut]


def _device(row: PushSubscription) -> DeviceOut:
    return DeviceOut(
        id=row.id,
        endpoint=row.endpoint,
        device=row.device,
        login=row.login,
        created_at=row.created_at,
        last_success_at=row.last_success_at,
        last_error=row.last_error,
    )


@router.get("/push")
async def get_push(context: ContextDep, session: SessionDep) -> PushOut:
    """Filmarr's public key for Web Push and the subscribed browsers."""
    push = _push(context)
    keys = await push.keys()
    return PushOut(
        public_key=keys.public_key, devices=[_device(row) for row in await push.devices(session)]
    )


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(max_length=255)
    auth: str = Field(max_length=64)


class SubscriptionIn(BaseModel):
    """``PushSubscription.toJSON()`` of the browser, plus a name for the list."""

    endpoint: str = Field(max_length=2048)
    keys: SubscriptionKeys
    device: str = Field(default="", max_length=255)


@router.post("/push/devices", status_code=status.HTTP_201_CREATED)
async def subscribe_device(
    body: SubscriptionIn, context: ContextDep, session: SessionDep, user: CurrentUserDep
) -> DeviceOut:
    """Subscribe this browser. The same browser again replaces its row. 422 for an address that
    is not a known push service."""
    push = _push(context)
    try:
        row = await push.subscribe(
            session,
            NewSubscription(
                endpoint=body.endpoint,
                p256dh=body.keys.p256dh,
                auth=body.keys.auth,
                device=body.device,
                login=user.name,
            ),
        )
    except InvalidDeviceError as error:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body", "endpoint"), "msg": str(error)}]
        ) from None
    await session.commit()
    return _device(row)


class EndpointIn(BaseModel):
    endpoint: str = Field(max_length=2048)


@router.post("/push/devices/remove", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe_endpoint(body: EndpointIn, session: SessionDep) -> Response:
    """Unsubscribe the browser with this address (the one asking). Also fine if it is unknown."""
    row = await session.scalar(
        select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)
    )
    if row is not None:
        await session.delete(row)
        await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/push/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_device(device_id: int, session: SessionDep) -> Response:
    """Unsubscribe a browser from the list. 404 if there is none with this id."""
    row = await session.get(PushSubscription, device_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such device")
    await session.delete(row)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
