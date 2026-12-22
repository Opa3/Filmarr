"""Notifications: what was sent where, how far the history has been read, and the browsers of
the admins that receive Web Push."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, TimestampMixin
from filmarr.db.columns import UTCDateTime


class NotificationDelivery(TimestampMixin, Base):
    """One message of one event over one channel to one recipient.

    The row exists once per event, channel and recipient, so a retry never sends again what
    already arrived.
    """

    __tablename__ = "notification_deliveries"
    __table_args__ = (UniqueConstraint("event_id", "channel", "recipient"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(index=True)
    """The event of the history (``events.id``). No foreign key: the log may outlive the event,
    and event IDs are never handed out twice."""
    event_type: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(32))
    """``email``, ``matrix``, ``ntfy``, ``webhook``, ``push`` or a channel that registered
    itself later (``hermes``)."""
    recipient: Mapped[str] = mapped_column(String(255))
    """``admins`` for the channels of the admins, ``device:<id>`` for a browser with Web Push.
    Never an address."""
    title: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16))
    """``sent``, ``failed`` or ``gone`` (the recipient no longer exists, nothing is retried)."""
    error: Mapped[str | None] = mapped_column(Text)
    """Why the last attempt failed. Never contains credentials."""
    attempts: Mapped[int] = mapped_column(default=0)

    def __repr__(self) -> str:
        return f"<NotificationDelivery {self.id} {self.event_type} {self.channel} {self.status}>"


class NotificationCursor(Base):
    """How far notifications have looked: ``events`` by event ID, ``jobs`` by time."""

    __tablename__ = "notification_cursors"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    position: Mapped[int] = mapped_column(default=0)
    """Last ``events.id`` that was looked at."""
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Failed jobs finished up to this moment have been reported."""

    def __repr__(self) -> str:
        return f"<NotificationCursor {self.name} {self.position} {self.checked_at}>"


class PushSubscription(TimestampMixin, Base):
    """A browser (or the installed app) of an admin that receives Web Push.

    Every subscribed device gets the messages of the channel ``push``: Filmarr has only
    admins, and they all hear about the same things.
    """

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    """Address at the push service of the browser. Only known push services are accepted."""
    p256dh: Mapped[str] = mapped_column(String(255))
    """Public key of the browser, base64url."""
    auth: Mapped[str] = mapped_column(String(64))
    """Authentication secret of the browser, base64url."""
    device: Mapped[str] = mapped_column(String(255), default="")
    """Name the browser gave itself ("Firefox auf Linux"), for the list of devices."""
    login: Mapped[str] = mapped_column(String(255))
    """Who subscribed it (``Principal.actor`` without ``user:``)."""
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_error: Mapped[str | None] = mapped_column(Text)

    def __repr__(self) -> str:
        return f"<PushSubscription {self.id} {self.device!r}>"
