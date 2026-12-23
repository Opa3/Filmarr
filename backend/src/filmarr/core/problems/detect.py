"""Finding what does not go on without a person (FP-14.1 to FP-14.3).

Two kinds of looking:

- ``from_rows`` reads Filmarr's own copy of the services (queue, downloads, requests, titles,
  subtitles, the state of the connections). It asks no service and runs after every sync and
  every minute.
- ``from_readings`` looks at what the services report about themselves and Filmarr does not
  mirror: the health checks of Radarr, Sonarr, Prowlarr and Bazarr, the free space in the root
  folders, blocked indexers. The job ``problems.services`` reads them every ten minutes
  (``core/system/readings.py``, shared with the page "System"); ``from_services`` reads and
  looks in one go.

Each finds ``Candidate`` s, one per cause, and says which causes it looked at (``Findings.scope``,
prefixes of the keys): only those can be found gone. ``store.apply`` turns them into rows.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.connections.state import FAILING
from filmarr.core.settings.sections.problems import ProblemSettings
from filmarr.core.system.readings import (
    HEALTH_KINDS,
    Readings,
    ServiceReading,
    ServiceSource,
    read_services,
)
from filmarr.core.titles.events import TITLE_IMPORTED
from filmarr.core.titles.queries import QueueGroup, queue_groups
from filmarr.db.models.connections import Connection
from filmarr.db.models.events import Event
from filmarr.db.models.problems import ProblemKind
from filmarr.db.models.titles import (
    LibraryItem,
    SubtitleState,
    Title,
    TitleInstance,
    TitleKind,
    TitleRequest,
    TitleStatus,
)
from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.managers.base import HealthLevel

MESSAGES = 5
"""Lines of the service's own words kept per download."""
EPISODES = 50
"""Episodes of a season pack kept in ``data``."""

_MANAGERS = {ServiceKind.RADARR.value, ServiceKind.SONARR.value}
_LOADING_STATES = {None, "downloading"}
"""``tracked_state`` of a queue entry that still loads."""


@dataclass(frozen=True)
class Candidate:
    """One cause, as one detection run sees it."""

    key: str
    kind: ProblemKind
    since: datetime
    """When the cause began, as far as Filmarr can tell."""
    after: timedelta = timedelta()
    """How long the cause has to last before a person is asked."""
    title_id: int | None = None
    connection_id: int | None = None
    download_id: str | None = None
    request_id: int | None = None
    detail: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    covers: tuple[str, ...] | None = None
    """For one cause about several things (titles without subtitles, seasons not found): which
    ones have been waiting long enough. A person who leaves it leaves those; asked again when
    another one joins. ``None``: the cause is about one thing."""
    marker: str | None = None
    """For causes that are a lack of change (no progress): a new marker means something moved,
    so the cause starts again from now."""


@dataclass
class Findings:
    candidates: list[Candidate] = field(default_factory=list)
    scope: set[str] = field(default_factory=set)
    """Prefixes of the keys this run looked at. A row with such a key that is not among the
    candidates is gone."""
    errors: dict[str, str] = field(default_factory=dict)
    """Services that could not be asked, with why (``from_services``)."""


ROW_SCOPE = (
    "import_blocked:",
    "download_failed:",
    "stalled:",
    "not_found:",
    "approval:",
    "request_failed:",
    "not_in_jellyfin:",
    "subtitles:",
    "service:connection:",
)
"""What ``from_rows`` always looks at."""


@dataclass(frozen=True)
class Known:
    """Which services Filmarr has an active connection to, by kind, with the connection's
    ID."""

    connections: dict[ServiceKind, int]

    def has(self, kind: ServiceKind) -> bool:
        return kind in self.connections


# ------------------------------------------------------------------------------- rows


async def from_rows(
    session: AsyncSession, settings: ProblemSettings, *, now: datetime, known: Known
) -> Findings:
    findings = Findings(scope=set(ROW_SCOPE))
    titles = await _titles(session)
    services = await _queue_services(session)
    findings.candidates += _downloads(await queue_groups(session), titles, services, settings, now)
    findings.candidates += await _requests(session, titles)
    findings.candidates += await _not_found(session, titles, settings, now)
    if known.has(ServiceKind.JELLYFIN):
        jellyfin_id = known.connections[ServiceKind.JELLYFIN]
        findings.candidates += _not_in_jellyfin(titles, settings, jellyfin_id)
        findings.candidates += await _episodes_not_in_jellyfin(
            session, titles, settings, jellyfin_id, now
        )
    if known.has(ServiceKind.BAZARR):
        findings.candidates += await _subtitles(session, titles, settings, now)
    findings.candidates += await _connections(session)
    return findings


async def _titles(session: AsyncSession) -> dict[int, Title]:
    found = await session.scalars(select(Title).where(Title.status != TitleStatus.REMOVED))
    return {title.id: title for title in found.all()}


async def _queue_services(session: AsyncSession) -> dict[int, str]:
    """Connection ID → kind: whose queue an entry stands in. That is the service every option
    of the intervention asks. Nothing in the entry itself tells: what Sonarr cannot match
    carries no series, season or episode, just as an unknown film does."""
    rows = await session.execute(select(Connection.id, Connection.kind))
    return {connection_id: kind.value for connection_id, kind in rows.all()}


def _title_facts(title: Title | None) -> dict[str, Any]:
    return {"title_kind": title.kind.value} if title is not None else {}


def _download_facts(group: QueueGroup, service: str) -> dict[str, Any]:
    first = group.first
    messages: list[str] = []
    for entry in group.entries:
        for line in [*(entry.messages or []), entry.error or ""]:
            line = line.strip()
            if line and line not in messages:
                messages.append(line)
    episodes = sorted(
        {
            (entry.season_number, entry.episode_number)
            for entry in group.entries
            if entry.season_number is not None and entry.episode_number is not None
        }
    )
    seasons = sorted({season for season, _ in episodes})
    facts: dict[str, Any] = {
        "service": service,
        "item_id": first.item_id,
        "queue_ids": [entry.service_id for entry in group.entries],
        "release": first.release,
        "quality": first.quality,
        "size_bytes": first.size_bytes or None,
        "protocol": first.protocol,
        "download_client": first.download_client,
        "indexer": first.indexer,
        "messages": messages[:MESSAGES],
        "seasons": seasons,
        "episodes": [[season, episode] for season, episode in episodes[:EPISODES]],
    }
    return {key: value for key, value in facts.items() if value not in (None, [])}


def _downloads(
    groups: Sequence[QueueGroup],
    titles: dict[int, Title],
    services: dict[int, str],
    settings: ProblemSettings,
    now: datetime,
) -> list[Candidate]:
    found: list[Candidate] = []
    stalled_after = timedelta(minutes=settings.stalled_after_minutes)
    for group in groups:
        first = group.first
        if not first.download_id:
            continue  # held back by a delay profile: nothing is loading yet
        title = titles.get(first.title_id or 0)
        service = services[first.connection_id]
        since = min(entry.first_seen_at for entry in group.entries)
        title_id = title.id if title else None
        facts = {**_download_facts(group, service), **_title_facts(title)}
        detail = "; ".join(facts.get("messages", [])) or None
        name = f"{first.connection_id}:{first.download_id}"
        download = group.download
        states = {entry.tracked_state for entry in group.entries}
        if "importBlocked" in states:
            found.append(
                Candidate(
                    f"import_blocked:{name}",
                    ProblemKind.IMPORT_BLOCKED,
                    since,
                    detail=detail,
                    data=facts,
                    title_id=title_id,
                    connection_id=first.connection_id,
                    download_id=first.download_id,
                )
            )
        elif any(
            entry.tracked_status == "error" or entry.status == "failed" for entry in group.entries
        ) or (download is not None and download.state == "error"):
            if download is not None and download.error and download.error not in (detail or ""):
                detail = f"{detail}; {download.error}" if detail else download.error
            found.append(
                Candidate(
                    f"download_failed:{name}",
                    ProblemKind.DOWNLOAD_FAILED,
                    since,
                    detail=detail,
                    data=facts,
                    title_id=title_id,
                    connection_id=first.connection_id,
                    download_id=first.download_id,
                )
            )
        elif states <= _LOADING_STATES:
            marker, reason = _stall_marker(group)
            if marker is None:
                continue
            progress = download.progress if download is not None else first.progress
            found.append(
                Candidate(
                    f"stalled:{name}",
                    ProblemKind.STALLED,
                    now,
                    after=stalled_after,
                    data={**facts, "reason": reason, "progress": round(progress, 4)},
                    marker=marker,
                    title_id=title_id,
                    connection_id=first.connection_id,
                    download_id=first.download_id,
                )
            )
    return found


def _stall_marker(group: QueueGroup) -> tuple[str | None, str]:
    """What has to change for a download to count as moving, and the kind of standstill.
    ``None``: the download is not meant to move (paused, queued, being unpacked)."""
    download = group.download
    if download is not None:
        if download.state in ("stalled", "downloading"):
            left = download.remaining_bytes
            if left is None:
                left = round((download.size_bytes or 0) * (1 - download.progress))
            # What is left is part of the marker also for a stalled download: it may still move
            # a little, and a standstill is only one when nothing at all arrived (a stuck
            # download is let go of by ``heal`` after the time it stood).
            if download.state == "stalled":
                return f"stalled:{left}", "no_data"
            return f"left:{left}", "no_progress"
        return None, ""
    if group.first.status == "downloading":
        return f"left:{group.first.size_left_bytes}", "no_progress"
    return None, ""


async def _requests(session: AsyncSession, titles: dict[int, Title]) -> list[Candidate]:
    rows = await session.scalars(
        select(TitleRequest).where(TitleRequest.status.in_(("pending", "failed")))
    )
    found: list[Candidate] = []
    for request in rows.all():
        title = titles.get(request.title_id)
        facts = {
            "request": request.service_id,
            "requested_by": request.requested_by_name,
            "seasons": list(request.seasons or []),
            "is_4k": request.is_4k or None,
            **_title_facts(title),
        }
        kind = ProblemKind.APPROVAL if request.status == "pending" else ProblemKind.REQUEST_FAILED
        found.append(
            Candidate(
                f"{kind.value}:{request.id}",
                kind,
                request.requested_at if kind is ProblemKind.APPROVAL else request.changed_at,
                title_id=request.title_id,
                connection_id=request.connection_id,
                request_id=request.id,
                data={key: value for key, value in facts.items() if value not in (None, [])},
            )
        )
    return found


async def _not_found(
    session: AsyncSession, titles: dict[int, Title], settings: ProblemSettings, now: datetime
) -> list[Candidate]:
    """Approved titles that Radarr or Sonarr look for and have found nothing for since: a film
    or a series without a file, and requested seasons of a series that have not one."""
    searched = [
        title.id
        for title in titles.values()
        if title.status is TitleStatus.WANTED
        or (title.status is TitleStatus.PARTIAL and title.kind is TitleKind.SERIES)
    ]
    if not searched:
        return []
    requests = await session.scalars(
        select(TitleRequest)
        .where(
            TitleRequest.title_id.in_(searched), TitleRequest.status.in_(("approved", "completed"))
        )
        .order_by(TitleRequest.changed_at.desc(), TitleRequest.id.desc())
    )
    approved: dict[int, list[TitleRequest]] = {}
    for request in requests.all():
        approved.setdefault(request.title_id, []).append(request)
    instances = await session.scalars(
        select(TitleInstance).where(TitleInstance.title_id.in_(list(approved)))
    )
    found: list[Candidate] = []
    for instance in instances.all():
        asked = approved[instance.title_id]
        title = titles[instance.title_id]
        request = asked[0]
        seasons = list(request.seasons or [])
        aired = None
        partial = title.status is TitleStatus.PARTIAL
        if partial:
            empty = _empty_seasons(instance, {number for r in asked for number in r.seasons or []})
            if not empty:
                continue
            seasons = sorted(empty)
            request = next(r for r in asked if set(r.seasons or []) & set(seasons))
            aired = min((moment for moment in empty.values() if moment), default=None)
        # The waiting starts once there is something to find: after it was asked for and added,
        # a film once Radarr searches it, a season once it aired.
        since = max(
            moment
            for moment in (request.changed_at, instance.added_at, instance.available_since, aired)
            if moment is not None
        )
        service = "radarr" if title.kind is TitleKind.MOVIE else "sonarr"
        facts = {
            "service": service,
            "item_id": instance.service_id,
            "request": request.service_id,
            "requested_by": request.requested_by_name,
            "seasons": seasons,
            "partial": partial or None,
            **_title_facts(title),
        }
        after = timedelta(hours=settings.not_found_after_hours)
        covers = None
        if title.kind is TitleKind.SERIES:
            covers = _waiting_seasons(instance, asked, now - after)
        found.append(
            Candidate(
                f"not_found:{title.id}",
                ProblemKind.NOT_FOUND,
                since,
                after=after,
                title_id=title.id,
                connection_id=instance.connection_id,
                request_id=request.id,
                data={key: value for key, value in facts.items() if value not in (None, [])},
                covers=covers,
            )
        )
    return found


def _waiting_seasons(
    instance: TitleInstance, asked: Sequence[TitleRequest], before: datetime
) -> tuple[str, ...]:
    """The empty requested seasons that have been searched for since ``before`` or longer."""
    numbers = {number for request in asked for number in request.seasons or []}
    waiting: list[str] = []
    for number, aired in sorted(_empty_seasons(instance, numbers).items()):
        asked_at = min(r.changed_at for r in asked if number in (r.seasons or []))
        moments = (asked_at, instance.added_at, instance.available_since, aired)
        if max(moment for moment in moments if moment is not None) <= before:
            waiting.append(str(number))
    return tuple(waiting)


def _empty_seasons(instance: TitleInstance, asked: set[int]) -> dict[int, datetime | None]:
    """The requested seasons with aired episodes and not a single file, each with when its
    last episode aired."""
    empty: dict[int, datetime | None] = {}
    for season in instance.seasons:
        number = int(season.get("season", 0))
        if number not in asked or not season.get("monitored"):
            continue
        if int(season.get("episodes", 0)) and not int(season.get("files", 0)):
            aired = season.get("previous_airing")
            empty[number] = datetime.fromisoformat(aired) if aired else None
    return empty


def _not_in_jellyfin(
    titles: dict[int, Title], settings: ProblemSettings, jellyfin_id: int
) -> list[Candidate]:
    after = timedelta(minutes=settings.not_in_jellyfin_after_minutes)
    return [
        Candidate(
            f"not_in_jellyfin:{title.id}",
            ProblemKind.NOT_IN_JELLYFIN,
            title.status_changed_at,
            after=after,
            title_id=title.id,
            connection_id=jellyfin_id,
            data={"service": ServiceKind.JELLYFIN.value, **_title_facts(title)},
        )
        for title in titles.values()
        if title.status is TitleStatus.IMPORTED
    ]


async def _episodes_not_in_jellyfin(
    session: AsyncSession,
    titles: dict[int, Title],
    settings: ProblemSettings,
    jellyfin_id: int,
    now: datetime,
) -> list[Candidate]:
    """Series of which Jellyfin shows fewer episodes than Sonarr has files: a new episode
    that did not arrive, while the series still counts as available.

    Only seasons with an import on record, and only if Jellyfin is short overall as well,
    so a series it merely numbers differently is left alone. Timed from when the gap was
    first seen."""
    series = [
        title.id
        for title in titles.values()
        if title.kind is TitleKind.SERIES and title.status is not TitleStatus.IMPORTED
    ]
    files: dict[int, dict[int, int]] = defaultdict(dict)
    instances = await session.scalars(
        select(TitleInstance).where(TitleInstance.title_id.in_(series))
    )
    for instance in instances.all():
        seasons = files[instance.title_id]
        for season in instance.seasons:
            number = int(season.get("season", 0))
            seasons[number] = max(seasons.get(number, 0), int(season.get("files", 0)))
    there: dict[int, dict[int, int]] = defaultdict(dict)
    overall: dict[int, int] = defaultdict(int)
    items = await session.scalars(select(LibraryItem).where(LibraryItem.title_id.in_(series)))
    for item in items.all():
        if item.title_id is None:
            continue
        overall[item.title_id] = max(overall[item.title_id], item.episode_count)
        counted = there[item.title_id]
        for key, count in item.seasons.items():
            counted[int(key)] = max(counted.get(int(key), 0), count)
    short: dict[int, dict[int, int]] = {}
    for title_id, seasons in files.items():
        gaps = {
            number: count - there[title_id].get(number, 0)
            for number, count in seasons.items()
            if number and count > there[title_id].get(number, 0)  # specials are often unknown
        }
        if gaps and sum(seasons.values()) > overall[title_id]:
            short[title_id] = gaps
    imported: dict[int | None, set[int]] = defaultdict(set)
    records = await session.execute(
        select(Event.title_id, Event.data).where(
            Event.event_type == TITLE_IMPORTED, Event.title_id.in_(list(short))
        )
    )
    for title_id, data in records:
        imported[title_id].update(data.get("seasons") or [])
    found: list[Candidate] = []
    for title_id, gaps in short.items():
        arrived = sorted(number for number in gaps if number in imported[title_id])
        if not arrived:
            continue
        missing = min(
            sum(gaps[number] for number in arrived),
            sum(files[title_id].values()) - overall[title_id],
        )
        facts = {
            "service": ServiceKind.JELLYFIN.value,
            "seasons": arrived,
            "missing": missing,
            **_title_facts(titles[title_id]),
        }
        found.append(
            Candidate(
                f"not_in_jellyfin:{title_id}",
                ProblemKind.NOT_IN_JELLYFIN,
                now,
                after=timedelta(minutes=settings.not_in_jellyfin_after_minutes),
                title_id=title_id,
                connection_id=jellyfin_id,
                data=facts,
            )
        )
    return found


async def _subtitles(
    session: AsyncSession, titles: dict[int, Title], settings: ProblemSettings, now: datetime
) -> list[Candidate]:
    """One intervention for all titles Bazarr has found no subtitle for in time, not one per
    title: a library with gaps would bury everything else under hundreds of cards and
    messages. Which titles, and searching them again, is on the page "Untertitel"."""
    if not settings.subtitles_after_hours:
        return []
    after = timedelta(hours=settings.subtitles_after_hours)
    rows = await session.scalars(select(SubtitleState).where(SubtitleState.title_id.is_not(None)))
    late = [
        state
        for state in rows.all()
        if state.missing and state.title_id in titles and now - state.first_seen_at >= after
    ]
    if not late:
        return []
    facts = {
        "service": ServiceKind.BAZARR.value,
        "count": len({state.title_id for state in late}),
        "languages": sorted({code for state in late for code in state.missing}),
    }
    return [
        Candidate(
            "subtitles:all",
            ProblemKind.SUBTITLES_MISSING,
            min(state.first_seen_at for state in late),
            connection_id=late[0].connection_id,
            data=facts,
            covers=tuple(sorted({str(state.title_id) for state in late})),
        )
    ]


async def _connections(session: AsyncSession) -> list[Candidate]:
    rows = await session.scalars(select(Connection).where(Connection.enabled.is_(True)))
    found: list[Candidate] = []
    for connection in rows.all():
        if connection.state not in FAILING:
            continue
        found.append(
            Candidate(
                f"service:connection:{connection.id}",
                ProblemKind.SERVICE,
                connection.last_ok_at or connection.checked_at or connection.created_at,
                connection_id=connection.id,
                detail=connection.last_error,
                data={
                    "subject": "connection",
                    "service": connection.kind.value,
                    "name": connection.name,
                    "state": connection.state.value,
                },
            )
        )
    return found


# ---------------------------------------------------------------------------- services


_PROWLARR_INDEXER_CHECKS = ("IndexerStatusCheck", "IndexerLongTermStatusCheck")
"""Prowlarr's own checks about failing indexers: the blocked indexers say it in detail."""


async def from_services(
    services: ServiceSource, settings: ProblemSettings, *, now: datetime
) -> Findings:
    """Ask the services with health checks and look at what they say."""
    readings = await read_services(services, now=now, kinds=HEALTH_KINDS)
    return from_readings(readings, settings, now=now)


def from_readings(readings: Readings, settings: ProblemSettings, *, now: datetime) -> Findings:
    """What the services reported about themselves (``core/system/readings.py``)."""
    findings = Findings()
    for kind in HEALTH_KINDS:
        prefix = f"service:health:{kind.value}:"
        if kind in readings.absent:
            # No connection of this kind any more: what it reported is gone with it.
            findings.scope.add(prefix)
            continue
        reading = readings.of(kind)
        if reading is None:
            continue  # not read this round
        if reading.error is not None or reading.config is None:
            findings.errors[kind.value] = reading.error or "?"
            continue
        findings.scope.add(prefix)
        findings.candidates += _candidates(reading, reading.config, settings, now)
    return findings


def _candidates(
    reading: ServiceReading,
    config: ConnectionConfig,
    settings: ProblemSettings,
    now: datetime,
) -> list[Candidate]:
    kind = reading.kind
    prefix = f"service:health:{kind.value}:{config.id}"
    common: dict[str, Any] = {"service": kind.value, "name": config.name}
    found: list[Candidate] = []
    for message in reading.health:
        if message.level.value not in (HealthLevel.WARNING.value, HealthLevel.ERROR.value):
            continue
        if kind is ServiceKind.PROWLARR and message.source in _PROWLARR_INDEXER_CHECKS:
            continue
        found.append(
            Candidate(
                f"{prefix}:check:{message.source}",
                ProblemKind.SERVICE,
                now,
                connection_id=config.id,
                detail=message.message,
                data={
                    **common,
                    "subject": "health",
                    "source": message.source,
                    "level": message.level.value,
                },
            )
        )
    if kind in (ServiceKind.RADARR, ServiceKind.SONARR) and settings.disk_free_min_gb:
        limit = settings.disk_free_min_gb * 1024**3
        for folder in reading.root_folders:
            if folder.free_bytes is None or folder.free_bytes >= limit:
                continue
            found.append(
                Candidate(
                    f"{prefix}:disk:{folder.path}",
                    ProblemKind.SERVICE,
                    now,
                    connection_id=config.id,
                    data={
                        **common,
                        "subject": "disk",
                        "path": folder.path,
                        "free_bytes": folder.free_bytes,
                    },
                )
            )
    for indexer in reading.indexers:
        if not indexer.enabled or not indexer.blocked:
            continue
        found.append(
            Candidate(
                f"{prefix}:indexer:{indexer.id}",
                ProblemKind.SERVICE,
                indexer.first_failure_at or now,
                connection_id=config.id,
                detail=indexer.failure_message,
                data={
                    **common,
                    "subject": "indexer",
                    "indexer_id": indexer.id,
                    "indexer": indexer.name,
                    "until": indexer.disabled_till.isoformat() if indexer.disabled_till else None,
                },
            )
        )
    for issue in reading.issues:
        found.append(
            Candidate(
                f"{prefix}:check:{issue.subject}",
                ProblemKind.SERVICE,
                now,
                connection_id=config.id,
                detail=issue.message,
                data={**common, "subject": "health", "source": issue.subject},
            )
        )
    return found


def known_connections(rows: Iterable[Connection], kinds: Collection[ServiceKind]) -> Known:
    """The active connection of each of ``kinds``."""
    return Known(
        {row.kind: row.id for row in rows if row.enabled and row.kind in kinds},
    )
