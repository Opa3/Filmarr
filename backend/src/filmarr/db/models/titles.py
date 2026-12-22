"""Filmarr's own small copy of what the services know about films and series (FP-11).

A **title** is a film or a series. Everything a service reports about it hangs below it:
its entry in Radarr or Sonarr (``title_instances``), the requests in Seerr (``requests``),
the entries in the queue of Radarr or Sonarr (``queue_items``), what lies in the download
clients (``downloads``), the entries in Jellyfin (``library_items``) and the subtitles Bazarr
still misses (``subtitle_states``). Written only by ``core.sync`` and ``core.titles``, see
``docs/datenmodell.md``.

Every row that comes from a service carries ``connection_id``. Deleting the connection
deletes these rows with it (``ON DELETE CASCADE``). Rows that cannot be matched to a title
keep ``title_id`` empty and stay visible as "not matched".
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import StrEnumType, UTCDateTime


class TitleKind(StrEnum):
    MOVIE = "movie"
    SERIES = "series"


class TrackStage(StrEnum):
    """The steps of the track of a title, in this order."""

    REQUESTED = "requested"
    """Somebody asked for it in Seerr."""
    APPROVED = "approved"
    """The request was approved."""
    FOUND = "found"
    """Radarr or Sonarr grabbed a release."""
    DOWNLOADING = "downloading"
    """The download client loads it."""
    IMPORTED = "imported"
    """Radarr or Sonarr put the file in place."""
    AVAILABLE = "available"
    """Jellyfin knows it."""
    SUBTITLES = "subtitles"
    """Bazarr misses no subtitle any more."""


class TitleStatus(StrEnum):
    """Where a title stands, in one word, for lists and for Hermes."""

    REQUESTED = "requested"
    """A request waits for approval."""
    DECLINED = "declined"
    """The request was declined and nothing else is there."""
    APPROVED = "approved"
    """Approved, not yet in Radarr or Sonarr."""
    WANTED = "wanted"
    """In Radarr or Sonarr and monitored, but no release is loaded yet."""
    UNMONITORED = "unmonitored"
    """In Radarr or Sonarr without a file, and not monitored: nothing will happen."""
    UPCOMING = "upcoming"
    """Monitored, but not released yet (a film before its release, a season before it airs)."""
    DOWNLOADING = "downloading"
    IMPORTING = "importing"
    """Loaded, Radarr or Sonarr is about to import it (or waits for a person to do so)."""
    IMPORTED = "imported"
    """The file is there, Jellyfin does not show it yet."""
    PARTIAL = "partial"
    """A series of which some episodes are there and more are missing."""
    AVAILABLE = "available"
    """In Jellyfin. Bazarr still misses subtitles, or is not connected."""
    COMPLETE = "complete"
    """In Jellyfin and no subtitle is missing."""
    REMOVED = "removed"
    """No service knows the title any more. Kept for its history."""


class Title(Base):
    """A film or a series. Its key is ``(kind, tmdb_id)`` as Seerr holds it.

    A series that only Sonarr knows may lack its TMDB ID until another service names it, so
    ``tmdb_id`` and ``tvdb_id`` are each unique per kind and both may be empty.
    """

    __tablename__ = "titles"
    __table_args__ = (
        UniqueConstraint("kind", "tmdb_id", name="uq_titles_kind_tmdb_id"),
        UniqueConstraint("kind", "tvdb_id", name="uq_titles_kind_tvdb_id"),
        Index("ix_titles_kind_imdb_id", "kind", "imdb_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[TitleKind] = mapped_column(StrEnumType(TitleKind))
    tmdb_id: Mapped[int | None] = mapped_column()
    tvdb_id: Mapped[int | None] = mapped_column()
    imdb_id: Mapped[str | None] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(500), default="")
    """Empty until a service names the title (a fresh request in Seerr has no name)."""
    sort_name: Mapped[str] = mapped_column(String(500), default="", index=True)
    original_name: Mapped[str | None] = mapped_column(String(500))
    year: Mapped[int | None] = mapped_column()
    poster_url: Mapped[str | None] = mapped_column(String(1000))
    """Public address of the poster as a service reports it (TMDB, TheTVDB). The browser never
    loads it: Filmarr fetches and keeps the picture."""

    status: Mapped[TitleStatus] = mapped_column(
        StrEnumType(TitleStatus), default=TitleStatus.REMOVED, index=True
    )
    stage: Mapped[TrackStage | None] = mapped_column(StrEnumType(TrackStage))
    """The furthest step of the track that is reached."""
    progress: Mapped[float | None] = mapped_column(Float)
    """0.0 to 1.0 while something loads."""
    problem: Mapped[str | None] = mapped_column(String(32))
    """Why it is stuck (``core.titles.track.Problem``): ``import_blocked``, ``stalled``, ..."""
    problem_detail: Mapped[str | None] = mapped_column(Text)
    """The service's own words about the problem."""
    status_changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    def __repr__(self) -> str:
        return f"<Title {self.id} {self.kind} {self.name!r}>"


class TitleInstance(Base):
    """A title in Radarr (film) or Sonarr (series)."""

    __tablename__ = "title_instances"
    __table_args__ = (UniqueConstraint("connection_id", "service_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = mapped_column(ForeignKey("titles.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[int] = mapped_column()
    """The ID of the film in Radarr or of the series in Sonarr."""
    monitored: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str | None] = mapped_column(String(32))
    """The service's word: ``released``, ``inCinemas`` (Radarr), ``continuing``, ``ended``."""
    quality_profile: Mapped[str | None] = mapped_column(String(255))
    has_file: Mapped[bool] = mapped_column(default=False)
    """Films: the file is there. Series: at least one episode file is there."""
    quality: Mapped[str | None] = mapped_column(String(100))
    """Quality of the film's file (``Bluray-1080p``). Series: ``None``."""
    size_bytes: Mapped[int] = mapped_column(default=0)
    episode_file_count: Mapped[int] = mapped_column(default=0)
    episode_count: Mapped[int] = mapped_column(default=0)
    """Episodes that count (monitored and aired, or with a file), as Sonarr counts them."""
    seasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """Series: ``[{"season": 1, "monitored": true, "files": 8, "episodes": 10, "total": 10,
    "next_airing": "2026-12-12T02:00:00+00:00"}]``. Films: empty."""
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Films: the digital or physical release, else the cinema release. Series: next airing."""
    available: Mapped[bool | None] = mapped_column()
    """Films: whether Radarr searches it yet (``isAvailable``, by its minimum availability).
    ``None``: not known (series)."""
    available_since: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Films: when Filmarr saw Radarr start to search it. ``None``: it did already when first
    seen."""
    path: Mapped[str | None] = mapped_column(String(1000))
    slug: Mapped[str | None] = mapped_column(String(500))
    """Series: the name of the series in the addresses of Sonarr's web UI (``/series/<slug>``).
    Films need none: Radarr's web UI finds a film by its TMDB ID."""
    added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When the title was added to Radarr or Sonarr."""
    file_added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Films: when the file was imported."""
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TitleRequest(Base):
    """A request in Seerr."""

    __tablename__ = "requests"
    __table_args__ = (UniqueConstraint("connection_id", "service_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = mapped_column(ForeignKey("titles.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[int] = mapped_column()
    """The number of the request in Seerr."""
    status: Mapped[str] = mapped_column(String(32), index=True)
    """``pending``, ``approved``, ``declined``, ``failed``, ``completed`` (Seerr's words)."""
    media_status: Mapped[str | None] = mapped_column(String(32))
    """Where Seerr sees the title in the requested quality: ``processing``, ``available``, ..."""
    is_4k: Mapped[bool] = mapped_column(default=False)
    seasons: Mapped[list[int]] = mapped_column(JSON, default=list)
    """Series: the requested seasons. Films: empty."""
    requested_by_id: Mapped[int | None] = mapped_column()
    """The person's account in Seerr."""
    requested_by_name: Mapped[str | None] = mapped_column(String(255))
    decided_by_name: Mapped[str | None] = mapped_column(String(255))
    is_auto_request: Mapped[bool] = mapped_column(default=False)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime)
    """When Seerr last changed the request."""
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class QueueItem(Base):
    """An entry in the queue of Radarr or Sonarr.

    Sonarr has one entry per episode: a season pack is several rows with the same
    ``download_id``.
    """

    __tablename__ = "queue_items"
    __table_args__ = (UniqueConstraint("connection_id", "service_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[int] = mapped_column()
    """The ID of the queue entry in Radarr or Sonarr."""
    item_id: Mapped[int | None] = mapped_column()
    """The film (Radarr) or series (Sonarr) it belongs to. Empty: not matched in the service."""
    download_id: Mapped[str | None] = mapped_column(String(255), index=True)
    """Lower case (``download_key``). Empty: not handed to the client yet (``delay``)."""
    release: Mapped[str] = mapped_column(String(1000))
    season_number: Mapped[int | None] = mapped_column()
    episode_number: Mapped[int | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(64))
    tracked_state: Mapped[str | None] = mapped_column(String(32))
    tracked_status: Mapped[str | None] = mapped_column(String(16))
    messages: Mapped[list[str]] = mapped_column(JSON, default=list)
    """Why it waits, in the service's words."""
    error: Mapped[str | None] = mapped_column(Text)
    protocol: Mapped[str | None] = mapped_column(String(16))
    download_client: Mapped[str | None] = mapped_column(String(255))
    indexer: Mapped[str | None] = mapped_column(String(255))
    quality: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(default=0)
    size_left_bytes: Mapped[int] = mapped_column(default=0)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    estimated_completion: Mapped[datetime | None] = mapped_column(UTCDateTime)
    added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DownloadItem(Base):
    """An entry in SABnzbd or qBittorrent that belongs to films and series."""

    __tablename__ = "downloads"
    __table_args__ = (UniqueConstraint("connection_id", "download_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    """Found through the queue or the history of Radarr and Sonarr. Kept once found."""
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    download_id: Mapped[str] = mapped_column(String(255), index=True)
    """Lower case (``download_key``): the info hash or the ``nzo_id``."""
    protocol: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(1000))
    category: Mapped[str] = mapped_column(String(255), default="")
    state: Mapped[str] = mapped_column(String(32))
    """``queued``, ``downloading``, ``stalled``, ``paused``, ``processing``, ``seeding``,
    ``completed``, ``error`` (``DownloadState``)."""
    client_state: Mapped[str] = mapped_column(String(64))
    stage: Mapped[str | None] = mapped_column(String(32))
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    size_bytes: Mapped[int | None] = mapped_column()
    remaining_bytes: Mapped[int | None] = mapped_column()
    speed: Mapped[int | None] = mapped_column()
    """Bytes per second."""
    eta_seconds: Mapped[int | None] = mapped_column()
    error: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """What only one kind of client has: seeders and availability (torrent), labels (Usenet)."""
    added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LibraryItem(Base):
    """A film or a series in Jellyfin. The same title can be there twice (two libraries)."""

    __tablename__ = "library_items"
    __table_args__ = (UniqueConstraint("connection_id", "item_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    item_id: Mapped[str] = mapped_column(String(64))
    """The ID of the entry in Jellyfin."""
    kind: Mapped[TitleKind] = mapped_column(StrEnumType(TitleKind))
    name: Mapped[str] = mapped_column(String(500))
    year: Mapped[int | None] = mapped_column()
    tmdb_id: Mapped[int | None] = mapped_column()
    tvdb_id: Mapped[int | None] = mapped_column()
    imdb_id: Mapped[str | None] = mapped_column(String(20))
    url: Mapped[str | None] = mapped_column(String(1000))
    """Link into Jellyfin's web UI."""
    episode_count: Mapped[int] = mapped_column(default=0)
    seasons: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    """Series: episodes there per season, ``{"1": 10, "2": 4}`` (JSON keys are text)."""
    size_bytes: Mapped[int | None] = mapped_column()
    """Size of the files, as Jellyfin names it: every film, and the series Sonarr has no files
    of. Empty: not known (yet). What Radarr and Sonarr say about their titles goes first."""
    season_sizes: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    """Series with ``size_bytes``: the same per season, ``{"1": 32212254720}``."""
    added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When Jellyfin added it. Series: the newest episode."""
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SubtitleState(Base):
    """Subtitles Bazarr still misses for a film or a series. No row: nothing is missing."""

    __tablename__ = "subtitle_states"
    __table_args__ = (UniqueConstraint("connection_id", "kind", "service_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[TitleKind] = mapped_column(StrEnumType(TitleKind))
    service_id: Mapped[int] = mapped_column()
    """The ID in Radarr (film) or Sonarr (series), the only IDs Bazarr knows."""
    name: Mapped[str] = mapped_column(String(500))
    missing: Mapped[list[str]] = mapped_column(JSON, default=list)
    """Missing languages as Bazarr writes them (``de``, ``en:forced``, ``en:hi``)."""
    episodes_missing: Mapped[int] = mapped_column(default=0)
    """Series: episodes with at least one missing subtitle."""
    seasons: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    """Series: episodes with a gap per season."""
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
