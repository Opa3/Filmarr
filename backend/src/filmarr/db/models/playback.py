"""Who watched what and when (FP-25): Filmarr's own history of playbacks in Jellyfin.

Jellyfin keeps only "now" (its sessions) and, per account and entry, the last state (played,
how often, when last, where it stopped). The history of single playbacks is Filmarr's own: it
writes it from the webhook plugin, from asking Jellyfin for its sessions and from Jellyfin's
activity log (``core/playback/``). See ``docs/wiedergaben.md``.

Every row carries ``connection_id`` (deleted with the connection) and the id of the account in
Jellyfin, never only its name: FP-22 links the accounts with Seerr and Keycloak later.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, BigInteger, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import StrEnumType, UTCDateTime


class PlaybackEnd(StrEnum):
    """How Filmarr knows that a playback ended."""

    STOPPED = "stopped"
    """Jellyfin said so (webhook or activity log). Final."""
    GONE = "gone"
    """The session no longer showed it. If it shows up again soon, it goes on."""
    UNKNOWN = "unknown"
    """Taken from the last state of an account: when it began is all Filmarr knows."""


class PlaybackSource(StrEnum):
    """Where a playback was seen. A row can have several."""

    WEBHOOK = "webhook"
    SESSIONS = "sessions"
    ACTIVITY = "activity"
    HISTORY = "history"
    """The last state of the account (``watch_states``), read when Filmarr began to listen."""


class MediaAccount(Base):
    """An account of Jellyfin. Stays when it is deleted there, so the history keeps its name."""

    __tablename__ = "media_accounts"
    __table_args__ = (UniqueConstraint("connection_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(String(64))
    """The id of the account in Jellyfin."""
    name: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(default=False)
    is_disabled: Mapped[bool] = mapped_column(default=False)
    last_activity_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    gone_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When Jellyfin stopped listing it."""


class Playback(Base):
    """One playback of a film or an episode by one account."""

    __tablename__ = "playbacks"
    __table_args__ = (
        Index("ix_playbacks_account_item", "connection_id", "user_id", "item_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    """The film or series, through ``library_items``. Empty until the sync knows the entry."""
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    user_name: Mapped[str | None] = mapped_column(String(255))
    """Name of the account when it watched."""

    item_id: Mapped[str] = mapped_column(String(64))
    """The film or the episode in Jellyfin."""
    item_kind: Mapped[str] = mapped_column(String(16))
    """``movie``, ``episode`` or ``other``."""
    name: Mapped[str] = mapped_column(String(500), default="")
    """Name of the film or of the episode."""
    year: Mapped[int | None] = mapped_column()
    series_item_id: Mapped[str | None] = mapped_column(String(64))
    series_name: Mapped[str | None] = mapped_column(String(500))
    season_number: Mapped[int | None] = mapped_column()
    episode_number: Mapped[int | None] = mapped_column()
    episode_number_end: Mapped[int | None] = mapped_column()

    device: Mapped[str | None] = mapped_column(String(255))
    client: Mapped[str | None] = mapped_column(String(255))
    method: Mapped[str | None] = mapped_column(String(16))
    """``DirectPlay``, ``Remux``, ``DirectStream`` or ``Transcode`` (from the sessions)."""
    session_id: Mapped[str | None] = mapped_column(String(64))

    started_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    start_known: Mapped[bool] = mapped_column(default=False)
    """``started_at`` is the moment Jellyfin reported the start. Otherwise it is when Filmarr
    first saw the playback, and a report of the start that comes later moves it."""
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    """Empty while it runs."""
    end: Mapped[PlaybackEnd | None] = mapped_column(StrEnumType(PlaybackEnd))
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
    """Last time a source said it runs (or began, or ended)."""
    paused: Mapped[bool] = mapped_column(default=False)
    position_seconds: Mapped[int | None] = mapped_column()
    """Where in the film or episode it was last."""
    runtime_seconds: Mapped[int | None] = mapped_column()
    progress: Mapped[float | None] = mapped_column(Float)
    """0.0 to 1.0, the furthest point reached."""
    completed: Mapped[bool | None] = mapped_column()
    """Watched to the end. Empty: not known (still running, or only the activity log saw it)."""
    sources: Mapped[list[str]] = mapped_column(JSON, default=list)
    """``PlaybackSource`` values, in the order they saw it."""

    sampled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Last time the sessions showed it: the time between two looks is what was watched."""
    watched_seconds: Mapped[int | None] = mapped_column()
    """How long it ran without pause, counted from the sessions. Empty: they saw it once at
    most, the statistics estimate it from start and end."""
    sent_bytes: Mapped[int | None] = mapped_column(BigInteger)
    """Estimated from the bitrate of what was sent while it was watched. Empty: not known."""
    remote: Mapped[bool | None] = mapped_column()
    """The player is outside the home network (by the address Jellyfin sees). The address
    itself is not kept."""
    transcode_reasons: Mapped[list[str] | None] = mapped_column(JSON)
    """Why Jellyfin converted it, in Jellyfin's words (``VideoCodecNotSupported``, ...)."""

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WatchStateRow(Base):
    """What Jellyfin keeps per account and film or episode: played, how often, when last.

    A copy of ``list_watched`` and ``list_started``, refreshed every few hours. It reaches back
    before Filmarr listened and needs no history: "not watched for two months" asks it and the
    playbacks together.
    """

    __tablename__ = "watch_states"
    __table_args__ = (UniqueConstraint("connection_id", "user_id", "item_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    user_id: Mapped[str] = mapped_column(String(64))
    item_id: Mapped[str] = mapped_column(String(64))
    item_kind: Mapped[str] = mapped_column(String(16))
    series_item_id: Mapped[str | None] = mapped_column(String(64))
    season_number: Mapped[int | None] = mapped_column()
    episode_number: Mapped[int | None] = mapped_column()
    played: Mapped[bool] = mapped_column(default=False)
    play_count: Mapped[int] = mapped_column(default=0)
    last_played_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    position_seconds: Mapped[int | None] = mapped_column()
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
