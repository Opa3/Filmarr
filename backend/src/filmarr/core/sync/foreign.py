"""Downloads in the queue of Radarr or Sonarr that are none of theirs.

Radarr and Sonarr list what their download clients report, and a download they cannot match to
a film or series is listed as "unknown" (``Movie title mismatch, automatic import is not
possible``). That is right for a download in their own category that someone added by hand. It
is wrong for one that belongs to another application in the same shared client, an audiobook
in the category of AudioARR for example: Filmarr would ask a person to import it, and the
options of that intervention (remove from the client, block and search again) delete the files
of the other application.

Filmarr reads the clients only in the categories of Radarr and Sonarr (``downloads.py``). An
unmatched queue entry whose download is not among those is not theirs, and is left out here.

The rule only applies when the client's side is certain, so it never hides a real problem
because Filmarr cannot see the client:

- the client's sync has gone through lately and without failure,
- it read the client by category (``scoped`` in its cursor). Without categories it keeps every
  download the queues name, so it could not tell.

A second rule needs no certainty about the categories. An audiobook that someone put in a
category of Radarr is in those categories and so passes the first rule, but what a torrent holds
does not change: the sync looks into the unmatched ones (``content.py``), and one that holds
only audio or books is no film and no series, whatever category it is in. The sync keeps these
in the cursor of the client (``files.audio``), and an unmatched entry for one is left out too.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.sync import SyncState
from filmarr.db.models.titles import DownloadItem
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.download_clients.base import download_key
from filmarr.integrations.managers.base import DownloadProtocol
from filmarr.integrations.managers.base import QueueItem as ServiceQueueItem

FRESH = timedelta(minutes=10)
"""How old the last good sync of a client may be for its list to count."""

_CLIENT = {
    DownloadProtocol.TORRENT: ServiceKind.QBITTORRENT,
    DownloadProtocol.USENET: ServiceKind.SABNZBD,
}
"""Which client a protocol is loaded by (Filmarr knows one of each)."""


def downloads_source(client: ServiceKind) -> str:
    """The name of the sync source that reads ``client``."""
    return f"{client.value}.downloads"


def _audiobooks(state: SyncState | None) -> set[str]:
    """The torrents of a client that hold only audio or books (``sync_downloads`` found them)."""
    if state is None or state.connection_id is None:
        return set()
    files = (state.cursor or {}).get("files") or {}
    return {str(key) for key in files.get("audio") or ()}


def _is_certain(state: SyncState | None, now: datetime) -> bool:
    return (
        state is not None
        and state.connection_id is not None
        and state.last_ok_at is not None
        and state.failures == 0
        and now - state.last_ok_at <= FRESH
        and bool((state.cursor or {}).get("scoped"))
    )


async def foreign_entries(
    session: AsyncSession, items: Sequence[ServiceQueueItem], now: datetime
) -> set[int]:
    """The IDs (in the service) of the unmatched entries of a queue that are not in a category
    of Radarr or Sonarr, or whose torrent holds only audio or books."""
    by_client: dict[ServiceKind, list[ServiceQueueItem]] = defaultdict(list)
    for item in items:
        client = _CLIENT.get(item.protocol)
        if client is None or not item.download_id:
            continue
        if item.movie_id is None and item.series_id is None:
            by_client[client].append(item)
    foreign: set[int] = set()
    for client, entries in by_client.items():
        state = await session.get(SyncState, downloads_source(client))
        audiobooks = _audiobooks(state)
        known: set[str] | None = None
        if state is not None and _is_certain(state, now):
            rows = await session.scalars(
                select(DownloadItem.download_id).where(
                    DownloadItem.connection_id == state.connection_id
                )
            )
            known = set(rows.all())
        for entry in entries:
            key = download_key(entry.download_id or "")
            if key in audiobooks or (known is not None and key not in known):
                foreign.add(entry.id)
    return foreign
