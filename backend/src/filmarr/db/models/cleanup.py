"""Cleanup suggestions that a person passed over (FP-21.1).

The suggestions themselves are not stored: ``core/cleanup/`` works them out from "Nicht mehr
angeschaut" each time. Only "übergehen" is kept, with what the title looked like then (size,
episodes, when it was watched last): as long as that stays the same, the suggestion stays away.
See ``docs/aufraeumen.md``.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import UTCDateTime


class CleanupDismissal(Base):
    """A suggestion passed over: a whole film or series (``season_number`` empty) or a
    season. At most one row per title and season (kept so by ``core/cleanup/``)."""

    __tablename__ = "cleanup_dismissals"

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = mapped_column(ForeignKey("titles.id", ondelete="CASCADE"), index=True)
    season_number: Mapped[int | None] = mapped_column()
    size_bytes: Mapped[int | None] = mapped_column()
    """What the suggestion looked like when it was passed over, from here down."""
    episodes: Mapped[int | None] = mapped_column()
    watched: Mapped[bool] = mapped_column(default=False)
    last_watched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    dismissed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    dismissed_by: Mapped[str] = mapped_column(String(255))
    """Who passed it over, as in the history (``user:<name>``)."""
