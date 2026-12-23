"""Sync with Radarr and Sonarr: titles, queue, history and the categories of their clients."""

import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.titles import events
from filmarr.core.titles.index import TitleFacts, TitleIndex
from filmarr.db.models.titles import DownloadItem, QueueItem, Title, TitleInstance, TitleKind
from filmarr.integrations.base import IntegrationError, IntegrationResponseError, ServiceKind
from filmarr.integrations.download_clients.base import download_key
from filmarr.integrations.managers.base import (
    HistoryEvent,
    HistoryRecord,
    Movie,
    Series,
    collect_pages,
)
from filmarr.integrations.managers.base import QueueItem as ServiceQueueItem

from .foreign import foreign_entries
from .run import Run
from .sources import ManagerSource, MovieSource, SeriesSource

logger = logging.getLogger(__name__)

MAX_LOOKUPS = 10
"""Titles a run fetches one by one because the queue or the history names one Filmarr does
not know yet (it was added to Radarr or Sonarr since the last full run)."""
MAX_DATED = 200
"""Series a run dates by their oldest file, one request each. The next run does the rest."""
HISTORY_OVERLAP = timedelta(minutes=2)
"""The history is read from a little before the newest entry seen, in case two entries share
a second. Entries already seen are skipped by their ID."""


def kind_of(manager_kind: ServiceKind) -> TitleKind:
    return TitleKind.MOVIE if manager_kind is ServiceKind.RADARR else TitleKind.SERIES


def _service_name(kind: TitleKind) -> str:
    return "Radarr" if kind is TitleKind.MOVIE else "Sonarr"


# ----------------------------------------------------------------------------- titles


def _movie_facts(movie: Movie) -> TitleFacts:
    return TitleFacts(
        kind=TitleKind.MOVIE,
        tmdb_id=movie.tmdb_id,
        imdb_id=movie.imdb_id,
        name=movie.title,
        original_name=movie.original_title,
        year=movie.year,
        poster_url=movie.poster_url,
    )


def _series_facts(series: Series) -> TitleFacts:
    return TitleFacts(
        kind=TitleKind.SERIES,
        tmdb_id=series.tmdb_id,
        tvdb_id=series.tvdb_id,
        imdb_id=series.imdb_id,
        name=series.title,
        year=series.year,
        poster_url=series.poster_url,
    )


def _fill_movie(instance: TitleInstance, movie: Movie, profile: str | None, now: datetime) -> bool:
    values: dict[str, Any] = {
        "monitored": movie.monitored,
        "status": movie.status.value,
        "has_file": movie.has_file,
        "quality": movie.file.quality.name if movie.file and movie.file.quality else None,
        "size_bytes": movie.size_on_disk_bytes or (movie.file.size_bytes if movie.file else 0),
        "released_at": movie.digital_release or movie.physical_release or movie.in_cinemas,
        "path": movie.path,
        "added_at": movie.added_at,
        "file_added_at": movie.file.added_at if movie.file else None,
        "available": movie.is_available,
    }
    if movie.is_available and instance.available is False:
        values["available_since"] = now
    if profile is not None:
        values["quality_profile"] = profile
    return _assign(instance, values, now)


def _fill_series(
    instance: TitleInstance, series: Series, profile: str | None, now: datetime
) -> bool:
    values: dict[str, Any] = {
        "monitored": series.monitored,
        "status": series.status.value,
        "has_file": series.episode_file_count > 0,
        "quality": None,
        "size_bytes": series.size_on_disk_bytes,
        "episode_file_count": series.episode_file_count,
        "episode_count": series.episode_count,
        "seasons": [
            {
                "season": season.season_number,
                "monitored": season.monitored,
                "files": season.episode_file_count,
                "episodes": season.episode_count,
                "total": season.total_episode_count,
                "size": season.size_on_disk_bytes,
                "next_airing": season.next_airing.isoformat() if season.next_airing else None,
                "previous_airing": (
                    season.previous_airing.isoformat() if season.previous_airing else None
                ),
            }
            for season in series.seasons
        ],
        "released_at": series.next_airing,
        "path": series.path,
        "slug": series.title_slug,
        "added_at": series.added_at,
    }
    if not series.episode_file_count:
        values["file_added_at"] = None  # dated again when files arrive (_date_series)
    if profile is not None:
        values["quality_profile"] = profile
    return _assign(instance, values, now)


def _assign(instance: TitleInstance, values: dict[str, Any], now: datetime) -> bool:
    changed = False
    for name, value in values.items():
        if getattr(instance, name) != value:
            setattr(instance, name, value)
            changed = True
    instance.synced_at = now
    return changed


@dataclass
class _Titles:
    """The instances of one connection while a run works on them."""

    session: AsyncSession
    run: Run
    kind: TitleKind
    index: TitleIndex
    by_service_id: dict[int, TitleInstance]
    profiles: dict[int, str]

    @classmethod
    async def load(
        cls, session: AsyncSession, run: Run, kind: TitleKind, profiles: dict[int, str]
    ) -> "_Titles":
        rows = (
            await session.scalars(
                select(TitleInstance).where(TitleInstance.connection_id == run.connection_id)
            )
        ).all()
        return cls(
            session,
            run,
            kind,
            await TitleIndex.load(session),
            {row.service_id: row for row in rows},
            profiles,
        )

    async def apply(self, item: Movie | Series) -> Title | None:
        """Store what the service says about one film or series."""
        if item.id is None:
            return None
        facts = _movie_facts(item) if isinstance(item, Movie) else _series_facts(item)
        title = await self.index.resolve(facts, authoritative=True)
        if title is None:
            logger.info("%s %d has no ID Filmarr can match, skipped", self.kind, item.id)
            return None
        instance = self.by_service_id.get(item.id)
        is_new = instance is None
        if instance is None:
            instance = TitleInstance(
                title_id=title.id, connection_id=self.run.connection_id, service_id=item.id
            )
            self.session.add(instance)
            self.by_service_id[item.id] = instance
        moved = instance.title_id != title.id
        instance.title_id = title.id
        profile = self.profiles.get(item.quality_profile_id or -1)
        if isinstance(item, Movie):
            changed = _fill_movie(instance, item, profile, self.run.now)
        else:
            changed = _fill_series(instance, item, profile, self.run.now)
        if is_new or moved or changed:
            self.run.touched.add(title.id)
        if is_new and not self.run.baseline:
            service = _service_name(self.kind)
            events.write(
                self.session,
                title,
                events.TITLE_ADDED,
                f"„{events.display_name(title)}“ in {service} hinzugefügt",
                data={"service": service.lower(), "service_id": item.id},
                connection_id=self.run.connection_id,
                occurred_at=events.happened_at(item.added_at, self.run.now),
            )
        return title

    def undated(self) -> list[int]:
        """Series with files whose oldest one Filmarr has not dated yet."""
        return sorted(
            service_id
            for service_id, instance in self.by_service_id.items()
            if instance.episode_file_count and instance.file_added_at is None
        )

    async def remove_missing(self, seen: set[int]) -> int:
        return await self.remove(set(self.by_service_id) - seen)

    async def remove(self, service_ids: set[int]) -> int:
        """Forget these films or series of the service: they are gone from it."""
        removed = 0
        for service_id in sorted(service_ids):
            instance = self.by_service_id.pop(service_id, None)
            if instance is None:
                continue
            title = await self.session.get(Title, instance.title_id)
            await self.session.delete(instance)
            removed += 1
            if title is None:
                continue
            self.run.touched.add(title.id)
            if not self.run.baseline:
                service = _service_name(self.kind)
                events.write(
                    self.session,
                    title,
                    events.TITLE_REMOVED,
                    f"„{events.display_name(title)}“ aus {service} entfernt",
                    data={"service": service.lower(), "service_id": service_id},
                    connection_id=self.run.connection_id,
                    occurred_at=self.run.now,
                )
        return removed


async def sync_titles(manager: ManagerSource, kind: TitleKind, run: Run) -> dict[str, int]:
    """All films of Radarr or all series of Sonarr. Titles gone from the service are noticed."""
    items: Sequence[Movie | Series]
    if kind is TitleKind.MOVIE:
        items = await cast(MovieSource, manager).movies()
    else:
        items = await cast(SeriesSource, manager).all_series()
    profiles = {profile.id: profile.name for profile in await manager.quality_profiles()}
    async with run.session() as session:
        titles = await _Titles.load(session, run, kind, profiles)
        seen: set[int] = set()
        for item in items:
            if item.id is not None and await titles.apply(item) is not None:
                seen.add(item.id)
        removed = await titles.remove_missing(seen)
        undated = titles.undated() if kind is TitleKind.SERIES else []
        await session.commit()
    if undated:
        await _date_series(cast(SeriesSource, manager), run, undated)
    return {"titles": len(seen), "created": len(titles.index.created), "removed": removed}


async def sync_items(
    manager: ManagerSource, kind: TitleKind, run: Run, service_ids: set[int]
) -> dict[str, int]:
    """Some films of Radarr or series of Sonarr, by their ID there (after a webhook). A title
    the service no longer has is removed."""
    fetched: list[Movie | Series] = []
    gone: set[int] = set()
    for service_id in sorted(service_ids)[:MAX_LOOKUPS]:
        try:
            if kind is TitleKind.MOVIE:
                fetched.append(await cast(MovieSource, manager).movie(service_id))
            else:
                fetched.append(await cast(SeriesSource, manager).series(service_id))
        except IntegrationResponseError as error:
            if error.status_code != 404:
                raise
            gone.add(service_id)
    profiles = {profile.id: profile.name for profile in await manager.quality_profiles()}
    async with run.session() as session:
        titles = await _Titles.load(session, run, kind, profiles)
        for item in fetched:
            await titles.apply(item)
        removed = await titles.remove(gone)
        undated = sorted(service_ids & set(titles.undated())) if kind is TitleKind.SERIES else []
        await session.commit()
    if undated:
        await _date_series(cast(SeriesSource, manager), run, undated)
    return {"titles": len(fetched), "removed": removed}


async def _date_series(manager: SeriesSource, run: Run, service_ids: Sequence[int]) -> None:
    """When each of these series got its oldest file, which the list of Sonarr does not say.
    Whether something was never watched counts from then, not from the day Sonarr first heard
    of the series: one wished for long ago whose episodes came yesterday is new."""
    dated: dict[int, datetime] = {}
    failures = 0
    for service_id in service_ids[:MAX_DATED]:
        try:
            files = await manager.episode_files(service_id)
        except IntegrationError as error:
            logger.info("Could not read the files of series %d: %s", service_id, error)
            failures += 1
            if failures >= 3:  # Sonarr is in trouble: the next run asks again
                break
            continue
        failures = 0
        moments = [file.added_at for file in files if file.added_at is not None]
        if moments:
            dated[service_id] = min(moments)
    if not dated:
        return
    async with run.session() as session:
        instances = await session.scalars(
            select(TitleInstance).where(
                TitleInstance.connection_id == run.connection_id,
                TitleInstance.service_id.in_(list(dated)),
            )
        )
        for instance in instances.all():
            instance.file_added_at = dated[instance.service_id]
        await session.commit()


async def _fetch_unknown(
    manager: ManagerSource, kind: TitleKind, ids: set[int]
) -> list[Movie | Series]:
    """Films or series the queue or the history names and Filmarr does not know yet."""
    found: list[Movie | Series] = []
    for service_id in sorted(ids)[:MAX_LOOKUPS]:
        try:
            if kind is TitleKind.MOVIE:
                found.append(await cast(MovieSource, manager).movie(service_id))
            else:
                found.append(await cast(SeriesSource, manager).series(service_id))
        except Exception:  # deleted in between, or the service hiccups: the full run follows
            logger.info("Could not fetch %s %d", kind, service_id, exc_info=True)
    return found


async def _known_items(session: AsyncSession, connection_id: int) -> dict[int, int]:
    """Service ID of a film or series → title, for one connection."""
    rows = await session.execute(
        select(TitleInstance.service_id, TitleInstance.title_id).where(
            TitleInstance.connection_id == connection_id
        )
    )
    return dict(rows.all())


async def _learn(manager: ManagerSource, kind: TitleKind, run: Run, ids: set[int]) -> None:
    """Add the films or series of ``ids`` that Filmarr does not know yet."""
    async with run.session() as session:
        unknown = ids - set(await _known_items(session, run.connection_id))
    if not unknown:
        return
    fetched = await _fetch_unknown(manager, kind, unknown)
    if not fetched:
        return
    async with run.session() as session:
        titles = await _Titles.load(session, run, kind, {})
        for item in fetched:
            await titles.apply(item)
        await session.commit()


# ------------------------------------------------------------------------------ queue


def _item_id(item: ServiceQueueItem | HistoryRecord) -> int | None:
    return item.movie_id if item.movie_id is not None else item.series_id


def _queue_values(item: ServiceQueueItem) -> dict[str, Any]:
    # A status message is a heading (often the file name) with the reasons below it. The
    # reasons are what a person needs; a heading counts only where it stands alone.
    messages = [
        line
        for message in item.status_messages
        for line in (message.messages or (message.title,))
        if line and line != item.title
    ]
    return {
        "item_id": _item_id(item),
        "download_id": download_key(item.download_id) if item.download_id else None,
        "release": item.title,
        "season_number": item.season_number
        if item.season_number is not None
        else (item.episode.season_number if item.episode else None),
        "episode_number": item.episode.episode_number if item.episode else None,
        "status": item.status.value,
        "tracked_state": item.tracked_state.value if item.tracked_state else None,
        "tracked_status": item.tracked_status.value if item.tracked_status else None,
        "messages": list(dict.fromkeys(line for line in messages if line)),
        "error": item.error_message,
        "protocol": item.protocol.value,
        "download_client": item.download_client,
        "indexer": item.indexer,
        "quality": item.quality.name if item.quality else None,
        "size_bytes": item.size_bytes,
        "size_left_bytes": item.size_left_bytes,
        "progress": round(item.progress, 4),
        "estimated_completion": item.estimated_completion,
        "added_at": item.added_at,
    }


async def sync_queue(manager: ManagerSource, kind: TitleKind, run: Run) -> dict[str, int]:
    """The queue of Radarr or Sonarr. Entries that left it are removed."""
    items = await collect_pages(lambda number: manager.queue(page=number))
    async with run.session() as session:
        foreign = await foreign_entries(session, items, run.now)
    if foreign:
        # Downloads of another application in a shared client, which the service lists as
        # unknown. They are not Radarr's or Sonarr's business, so Filmarr does not show them.
        logger.info(
            "%s lists %d download(s) of other applications", run.connection.name, len(foreign)
        )
        items = [item for item in items if item.id not in foreign]
    await _learn(manager, kind, run, {item_id for item in items if (item_id := _item_id(item))})
    async with run.session() as session:
        known = await _known_items(session, run.connection_id)
        rows = {
            row.service_id: row
            for row in (
                await session.scalars(
                    select(QueueItem).where(QueueItem.connection_id == run.connection_id)
                )
            ).all()
        }
        seen: set[int] = set()
        for item in items:
            seen.add(item.id)
            values = _queue_values(item)
            title_id = known.get(values["item_id"]) if values["item_id"] is not None else None
            row = rows.get(item.id)
            if row is None:
                row = QueueItem(
                    connection_id=run.connection_id, service_id=item.id, first_seen_at=run.now
                )
                session.add(row)
                rows[item.id] = row
                changed = True
            else:
                changed = any(getattr(row, name) != value for name, value in values.items())
            for name, value in values.items():
                setattr(row, name, value)
            if row.title_id != title_id:
                if row.title_id is not None:
                    run.touched.add(row.title_id)
                row.title_id = title_id
                changed = True
            row.synced_at = run.now
            if changed and title_id is not None:
                run.touched.add(title_id)
        for service_id, row in rows.items():
            if service_id not in seen:
                if row.title_id is not None:
                    run.touched.add(row.title_id)
                await session.delete(row)
        await session.commit()
    return {"entries": len(items), **({"foreign": len(foreign)} if foreign else {})}


# ---------------------------------------------------------------------------- history

_HISTORY_EVENTS = {
    HistoryEvent.GRABBED: events.RELEASE_GRABBED,
    HistoryEvent.IMPORTED: events.TITLE_IMPORTED,
    HistoryEvent.FOLDER_IMPORTED: events.TITLE_IMPORTED,
    HistoryEvent.FAILED: events.DOWNLOAD_FAILED,
}


def _history_message(event_type: str, title: Title, records: list[HistoryRecord]) -> str:
    name = events.display_name(title)
    seasons = [record.episode.season_number for record in records if record.episode is not None]
    episodes = sum(1 for record in records if record.episode_id or record.episode)
    suffix = (
        f": {events.episodes_text(seasons, episodes)}"
        if title.kind is TitleKind.SERIES and (seasons or episodes)
        else ""
    )
    if event_type == events.RELEASE_GRABBED:
        return f"„{name}“ gefunden{suffix}"
    if event_type == events.TITLE_IMPORTED:
        return f"„{name}“ importiert{suffix}"
    reason = next(
        (record.message or record.reason for record in records if record.message or record.reason),
        None,
    )
    text = f"Download von „{name}“ fehlgeschlagen{suffix}"
    return f"{text}: {reason}" if reason else text


def _history_data(records: list[HistoryRecord], download_id: str) -> dict[str, Any]:
    first = records[0]
    seasons = sorted({record.episode.season_number for record in records if record.episode})
    episodes = sorted(
        {
            (record.episode.season_number, record.episode.episode_number)
            for record in records
            if record.episode
        }
    )
    return {
        "download_id": download_id,
        "release": first.source_title,
        "quality": first.quality.name if first.quality else None,
        "indexer": first.indexer,
        "download_client": first.download_client,
        "protocol": first.protocol.value if first.protocol else None,
        "size_bytes": first.size_bytes,
        "reason": first.message or first.reason,
        "seasons": seasons,
        "episodes": [{"season": season, "episode": episode} for season, episode in episodes],
    }


async def sync_history(manager: ManagerSource, kind: TitleKind, run: Run) -> dict[str, int]:
    """New entries of the history of Radarr or Sonarr since the last run.

    The first run only notes where the history stands. Grabbed, imported and failed downloads
    become events, one per title and download. A film or series with a new import is read again
    at once, so its files are not counted from the last full read.
    """
    if run.baseline or "since" not in run.cursor:
        run.cursor = {"since": run.now.isoformat(), "last_id": run.cursor.get("last_id", 0)}
        return {"records": 0}
    since = datetime.fromisoformat(run.cursor["since"])
    last_id = int(run.cursor.get("last_id", 0))
    records = [
        record
        for record in await manager.history_since(since - HISTORY_OVERLAP)
        if record.id > last_id
    ]
    if not records:
        return {"records": 0}
    await _learn(
        manager, kind, run, {item_id for record in records if (item_id := _item_id(record))}
    )
    groups: dict[tuple[int, str, str], list[HistoryRecord]] = defaultdict(list)
    imported: set[int] = set()
    written = 0
    async with run.session() as session:
        known = await _known_items(session, run.connection_id)
        for record in records:
            event_type = _HISTORY_EVENTS.get(record.event)
            item_id = _item_id(record)
            if event_type is None or item_id is None or item_id not in known:
                continue
            if event_type == events.TITLE_IMPORTED:
                imported.add(item_id)
            download_id = (
                download_key(record.download_id) if record.download_id else f"history:{record.id}"
            )
            groups[(known[item_id], event_type, download_id)].append(record)
            if record.download_id:
                await _link_download(session, download_key(record.download_id), known[item_id])
        for (title_id, event_type, download_id), group in groups.items():
            title = await session.get(Title, title_id)
            if title is None or await events.already_written(
                session, event_type, title_id, download_id
            ):
                continue
            group.sort(key=lambda record: record.date)
            events.write(
                session,
                title,
                event_type,
                _history_message(event_type, title, group),
                data=_history_data(group, download_id),
                connection_id=run.connection_id,
                occurred_at=group[0].date,
            )
            run.touched.add(title_id)
            written += 1
        await session.commit()
    if imported:
        # The files changed. Read the film or series again now instead of at the next full read
        # (``*.titles``, every 15 to 60 minutes), or the track says "4 of 10 imported" while
        # Jellyfin shows all 10.
        await sync_items(manager, kind, run, imported)
    newest = max(records, key=lambda record: record.date)
    run.cursor = {
        "since": max(newest.date, since).isoformat(),
        "last_id": max(record.id for record in records),
    }
    return {"records": len(records), "events": written}


async def _link_download(session: AsyncSession, download_id: str, title_id: int) -> None:
    rows = (
        await session.scalars(
            select(DownloadItem).where(
                DownloadItem.download_id == download_id, DownloadItem.title_id.is_(None)
            )
        )
    ).all()
    for row in rows:
        row.title_id = title_id


# ---------------------------------------------------------------------------- clients


async def sync_client_categories(manager: ManagerSource, run: Run) -> dict[str, int]:
    """The categories Radarr or Sonarr use in SABnzbd and qBittorrent, for the downloads."""
    categories: dict[str, list[str]] = defaultdict(list)
    for client in await manager.download_clients():
        if client.kind is None or not client.enabled:
            continue
        for category in (client.category, client.post_import_category):
            if category and category not in categories[client.kind.value]:
                categories[client.kind.value].append(category)
    run.cursor = {"categories": dict(categories)}
    return {"clients": len(categories)}
