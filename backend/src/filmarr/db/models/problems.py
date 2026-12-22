"""Interventions ("Eingriffe", FP-14): what does not go on without a person, with its reason.

Filmarr finds them by itself (``core/problems/detect.py``) in its own copy of the services
(titles, queue, downloads, requests) and, for what it does not mirror, by asking the services
(health, disk space, indexers). One row per cause, written only by ``core/problems/``. See
``docs/eingriffe.md``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import StrEnumType, UTCDateTime


class ProblemKind(StrEnum):
    """What waits for a person."""

    IMPORT_BLOCKED = "import_blocked"
    """Radarr or Sonarr cannot import a finished download and wait for a person."""
    DOWNLOAD_FAILED = "download_failed"
    STALLED = "stalled"
    """A download gets no data, or makes no progress for a while."""
    NOT_FOUND = "not_found"
    """Requested and approved, but no release turned up for a while."""
    APPROVAL = "approval"
    """A request in Seerr waits for approval."""
    REQUEST_FAILED = "request_failed"
    """Seerr could not hand a request to Radarr or Sonarr."""
    NOT_IN_JELLYFIN = "not_in_jellyfin"
    """Imported, but Jellyfin does not show it after a while."""
    SUBTITLES_MISSING = "subtitles_missing"
    """Bazarr finds no subtitle for a while."""
    REPORT = "report"
    """Somebody reported a problem with a film or series in Seerr."""
    SERVICE = "service"
    """A service is away, reports a problem of its own, blocks an indexer or runs out of space."""


class ProblemState(StrEnum):
    WATCHING = "watching"
    """Noticed, but not for long enough to bother a person (a download that stalls for a few
    minutes). Not shown anywhere; gone without a trace if the cause goes."""
    OPEN = "open"
    """Waits for a person."""
    SNOOZED = "snoozed"
    """Put off by a person until ``snoozed_until``; open again then if the cause is still
    there."""
    RESOLVED = "resolved"
    """The cause is gone, by itself or after an action."""
    DISMISSED = "dismissed"
    """A person said to leave it. It stays so while the cause lasts; ``closed_at`` is set when
    the cause goes."""


ACTIVE_STATES = (ProblemState.OPEN, ProblemState.SNOOZED)
"""What counts as "waits for a person" (open now, or again later)."""


class Problem(Base):
    """One cause that waits for a person. ``key`` names the cause (``import_blocked:3:abc…``):
    while a row with that key is not closed, detection updates it instead of making a new one.
    """

    __tablename__ = "problems"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300), index=True)
    kind: Mapped[ProblemKind] = mapped_column(StrEnumType(ProblemKind))
    state: Mapped[ProblemState] = mapped_column(StrEnumType(ProblemState), index=True)

    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    """The film or series. Empty for services, and for a download Radarr or Sonarr cannot
    match."""
    connection_id: Mapped[int | None] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    """The service the cause lies in (Radarr for a stuck import, Seerr for a request)."""
    download_id: Mapped[str | None] = mapped_column(String(255))
    """Lower case, as in ``queue_items``."""
    request_id: Mapped[int | None] = mapped_column()
    """The request in Filmarr (``requests.id``), not Seerr's number."""

    detail: Mapped[str | None] = mapped_column(Text)
    """The service's own words about the cause."""
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """What the sentence and the options need: release, quality, seasons, ... Never
    credentials or download links."""

    since: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    """When the cause began, as far as Filmarr knows."""
    opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When it was shown to a person. Empty while ``watching``."""
    seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    """The last detection that found the cause still there."""
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    """When the cause went. Empty while it lasts."""
    snoozed_until: Mapped[datetime | None] = mapped_column(UTCDateTime)

    decided_by: Mapped[str | None] = mapped_column(String(255))
    """Who decided last (``user:<login>``, ``hermes``): an option, putting it off or leaving
    it."""
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    action: Mapped[str | None] = mapped_column(String(32))
    """The option that was carried out last (``core.problems.options.Option``)."""
    action_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    action_error: Mapped[str | None] = mapped_column(Text)
    """Why the last option did not go through, in the service's words."""

    def __repr__(self) -> str:
        return f"<Problem {self.id} {self.kind} {self.state}>"
