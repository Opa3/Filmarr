"""History for the statistics that no service keeps: what went through the download clients per
day, and how full the disks of films and series were. See ``docs/statistik.md``.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, Date, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import UTCDateTime


class TrafficDay(Base):
    """Bytes loaded and uploaded on one day (UTC), by client, category and indexer."""

    __tablename__ = "traffic_days"
    __table_args__ = (UniqueConstraint("day", "client", "category", "indexer"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    client: Mapped[str] = mapped_column(String(32))
    """``qbittorrent`` or ``sabnzbd``."""
    category: Mapped[str] = mapped_column(String(255))
    indexer: Mapped[str] = mapped_column(String(255))
    """Empty: not known."""
    downloaded: Mapped[int] = mapped_column(BigInteger, default=0)
    uploaded: Mapped[int] = mapped_column(BigInteger, default=0)


class TrafficMark(Base):
    """Where one download stood at the last look. A torrent's counters grow; what was added
    since goes to the day. A Usenet job is counted once, when it is done."""

    __tablename__ = "traffic_marks"
    __table_args__ = (UniqueConstraint("client", "download_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client: Mapped[str] = mapped_column(String(32))
    download_id: Mapped[str] = mapped_column(String(255))
    indexer: Mapped[str] = mapped_column(String(255), default="")
    downloaded: Mapped[int] = mapped_column(BigInteger, default=0)
    uploaded: Mapped[int] = mapped_column(BigInteger, default=0)
    seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class DiskDay(Base):
    """The disks of films and series on one day, as last read on that day."""

    __tablename__ = "disk_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    total_bytes: Mapped[int] = mapped_column(BigInteger)
    used_bytes: Mapped[int] = mapped_column(BigInteger)
    library_bytes: Mapped[int] = mapped_column(BigInteger)
    """What films and series themselves take."""
