"""Converting big files down with Tdarr: which files, how far, and which titles never.

``transcode_items`` holds every film and episode file to convert (above the target resolution, or
at it and too large), from the moment Filmarr finds it until it is converted (and after, for the
space it saved). Rows of files that are gone or small enough by other means are removed while
they still wait.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, TimestampMixin
from filmarr.db.columns import StrEnumType, UTCDateTime
from filmarr.db.models.titles import TitleKind


class TranscodeState(StrEnum):
    WAITING = "waiting"
    """Above the target; converted when its turn and the time come."""
    SEEDING = "seeding"
    """Its torrent has to seed longer first."""
    RUNNING = "running"
    """Queued or converting in Tdarr."""
    REPLACING = "replacing"
    """The converted copy was accepted; Radarr or Sonarr still have to take it in."""
    DONE = "done"
    SKIPPED = "skipped"
    """Left as it is (``reason`` says why)."""
    FAILED = "failed"


class TranscodeItem(TimestampMixin, Base):
    __tablename__ = "transcode_items"
    __table_args__ = (
        UniqueConstraint("connection_id", "file_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    """The Radarr or Sonarr the file belongs to."""
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[TitleKind] = mapped_column(StrEnumType(TitleKind))
    service_id: Mapped[int] = mapped_column()
    """The film in Radarr or the series in Sonarr."""
    file_id: Mapped[int] = mapped_column()
    """``movieFile`` or ``episodeFile``."""
    name: Mapped[str] = mapped_column(String(500), default="")
    label: Mapped[str] = mapped_column(String(32), default="")
    """Episodes: ``S01E02``. Films: empty."""
    path: Mapped[str] = mapped_column(String(1000))
    """As Radarr or Sonarr see it."""
    size_bytes: Mapped[int] = mapped_column(default=0)
    width: Mapped[int] = mapped_column(default=0)
    height: Mapped[int] = mapped_column(default=0)
    added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When Radarr or Sonarr took the file in."""

    state: Mapped[TranscodeState] = mapped_column(
        StrEnumType(TranscodeState), default=TranscodeState.WAITING, index=True
    )
    reason: Mapped[str | None] = mapped_column(String(32))
    """A code for why it was skipped, failed or has to wait."""
    detail: Mapped[str | None] = mapped_column(Text)
    """The words of the service."""
    requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """A person asked for this file (ignores the night window)."""

    download_id: Mapped[str | None] = mapped_column(String(255))
    """The download it came from. ``None``: not looked up yet, empty: none."""
    seed_until: Mapped[datetime | None] = mapped_column(UTCDateTime)

    tdarr_path: Mapped[str | None] = mapped_column(String(1000))
    progress: Mapped[float | None] = mapped_column(Float)
    eta: Mapped[str | None] = mapped_column(String(32))
    encoder: Mapped[str | None] = mapped_column(String(32))
    queued_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    converted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When Tdarr had the new file ready (waiting for a viewer to leave comes after)."""
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    """Playing time of the file, for how fast it was converted."""
    replaced_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    new_path: Mapped[str | None] = mapped_column(String(1000))
    """Path after the replacement (the extension may differ)."""
    size_after: Mapped[int | None] = mapped_column()
    before: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """What Radarr or Sonarr said before: ``quality`` and ``monitored``, put back afterwards."""


class TranscodeExclusion(Base):
    """A film or series that is never converted."""

    __tablename__ = "transcode_exclusions"

    title_id: Mapped[int] = mapped_column(
        ForeignKey("titles.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class TranscodeStatus(Base):
    """One row (``id`` 1): what the converting is doing."""

    __tablename__ = "transcode_status"

    id: Mapped[int] = mapped_column(primary_key=True)
    new_since: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When converting new downloads was switched on: files added after are new."""
    discovered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    waiting: Mapped[str | None] = mapped_column(String(32))
    """Why nothing is converted right now (``streaming``, ``window``, ``tdarr``, ...)."""
    detail: Mapped[str | None] = mapped_column(Text)
