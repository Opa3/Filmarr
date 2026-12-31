"""Torrents: which download a file came from, how long it still has to seed, and taking the
torrent out of qBittorrent once all its files are converted."""

import logging
from collections.abc import Collection, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta
from typing import Protocol

from filmarr.core.transcoding.rules import is_torrent, within
from filmarr.db.models.titles import TitleKind
from filmarr.db.models.transcoding import TranscodeItem
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.download_clients.base import Download, DownloadClient, download_key
from filmarr.integrations.managers.base import (
    HistoryEvent,
    HistoryRecord,
    MediaManager,
    MovieManager,
    SeriesManager,
)

logger = logging.getLogger(__name__)

STOPPED_SEEDING = ("pausedUP", "stoppedUP")
"""qBittorrent's words for a finished torrent it no longer seeds (limit reached, or stopped)."""


class Downloads(Protocol):
    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...

    def qbittorrent(self) -> AbstractAsyncContextManager[DownloadClient]: ...

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...


async def lookup_downloads(
    services: Downloads, kind: TitleKind, service_id: int, items: Sequence[TranscodeItem]
) -> None:
    """Fill ``download_id`` of the files of one film or series from its history (empty: the file
    did not come from a download). The items are changed, not stored."""
    missing = [item for item in items if item.download_id is None]
    if not missing:
        return
    records: list[HistoryRecord]
    if kind is TitleKind.MOVIE:
        async with services.radarr() as radarr:
            records = await radarr.history_for_movie(service_id, event=HistoryEvent.IMPORTED)
    else:
        async with services.sonarr() as sonarr:
            records = await sonarr.history_for_series(service_id, event=HistoryEvent.IMPORTED)
    records = sorted(records, key=lambda record: record.date)  # the newest wins
    by_file = {record.file_id: record for record in records if record.file_id is not None}
    by_path = {record.imported_path: record for record in records if record.imported_path}
    for item in missing:
        record = by_file.get(item.file_id) or by_path.get(item.path)
        item.download_id = (record.download_id if record else None) or ""
        if record is not None and record.dropped_path:
            item.before = {**(item.before or {}), "dropped_path": record.dropped_path}


def seeded_enough(torrent: Download, hours: int) -> tuple[bool, timedelta]:
    """Whether a torrent has seeded long enough, and how long it has."""
    details = torrent.torrent
    seeded = (details.seeding_time if details else None) or timedelta(0)
    stopped = torrent.client_state in STOPPED_SEEDING
    return stopped or seeded >= timedelta(hours=hours), seeded


async def seed_wait(
    services: Downloads, item: TranscodeItem, hours: int, now: datetime
) -> tuple[str | None, datetime | None]:
    """Why the file has to wait for its torrent (``None``: it need not), and until when."""
    if hours <= 0 or not is_torrent(item.download_id):
        return None, None
    if await services.config(ServiceKind.QBITTORRENT) is None:
        return "no_qbittorrent", None
    async with services.qbittorrent() as qbittorrent:
        torrent = await qbittorrent.get(item.download_id or "")
    if torrent is None:
        return None, None
    done, seeded = seeded_enough(torrent, hours)
    if done:
        return None, None
    return "seeding", now + timedelta(hours=hours) - seeded


async def queued_hashes(services: Downloads, kind: TitleKind) -> set[str]:
    """The downloads Radarr or Sonarr still have in their queue."""
    found: set[str] = set()
    config = ServiceKind.RADARR if kind is TitleKind.MOVIE else ServiceKind.SONARR
    if await services.config(config) is None:
        return found
    manager: AbstractAsyncContextManager[MediaManager]
    manager = services.radarr() if kind is TitleKind.MOVIE else services.sonarr()
    async with manager as service:
        page = 1
        while True:
            result = await service.queue(page=page, page_size=500)
            found.update(download_key(i.download_id) for i in result.items if i.download_id)
            if page * result.page_size >= result.total or not result.items:
                return found
            page += 1


def _overlap(a: str, b: str) -> bool:
    return within(a, b) or within(b, a)


def why_keep(
    torrent: Download,
    others: Sequence[Download],
    library_paths: Collection[str],
    items: Sequence[TranscodeItem],
    categories: Collection[str] | None,
) -> str | None:
    """Why the torrent and its files must not be deleted, or ``None``."""
    if not torrent.category or (categories is not None and torrent.category not in categories):
        return "category"
    for item in items:
        dropped = (item.before or {}).get("dropped_path")
        if dropped and dropped == item.path:
            return "in_library"
    content = torrent.torrent.content_path if torrent.torrent else None
    if content:
        if any(_overlap(content, path) for path in library_paths):
            return "in_library"
        for other in others:
            path = other.torrent.content_path if other.torrent else None
            same = download_key(other.download_id) == download_key(torrent.download_id)
            if not same and path and _overlap(content, path):
                return "shared"
    return None
