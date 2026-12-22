"""Bookkeeping of the sync with the services (FP-11): when each source ran, how it went."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base
from filmarr.db.columns import UTCDateTime


class SyncState(Base):
    """One source of the sync, such as ``radarr.queue`` or ``seerr.requests``.

    A source that fails is asked less and less often (``failures``). ``cursor`` remembers
    where reading stopped (the newest history entry, the newest change of a request).
    """

    __tablename__ = "sync_states"

    source: Mapped[str] = mapped_column(String(64), primary_key=True)
    connection_id: Mapped[int | None] = mapped_column()
    """The connection the source read last time. Another one means: start from scratch."""
    next_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_ok_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Empty until the first run went through. The first run only learns what is there and
    writes no events, so a new Filmarr does not report the whole library as news."""
    failures: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    cursor: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
