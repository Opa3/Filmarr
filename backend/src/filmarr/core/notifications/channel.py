"""What a channel offers the dispatcher.

The channels themselves live in ``filmarr/channels/`` (they build the adapters of
``integrations/notify``). Each one decides by itself whether and what it sends for an event: the
channels of the admins follow the groups chosen on the page of the notifications, a channel
with rules of its own (Hermes) looks at whatever it needs.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar, Protocol, runtime_checkable

from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.notifications.catalog import Language
from filmarr.core.settings import SettingsStore
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Notification

ADMINS = "admins"
"""Recipient of the channels of the admins in the log."""


class RecipientGoneError(Exception):
    """The recipient no longer exists (a browser unsubscribed from Web Push). The delivery is
    logged as ``gone`` and not tried again. The message says why, without credentials."""


@dataclass(frozen=True, slots=True)
class Delivery:
    """One message to one recipient over one channel."""

    recipient: str
    """``admins``, ``device:<id>`` or whatever the channel calls its recipient. Never an
    address: it is shown in the log."""
    title: str
    """What the log shows of the message."""
    send: Callable[[], Awaitable[None]]
    """Delivers it. Raises ``IntegrationError`` when it does not arrive, ``RecipientGoneError``
    when the recipient is gone."""


@dataclass(frozen=True, slots=True)
class Look:
    """What a channel gets to decide about one event."""

    session: AsyncSession
    settings: SettingsStore
    now: datetime
    language: Language
    """From the section ``notifications``."""
    base_url: str
    """Filmarr's own address for links (``general.public_url``), empty if there is none."""
    message: Notification | None
    """The message of the event as its area declared it (``core/notifications/events``), in
    ``language``. ``None`` if no area declares the event."""


@runtime_checkable
class Channel(Protocol):
    name: ClassVar[str]
    """Name in the log (``email``). Unique among the channels."""

    async def wants(self, event: Event, look: Look) -> bool:
        """Whether this channel would send something for ``event``. Asked for every new event,
        so it should be cheap; ``deliveries`` decides again when sending."""
        ...

    async def deliveries(self, event: Event, look: Look) -> Sequence[Delivery]:
        """What to send for ``event``, built with the settings as they are now. Empty if
        nothing."""
        ...
