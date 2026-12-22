"""Sync with SABnzbd and qBittorrent: what lies in the clients for films and series."""

from collections.abc import Collection
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.titles import DownloadItem, QueueItem
from filmarr.integrations.download_clients.base import Download, download_key

from .run import Run
from .sources import DownloadSource


def _values(download: Download) -> dict[str, Any]:
    details: dict[str, Any] = {}
    if download.torrent is not None:
        details = {
            "seeders": download.torrent.seeders,
            "seeders_total": download.torrent.seeders_total,
            "leechers": download.torrent.leechers,
            "availability": download.torrent.availability,
            "ratio": download.torrent.ratio,
        }
    elif download.usenet is not None:
        details = {"labels": list(download.usenet.labels), "can_retry": download.usenet.can_retry}
    return {
        "protocol": download.protocol.value,
        "name": download.name,
        "category": download.category,
        "state": download.state.value,
        "client_state": download.client_state,
        "stage": download.stage.value if download.stage else None,
        "progress": round(download.progress, 4),
        "size_bytes": download.size_bytes,
        "remaining_bytes": download.remaining_bytes,
        "speed": download.download_speed,
        "eta_seconds": int(download.eta.total_seconds()) if download.eta is not None else None,
        "error": download.error,
        "details": {key: value for key, value in details.items() if value is not None},
        "added_at": download.added_at,
        "completed_at": download.completed_at,
    }


async def queue_titles(session: AsyncSession) -> dict[str, int | None]:
    """Download ID → title, from the queues of Radarr and Sonarr."""
    rows = await session.execute(
        select(QueueItem.download_id, QueueItem.title_id).where(QueueItem.download_id.is_not(None))
    )
    found: dict[str, int | None] = {}
    for download_id, title_id in rows.all():
        if download_id is not None and (found.get(download_id) is None):
            found[download_id] = title_id
    return found


async def sync_downloads(
    client: DownloadSource, run: Run, categories: Collection[str] | None
) -> dict[str, int]:
    """The downloads of a client that belong to films and series.

    Those are the ones in ``categories`` (the connection's option, else the categories Radarr
    and Sonarr entered for the client) and every one a queue of Radarr or Sonarr names. Without
    categories, only the latter: the clients are shared with other applications.
    """
    downloads = await client.downloads(categories=categories or None)
    # The queue sync looks at this: only a client read by category shows which of the downloads
    # the queues name are in the categories of Radarr and Sonarr (``foreign.py``).
    run.cursor = {**run.cursor, "scoped": bool(categories)}
    async with run.session() as session:
        queued = await queue_titles(session)
        wanted = {
            download_key(download.download_id): download
            for download in downloads
            if categories or download_key(download.download_id) in queued
        }
        rows = {
            row.download_id: row
            for row in (
                await session.scalars(
                    select(DownloadItem).where(DownloadItem.connection_id == run.connection_id)
                )
            ).all()
        }
        for key, download in wanted.items():
            values = _values(download)
            row = rows.get(key)
            if row is None:
                row = DownloadItem(connection_id=run.connection_id, download_id=key)
                session.add(row)
                rows[key] = row
                changed = True
            else:
                changed = any(getattr(row, name) != value for name, value in values.items())
            for name, value in values.items():
                setattr(row, name, value)
            if row.title_id is None and queued.get(key) is not None:
                row.title_id = queued[key]
                changed = True
            row.synced_at = run.now
            if changed and row.title_id is not None:
                run.touched.add(row.title_id)
        for key, row in list(rows.items()):
            if key not in wanted:
                if row.title_id is not None:
                    run.touched.add(row.title_id)
                await session.delete(row)
        await session.commit()
    return {"downloads": len(wanted)}
