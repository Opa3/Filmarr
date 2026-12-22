"""Incoming webhooks: who may send them, and who hears about them.

A service calls ``POST /api/hooks/<kind>`` (``api/hooks.py``) and proves itself with the
secret of its connection. The message is read by the adapter (``parse_webhook``) and handed to
every receiver that subscribed to the kind::

    async def on_radarr(message: IncomingWebhook) -> None:
        assert isinstance(message.event, ManagerWebhookEvent)
        await context.jobs.enqueue("sync.title", {...}, dedupe_key=...)

    get_connections(context).webhooks.subscribe(on_radarr, ServiceKind.RADARR)

A receiver is called while the service waits for the answer: it should only note what has to
be done (enqueue a job) and leave the work to the job. A receiver that fails is logged and
does not keep the others from hearing about the message. Webhooks only make Filmarr hear about
changes sooner: whatever a receiver misses, the regular sync finds later.
"""

import base64
import binascii
import hmac
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import WebhookEvent as ManagerWebhookEvent
from filmarr.integrations.mediaserver.base import MediaServerEvent
from filmarr.integrations.portal.base import WebhookEvent as PortalWebhookEvent

logger = logging.getLogger(__name__)

WEBHOOK_PATH = "/api/hooks/{kind}"
"""Where a service sends its webhooks, behind the address of Filmarr."""
WEBHOOK_USER = "filmarr"
"""User name for HTTP Basic (Radarr, Sonarr). Only the password counts."""
WEBHOOK_NAME = "Filmarr"
"""Name of the webhook Filmarr enters in Radarr and Sonarr."""


def webhook_path(kind: ServiceKind) -> str:
    return WEBHOOK_PATH.format(kind=kind.value)


WebhookPayload = ManagerWebhookEvent | PortalWebhookEvent | MediaServerEvent
"""What the adapters read from a webhook: Radarr and Sonarr ``managers.base.WebhookEvent``,
Seerr ``portal.base.WebhookEvent``, Jellyfin ``mediaserver.base.MediaServerEvent``."""


@dataclass(frozen=True)
class IncomingWebhook:
    connection_id: int
    kind: ServiceKind
    event: WebhookPayload
    received_at: datetime


WebhookReceiver = Callable[[IncomingWebhook], Awaitable[None]]


class WebhookHub:
    """Hands incoming webhooks to the receivers. One per application."""

    def __init__(self) -> None:
        self._receivers: list[tuple[WebhookReceiver, frozenset[ServiceKind]]] = []

    def subscribe(self, receiver: WebhookReceiver, *kinds: ServiceKind) -> Callable[[], None]:
        """Call ``receiver`` for every message of these kinds (all kinds if none are named).
        Returns a function that ends the subscription."""
        entry = (receiver, frozenset(kinds) or frozenset(ServiceKind))
        self._receivers.append(entry)

        def unsubscribe() -> None:
            if entry in self._receivers:
                self._receivers.remove(entry)

        return unsubscribe

    async def dispatch(self, message: IncomingWebhook) -> int:
        """Hand the message to its receivers, one after the other. Returns how many there were."""
        called = 0
        for receiver, kinds in list(self._receivers):
            if message.kind not in kinds:
                continue
            called += 1
            try:
                await receiver(message)
            except Exception:
                logger.exception(
                    "A receiver of %s webhooks failed (%s)",
                    message.kind.value,
                    getattr(receiver, "__qualname__", receiver),
                )
        return called


def sender_is_authorized(authorization: str | None, secret: str) -> bool:
    """Whether the ``Authorization`` header carries the secret of the connection.

    Two forms: ``Bearer <secret>`` (a header entered in the service: Seerr, Jellyfin's webhook
    plugin, newer Radarr and Sonarr) and HTTP Basic with the secret as password, whatever the
    user name (Radarr and Sonarr). The secret never travels in the address: Radarr and Sonarr
    show the address of a webhook to everybody who opens their settings.
    """
    if not authorization or not secret:
        return False
    scheme, _space, value = authorization.strip().partition(" ")
    value = value.strip()
    match scheme.lower():
        case "bearer":
            offered = value
        case "basic":
            try:
                decoded = base64.b64decode(value, validate=True).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError):
                return False
            offered = decoded.partition(":")[2]
        case _:
            return False
    return hmac.compare_digest(offered.encode("utf-8"), secret.encode("utf-8"))
