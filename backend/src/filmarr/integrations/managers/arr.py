"""What Radarr and Sonarr do the same way.

Both descend from the same code and speak the same API dialect (``/api/v3``, the key in the
header ``X-Api-Key``). This module holds the HTTP calls, the resources both have (queue,
history, commands, releases, manual import, blocklist, the instance itself) and the helpers
that read their JSON. ``radarr.py`` and ``sonarr.py`` add films, series and episodes.

Built against the OpenAPI descriptions of Radarr 5/6 and Sonarr 4 (both ``/api/v3``).
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from types import TracebackType
from typing import Any, ClassVar, Self

import httpx

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.http import build_client, request
from filmarr.integrations.managers.base import (
    BlocklistEntry,
    Command,
    CommandResult,
    CommandStatus,
    CustomFormat,
    CustomFormatDraft,
    DiskSpace,
    DownloadProtocol,
    HealthLevel,
    HealthMessage,
    HistoryEvent,
    HistoryRecord,
    ImportCandidate,
    ImportChoice,
    ImportMode,
    Language,
    ManagerDownloadClient,
    MediaFile,
    Page,
    ProfileDraft,
    Quality,
    QualityOption,
    QualityProfile,
    QueueItem,
    QueueStatus,
    Rejection,
    Release,
    RootFolder,
    Saved,
    StatusMessage,
    Tag,
    TrackedDownloadState,
    TrackedDownloadStatus,
    WebhookEpisode,
    WebhookEvent,
    WebhookEventKind,
    WebhookRegistration,
    WebhookSpec,
)
from filmarr.integrations.managers.profiles import (
    canonical_format,
    canonical_profile,
    capped_profile,
    format_wire,
    parse_format,
    profile_wire,
    schema_options,
)
from filmarr.logging import register_secret

API = "/api/v3"

SLOW_TIMEOUT = httpx.Timeout(120.0, connect=10.0)
"""For the calls that take long by nature: the whole library in one answer, and the
interactive search, which waits for every indexer."""

_TIMESPAN = re.compile(
    r"^(?P<sign>-)?(?:(?P<days>\d+)\.)?(?P<hours>\d+):(?P<minutes>\d+):(?P<seconds>\d+(?:\.\d+)?)$"
)
_CLIENT_KINDS = {"qbittorrent": ServiceKind.QBITTORRENT, "sabnzbd": ServiceKind.SABNZBD}
_PROTOCOLS = {
    "1": DownloadProtocol.USENET,
    "2": DownloadProtocol.TORRENT,
    "usenet": DownloadProtocol.USENET,
    "torrent": DownloadProtocol.TORRENT,
}
_WEBHOOK = "Webhook"
_WEBHOOK_METHODS = {1: "POST", 2: "PUT"}

type Json = Mapping[str, Any]


# ------------------------------------------------------------------------- reading JSON
#
# The services leave out what is empty and add fields from version to version, so every
# reader takes "missing" and "wrong type" as "not there" instead of failing. Only the number
# of an entry is required: without it nothing can be done with the entry.


def text(value: object) -> str | None:
    """A string with content, else ``None``."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def number(value: object) -> int | None:
    """A whole number. Sizes come as floating point numbers and are cut."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value == value and abs(value) != float("inf"):
        return int(value)
    return None


def flag(value: object) -> bool:
    return value is True


def moment(value: object) -> datetime | None:
    """A point in time in UTC. The services write ISO 8601 and use the year 1 for "never"."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    parsed = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    return parsed if parsed.year > 1 else None


def day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def span(value: object) -> timedelta | None:
    """A duration as .NET writes it: ``[-][days.]hours:minutes:seconds[.fraction]``."""
    if not isinstance(value, str):
        return None
    match = _TIMESPAN.match(value.strip())
    if match is None:
        return None
    result = timedelta(
        days=int(match["days"] or 0),
        hours=int(match["hours"]),
        minutes=int(match["minutes"]),
        seconds=float(match["seconds"]),
    )
    return -result if match["sign"] else result


def run_time(value: object) -> int | None:
    """``mediaInfo.runTime`` in seconds: ``1:58:03``, or ``44:58`` under an hour."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds or None


def obj(value: object) -> Json:
    return value if isinstance(value, dict) else {}


def objs(value: object) -> list[Json]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def word[E: StrEnum](enum: type[E], value: object) -> E | None:
    """The member of ``enum`` for a word of the service, whatever its case."""
    if not isinstance(value, str):
        return None
    wanted = value.strip().lower()
    return next((member for member in enum if member.value.lower() == wanted), None)


def maybe[T](parse: Callable[[Json], T], value: object) -> T | None:
    """An object inside another one (the episode of a queue entry), if it is there and
    readable. A broken one is left out instead of failing the entry around it."""
    if not isinstance(value, dict) or not value:
        return None
    try:
        return parse(value)
    except (KeyError, TypeError, ValueError):
        return None


def entry_id(raw: Json, key: str = "id") -> int:
    """The number of an entry. Without one the answer is not what it should be."""
    found = number(raw.get(key))
    if found is None:
        raise ValueError(f"entry without {key}")
    return found


def numbers(value: object) -> tuple[int, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(found for item in value if (found := number(item)) is not None)


def iso(value: datetime) -> str:
    """A point in time as the services expect it in a query."""
    if value.tzinfo is None:
        raise ValueError("a point in time needs its time zone")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def boolean(value: bool) -> str:
    return "true" if value else "false"


# --------------------------------------------------------------- parts both services share


def parse_languages(raw: Json) -> tuple[Language, ...]:
    """``languages`` of an entry. Sonarr 3 had a single ``language`` instead."""
    found = objs(raw.get("languages")) or objs([raw.get("language")])
    return tuple(
        Language(id=language_id, name=name)
        for item in found
        if (language_id := number(item.get("id"))) is not None
        and (name := text(item.get("name"))) is not None
    )


def parse_quality(value: object) -> Quality | None:
    """A quality with its revision (``{"quality": {...}, "revision": {...}}``)."""
    quality = obj(obj(value).get("quality"))
    quality_id = number(quality.get("id"))
    name = text(quality.get("name"))
    if quality_id is None or name is None:
        return None
    revision = obj(obj(value).get("revision"))
    modifier = text(quality.get("modifier"))
    return Quality(
        id=quality_id,
        name=name,
        source=text(quality.get("source")),
        resolution=number(quality.get("resolution")) or None,
        modifier=None if modifier == "none" else modifier,
        revision=number(revision.get("version")) or 1,
        real=number(revision.get("real")) or 0,
        is_repack=flag(revision.get("isRepack")),
    )


def quality_json(quality: Quality) -> dict[str, Any]:
    """A quality as the services take it back (manual import)."""
    inner: dict[str, Any] = {"id": quality.id, "name": quality.name}
    if quality.source is not None:
        inner["source"] = quality.source
    if quality.resolution is not None:
        inner["resolution"] = quality.resolution
    if quality.modifier is not None:
        inner["modifier"] = quality.modifier
    return {
        "quality": inner,
        "revision": {
            "version": quality.revision,
            "real": quality.real,
            "isRepack": quality.is_repack,
        },
    }


def custom_format_names(value: object) -> tuple[str, ...]:
    return tuple(name for item in objs(value) if (name := text(item.get("name"))) is not None)


def parse_status_messages(value: object) -> tuple[StatusMessage, ...]:
    messages = []
    for item in objs(value):
        written = item.get("messages")
        lines = tuple(
            line.strip()
            for line in (written if isinstance(written, list) else [])
            if isinstance(line, str) and line.strip()
        )
        title = text(item.get("title"))
        if title is not None or lines:
            messages.append(StatusMessage(title=title or "", messages=lines))
    return tuple(messages)


def parse_rejections(value: object) -> tuple[Rejection, ...]:
    """Reasons of a manual import (``{"reason", "type"}``)."""
    return tuple(
        Rejection(reason=reason, permanent=text(item.get("type")) != "temporary")
        for item in objs(value)
        if (reason := text(item.get("reason"))) is not None
    )


def rejection_texts(value: object) -> tuple[str, ...]:
    """Reasons of a release: plain strings in ``/api/v3``, objects with ``message`` or
    ``reason`` in newer builds."""
    if not isinstance(value, list):
        return ()
    found = []
    for item in value:
        reason = (
            text(item)
            if isinstance(item, str)
            else text(obj(item).get("message")) or text(obj(item).get("reason"))
        )
        if reason is not None:
            found.append(reason)
    return tuple(found)


def parse_media_file(value: object) -> MediaFile | None:
    """``movieFile`` of a film or ``episodeFile`` of an episode."""
    raw = obj(value)
    file_id = number(raw.get("id"))
    if file_id is None:
        return None
    info = obj(raw.get("mediaInfo"))
    return MediaFile(
        id=file_id,
        relative_path=text(raw.get("relativePath")),
        path=text(raw.get("path")),
        size_bytes=number(raw.get("size")) or 0,
        added_at=moment(raw.get("dateAdded")),
        quality=parse_quality(raw.get("quality")),
        languages=parse_languages(raw),
        release_group=text(raw.get("releaseGroup")),
        resolution=text(info.get("resolution")),
        duration_seconds=run_time(info.get("runTime")),
        custom_format_score=number(raw.get("customFormatScore")),
        quality_cutoff_not_met=flag(raw.get("qualityCutoffNotMet")),
    )


def poster_url(raw: Json) -> str | None:
    """The public address of the poster. The local one (``url``) needs the API key."""
    for image in objs(raw.get("images")):
        if text(image.get("coverType")) == "poster" and (found := text(image.get("remoteUrl"))):
            return found
    return text(raw.get("remotePoster"))


def parse_queue_item(raw: Json, **title: Any) -> QueueItem:
    """An entry of the queue. ``title`` adds what only one service has (the episode)."""
    return QueueItem(
        id=entry_id(raw),
        download_id=text(raw.get("downloadId")),
        title=text(raw.get("title")) or "",
        movie_id=number(raw.get("movieId")),
        series_id=number(raw.get("seriesId")),
        season_number=number(raw.get("seasonNumber")),
        episode_id=number(raw.get("episodeId")),
        status=word(QueueStatus, raw.get("status")) or QueueStatus.UNKNOWN,
        tracked_state=word(TrackedDownloadState, raw.get("trackedDownloadState")),
        tracked_status=word(TrackedDownloadStatus, raw.get("trackedDownloadStatus")),
        status_messages=parse_status_messages(raw.get("statusMessages")),
        error_message=text(raw.get("errorMessage")),
        protocol=word(DownloadProtocol, raw.get("protocol")) or DownloadProtocol.UNKNOWN,
        download_client=text(raw.get("downloadClient")),
        indexer=text(raw.get("indexer")),
        quality=parse_quality(raw.get("quality")),
        languages=parse_languages(raw),
        custom_formats=custom_format_names(raw.get("customFormats")),
        custom_format_score=number(raw.get("customFormatScore")) or 0,
        size_bytes=max(number(raw.get("size")) or 0, 0),
        size_left_bytes=max(number(raw.get("sizeleft")) or 0, 0),
        time_left=span(raw.get("timeleft")),
        estimated_completion=moment(raw.get("estimatedCompletionTime")),
        added_at=moment(raw.get("added")),
        output_path=text(raw.get("outputPath")),
        **title,
    )


def parse_history_record(
    raw: Json, events: Mapping[str, HistoryEvent], **title: Any
) -> HistoryRecord:
    """An entry of the history. ``events`` maps the words of the service to ours."""
    happened = moment(raw.get("date"))
    if happened is None:
        raise ValueError("history entry without date")
    # The keys of ``data`` are written differently from version to version (``indexer``,
    # ``Indexer``). ``downloadUrl`` in there can carry a passkey and is never read.
    data = {key.lower(): value for key, value in obj(raw.get("data")).items()}
    event = events.get((text(raw.get("eventType")) or "").lower(), HistoryEvent.UNKNOWN)
    return HistoryRecord(
        id=entry_id(raw),
        event=event,
        date=happened,
        download_id=text(raw.get("downloadId")),
        source_title=text(raw.get("sourceTitle")),
        movie_id=number(raw.get("movieId")),
        series_id=number(raw.get("seriesId")),
        episode_id=number(raw.get("episodeId")),
        quality=parse_quality(raw.get("quality")),
        languages=parse_languages(raw),
        custom_format_score=number(raw.get("customFormatScore")) or 0,
        quality_cutoff_not_met=flag(raw.get("qualityCutoffNotMet")),
        indexer=text(data.get("indexer")),
        download_client=text(data.get("downloadclientname")) or text(data.get("downloadclient")),
        protocol=_PROTOCOLS.get((text(data.get("protocol")) or "").lower()),
        release_group=text(data.get("releasegroup")),
        size_bytes=_count(data.get("size")),
        reason=text(data.get("reason")),
        message=text(data.get("message")),
        dropped_path=text(data.get("droppedpath")),
        imported_path=text(data.get("importedpath")),
        file_id=_count(data.get("fileid")),
        **title,
    )


def _count(value: object) -> int | None:
    """A number that the history keeps as text."""
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return number(value)


def parse_command(raw: Json) -> Command:
    status = word(CommandStatus, raw.get("status"))
    if status is None:
        raise ValueError("command without status")
    return Command(
        id=entry_id(raw),
        name=text(raw.get("name")) or text(raw.get("commandName")) or "",
        status=status,
        result=word(CommandResult, raw.get("result")) or CommandResult.UNKNOWN,
        message=text(raw.get("message")),
        queued_at=moment(raw.get("queued")),
        started_at=moment(raw.get("started")),
        ended_at=moment(raw.get("ended")),
        duration=span(raw.get("duration")),
        exception=text(raw.get("exception")),
    )


def parse_release(raw: Json) -> Release:
    """A hit of the interactive search. The download link and the magnet link stay behind."""
    guid = text(raw.get("guid"))
    indexer_id = number(raw.get("indexerId"))
    if guid is None or indexer_id is None:
        raise ValueError("release without guid or indexer")
    minutes = raw.get("ageMinutes")
    age = (
        timedelta(minutes=float(minutes))
        if isinstance(minutes, int | float) and not isinstance(minutes, bool) and minutes >= 0
        else None
    )
    mapped_season = number(raw.get("mappedSeasonNumber"))
    return Release(
        guid=guid,
        indexer_id=indexer_id,
        indexer=text(raw.get("indexer")),
        title=text(raw.get("title")) or "",
        size_bytes=max(number(raw.get("size")) or 0, 0),
        age=age,
        published_at=moment(raw.get("publishDate")),
        protocol=word(DownloadProtocol, raw.get("protocol")) or DownloadProtocol.UNKNOWN,
        seeders=number(raw.get("seeders")),
        leechers=number(raw.get("leechers")),
        quality=parse_quality(raw.get("quality")),
        languages=parse_languages(raw),
        custom_formats=custom_format_names(raw.get("customFormats")),
        custom_format_score=number(raw.get("customFormatScore")) or 0,
        release_group=text(raw.get("releaseGroup")),
        approved=flag(raw.get("approved")),
        rejected=flag(raw.get("rejected")),
        temporarily_rejected=flag(raw.get("temporarilyRejected")),
        rejections=rejection_texts(raw.get("rejections")),
        download_allowed=raw.get("downloadAllowed") is not False,
        movie_id=number(raw.get("mappedMovieId")) or number(raw.get("movieId")),
        series_id=number(raw.get("mappedSeriesId")) or number(raw.get("seriesId")),
        season_number=mapped_season if mapped_season is not None else _season(raw),
        episode_numbers=numbers(raw.get("mappedEpisodeNumbers"))
        or numbers(raw.get("episodeNumbers")),
        full_season=flag(raw.get("fullSeason")),
    )


def _season(raw: Json) -> int | None:
    """The season a release names. Radarr has no such field, Sonarr writes 0 for "none"
    next to an empty list of episodes."""
    if "seasonNumber" not in raw:
        return None
    found = number(raw.get("seasonNumber"))
    if found == 0 and not flag(raw.get("fullSeason")) and not numbers(raw.get("episodeNumbers")):
        return None
    return found


def parse_import_candidate(raw: Json, **title: Any) -> ImportCandidate:
    path = text(raw.get("path"))
    if path is None:
        raise ValueError("import candidate without path")
    return ImportCandidate(
        id=entry_id(raw),
        path=path,
        relative_path=text(raw.get("relativePath")),
        folder_name=text(raw.get("folderName")),
        name=text(raw.get("name")),
        size_bytes=max(number(raw.get("size")) or 0, 0),
        download_id=text(raw.get("downloadId")),
        quality=parse_quality(raw.get("quality")),
        languages=parse_languages(raw),
        release_group=text(raw.get("releaseGroup")),
        custom_format_score=number(raw.get("customFormatScore")) or 0,
        indexer_flags=number(raw.get("indexerFlags")) or 0,
        release_type=text(raw.get("releaseType")),
        rejections=parse_rejections(raw.get("rejections")),
        season_number=number(raw.get("seasonNumber")),
        **title,
    )


def import_file_json(choice: ImportChoice) -> dict[str, Any]:
    """What both services want to know about a file of a manual import."""
    body: dict[str, Any] = {
        "path": choice.path,
        "quality": quality_json(choice.quality),
        "languages": [{"id": language.id, "name": language.name} for language in choice.languages],
        "indexerFlags": choice.indexer_flags,
    }
    if choice.folder_name is not None:
        body["folderName"] = choice.folder_name
    if choice.release_group is not None:
        body["releaseGroup"] = choice.release_group
    if choice.download_id is not None:
        body["downloadId"] = choice.download_id
    return body


def parse_blocklist_entry(raw: Json) -> BlocklistEntry:
    return BlocklistEntry(
        id=entry_id(raw),
        source_title=text(raw.get("sourceTitle")),
        date=moment(raw.get("date")),
        movie_id=number(raw.get("movieId")),
        series_id=number(raw.get("seriesId")),
        episode_ids=numbers(raw.get("episodeIds")),
        protocol=word(DownloadProtocol, raw.get("protocol")) or DownloadProtocol.UNKNOWN,
        indexer=text(raw.get("indexer")),
        message=text(raw.get("message")),
        quality=parse_quality(raw.get("quality")),
        languages=parse_languages(raw),
    )


def parse_health(raw: Json) -> HealthMessage:
    return HealthMessage(
        source=text(raw.get("source")) or "",
        level=word(HealthLevel, raw.get("type")) or HealthLevel.WARNING,
        message=text(raw.get("message")) or "",
        wiki_url=text(raw.get("wikiUrl")),
    )


def parse_disk_space(raw: Json) -> DiskSpace:
    path = text(raw.get("path"))
    if path is None:
        raise ValueError("disk without path")
    return DiskSpace(
        path=path,
        label=text(raw.get("label")),
        free_bytes=number(raw.get("freeSpace")) or 0,
        total_bytes=number(raw.get("totalSpace")) or 0,
    )


def parse_root_folder(raw: Json) -> RootFolder:
    path = text(raw.get("path"))
    if path is None:
        raise ValueError("root folder without path")
    return RootFolder(
        id=entry_id(raw),
        path=path,
        accessible=flag(raw.get("accessible")),
        free_bytes=number(raw.get("freeSpace")),
        total_bytes=number(raw.get("totalSpace")),
    )


def _language(raw: Json) -> Language:
    return Language(id=entry_id(raw), name=text(raw.get("name")) or "")


def parse_quality_profile(raw: Json) -> QualityProfile:
    return QualityProfile(
        id=entry_id(raw),
        name=text(raw.get("name")) or "",
        upgrade_allowed=flag(raw.get("upgradeAllowed")),
        cutoff=_cutoff_name(raw),
    )


def _cutoff_name(profile: Json) -> str | None:
    """``cutoff`` is the number of a quality or of a group of qualities in ``items``."""
    cutoff = number(profile.get("cutoff"))
    if cutoff is None:
        return None
    for item in objs(profile.get("items")):
        quality = obj(item.get("quality"))
        if number(quality.get("id")) == cutoff and quality:
            return text(quality.get("name"))
        if not quality and number(item.get("id")) == cutoff:
            return text(item.get("name"))
    return None


def parse_tag(raw: Json) -> Tag:
    return Tag(id=entry_id(raw), label=text(raw.get("label")) or "")


def provider_fields(raw: Json) -> dict[str, Any]:
    """The settings of a download client or a notification: ``fields`` is a list of
    ``{"name", "value"}``, and a setting without a value has no ``value`` at all."""
    return {
        name: item.get("value")
        for item in objs(raw.get("fields"))
        if (name := text(item.get("name"))) is not None
    }


def parse_download_client(raw: Json, *, category_prefix: str) -> ManagerDownloadClient:
    """A download client of the instance. ``category_prefix`` is ``movie`` or ``tv``: the
    services name the field of the category after what they manage.

    Only the fields named here are read. Passwords and API keys of the clients stay behind.
    """
    fields = provider_fields(raw)
    implementation = text(raw.get("implementation")) or ""
    host = text(fields.get("host"))
    port = number(fields.get("port"))
    use_ssl = flag(fields.get("useSsl"))
    url_base = (text(fields.get("urlBase")) or "").strip("/") or None
    address = None
    if host is not None:
        address = f"{'https' if use_ssl else 'http'}://{host}"
        address += f":{port}" if port is not None else ""
        address += f"/{url_base}" if url_base else ""
    return ManagerDownloadClient(
        id=entry_id(raw),
        name=text(raw.get("name")) or implementation,
        implementation=implementation,
        kind=_CLIENT_KINDS.get(implementation.lower()),
        protocol=word(DownloadProtocol, raw.get("protocol")) or DownloadProtocol.UNKNOWN,
        enabled=flag(raw.get("enable")),
        priority=number(raw.get("priority")) or 1,
        host=host,
        port=port,
        use_ssl=use_ssl,
        url_base=url_base,
        address=address,
        category=text(fields.get(f"{category_prefix}Category")) or text(fields.get("category")),
        post_import_category=text(fields.get(f"{category_prefix}ImportedCategory")),
        remove_completed=flag(raw.get("removeCompletedDownloads")),
        remove_failed=flag(raw.get("removeFailedDownloads")),
    )


# ------------------------------------------------------------------------------- webhooks

COMMON_WEBHOOK_EVENTS: Mapping[str, WebhookEventKind] = {
    "test": WebhookEventKind.TEST,
    "grab": WebhookEventKind.GRAB,
    "download": WebhookEventKind.IMPORT,
    "rename": WebhookEventKind.RENAME,
    "health": WebhookEventKind.HEALTH,
    "healthrestored": WebhookEventKind.HEALTH_RESTORED,
    "applicationupdate": WebhookEventKind.APPLICATION_UPDATE,
    "manualinteractionrequired": WebhookEventKind.MANUAL_INTERACTION,
}
"""``eventType`` of a webhook call, in lower case, where both services say the same."""

COMMON_WEBHOOK_FLAGS: Mapping[WebhookEventKind, tuple[str, ...]] = {
    WebhookEventKind.GRAB: ("onGrab",),
    WebhookEventKind.IMPORT: ("onDownload", "onUpgrade"),
    WebhookEventKind.RENAME: ("onRename",),
    WebhookEventKind.HEALTH: ("onHealthIssue", "includeHealthWarnings"),
    WebhookEventKind.HEALTH_RESTORED: ("onHealthRestored",),
    WebhookEventKind.APPLICATION_UPDATE: ("onApplicationUpdate",),
    WebhookEventKind.MANUAL_INTERACTION: ("onManualInteractionRequired",),
}
"""The switches of a notification that turn an event on. The first one decides whether a
webhook that is already entered listens to the event."""


def parse_webhook_registration(
    raw: Json, flags: Mapping[WebhookEventKind, tuple[str, ...]]
) -> WebhookRegistration:
    """A notification of the kind webhook. The password and the values of the headers are
    not read."""
    fields = provider_fields(raw)
    return WebhookRegistration(
        id=entry_id(raw),
        name=text(raw.get("name")) or "",
        url=text(fields.get("url")),
        method=_WEBHOOK_METHODS.get(number(fields.get("method")) or 1, "POST"),
        events=frozenset(kind for kind, names in flags.items() if flag(raw.get(names[0]))),
        username=text(fields.get("username")),
        has_password=text(fields.get("password")) is not None,
        header_names=tuple(
            key
            for item in objs(fields.get("headers"))
            if (key := text(item.get("key"))) is not None
        ),
    )


def webhook_json(
    spec: WebhookSpec, flags: Mapping[WebhookEventKind, tuple[str, ...]]
) -> dict[str, Any]:
    """A webhook as the services take it as a new notification."""
    fields: list[dict[str, Any]] = [
        {"name": "url", "value": spec.url},
        {"name": "method", "value": 1},
        {"name": "username", "value": spec.username or ""},
        {"name": "password", "value": spec.password.get_secret_value() if spec.password else ""},
    ]
    if spec.headers:
        headers = [
            {"key": key, "value": value.get_secret_value()} for key, value in spec.headers.items()
        ]
        fields.append({"name": "headers", "value": headers})
    switches = {name: kind in spec.events for kind, names in flags.items() for name in names}
    return {
        "name": spec.name,
        "implementation": _WEBHOOK,
        "configContract": "WebhookSettings",
        "fields": fields,
        "tags": [],
        **switches,
    }


def _webhook_episode(raw: Json) -> WebhookEpisode:
    season_number = number(raw.get("seasonNumber"))
    episode_number = number(raw.get("episodeNumber"))
    if season_number is None or episode_number is None:
        raise ValueError("episode without season or number")
    return WebhookEpisode(
        id=entry_id(raw),
        season_number=season_number,
        episode_number=episode_number,
        title=text(raw.get("title")),
        air_date_utc=moment(raw.get("airDateUtc")),
    )


def parse_webhook_event(payload: object, kinds: Mapping[str, WebhookEventKind]) -> WebhookEvent:
    """The body of a webhook call. ``kinds`` maps ``eventType`` (lower case) to our words.

    Raises ``ValueError`` when the body is no JSON object. An event this code does not know
    comes back as ``unknown`` with whatever could be read.
    """
    if not isinstance(payload, dict):
        raise ValueError("the body of a webhook call has to be a JSON object")
    event_type = text(payload.get("eventType")) or ""
    kind = kinds.get(event_type.lower(), WebhookEventKind.UNKNOWN)
    if kind is WebhookEventKind.IMPORT and "episodeFiles" in payload:
        # Sonarr calls both "Download": one file of a download, and the download as a whole.
        kind = WebhookEventKind.IMPORT_COMPLETE
    common = {
        "kind": kind,
        "event_type": event_type,
        "instance_name": text(payload.get("instanceName")),
    }
    if kind is WebhookEventKind.TEST:
        return WebhookEvent(**common)

    movie = obj(payload.get("movie"))
    series = obj(payload.get("series"))
    title = movie or series
    release = obj(payload.get("release"))
    download = obj(payload.get("downloadInfo"))
    file = obj(payload.get("movieFile")) or obj(payload.get("episodeFile"))
    files = [file] if file else objs(payload.get("episodeFiles"))
    return WebhookEvent(
        **common,
        movie_id=number(movie.get("id")) or None,
        series_id=number(series.get("id")) or None,
        tmdb_id=number(title.get("tmdbId")) or None,
        tvdb_id=number(series.get("tvdbId")) or None,
        imdb_id=text(title.get("imdbId")),
        title=text(title.get("title")),
        year=number(title.get("year")) or None,
        episodes=tuple(
            episode
            for item in objs(payload.get("episodes"))
            if (episode := maybe(_webhook_episode, item)) is not None
        ),
        download_id=text(payload.get("downloadId")),
        download_client=text(payload.get("downloadClient")),
        release_title=text(release.get("releaseTitle")) or text(download.get("title")),
        indexer=text(release.get("indexer")) or text(download.get("indexer")),
        quality=text(release.get("quality"))
        or text(file.get("quality"))
        or text(download.get("quality")),
        size_bytes=number(release.get("size"))
        or number(download.get("size"))
        or number(file.get("size"))
        or None,
        is_upgrade=flag(payload.get("isUpgrade")),
        file_paths=tuple(path for item in files if (path := text(item.get("path"))) is not None),
        files_deleted=flag(payload.get("deletedFiles")),
        delete_reason=text(payload.get("deleteReason")),
        tracked_status=word(TrackedDownloadStatus, payload.get("downloadStatus")),
        status_messages=parse_status_messages(payload.get("downloadStatusMessages")),
        health_level=word(HealthLevel, payload.get("level")),
        message=text(payload.get("message")),
        wiki_url=text(payload.get("wikiUrl")),
        previous_version=text(payload.get("previousVersion")),
        new_version=text(payload.get("newVersion")),
    )


# ------------------------------------------------------------------ why a call was refused


def refusal_text(response: httpx.Response) -> str | None:
    """The service's own words from an answer that refuses a call.

    Rejected input comes as a list of ``{"propertyName", "errorMessage"}``, everything else as
    ``{"message": ...}``. ``http.request`` cuts the text and masks every known secret.
    """
    try:
        payload = response.json()
    except ValueError:
        return None
    if isinstance(payload, list):
        parts = [text(item.get("errorMessage")) for item in objs(payload)]
        found = "; ".join(dict.fromkeys(part for part in parts if part is not None))
    else:
        found = text(obj(payload).get("message")) or text(obj(payload).get("error")) or ""
    return " ".join(found.split()) or None


# ----------------------------------------------------------------------------- the adapter


@dataclass(frozen=True)
class Dialect:
    """Where Radarr and Sonarr use different words for the same thing."""

    app_name: str
    """What ``system/status`` has to report: the same address may answer as another *arr."""
    category_prefix: str
    """``movie`` or ``tv``: how the fields of a download client's categories begin."""
    unknown_items_parameter: str
    """The switch of the queue for downloads without a title."""
    history_events: Mapping[HistoryEvent, tuple[str, int]]
    """Each event with the word of the service and its number. Answers carry the word, the
    filters of the history take the number."""
    missing_search: str
    cutoff_search: str
    """Names of the commands that search for everything missing or below the cutoff."""
    webhook_events: Mapping[str, WebhookEventKind]
    """``eventType`` of a webhook call, in lower case, with our word for it."""
    webhook_flags: Mapping[WebhookEventKind, tuple[str, ...]]
    """The switches of a notification that turn each event on."""
    rescan_command: str
    """The command that reads a title's folder again."""
    rescan_parameter: str
    """``movieId`` or ``seriesId``."""
    file_resource: str
    """``moviefile`` or ``episodefile``."""
    search_options: Mapping[str, Any] = field(default_factory=dict)
    entry_parameters: Mapping[str, str] = field(default_factory=dict)
    """Added to calls for the queue and the history (Sonarr: send the episode along)."""


class ArrAdapter:
    """Everything ``MediaManager`` asks for. ``Radarr`` and ``Sonarr`` fill in the rest."""

    kind: ClassVar[ServiceKind]
    dialect: ClassVar[Dialect]

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        self.name = config.name
        headers = {"X-Api-Key": config.api_key.get_secret_value()} if config.api_key else {}
        self._client = build_client(config.base_url, headers=headers, transport=transport)
        self._events_by_word = {
            service_word.lower(): event
            for event, (service_word, _) in self.dialect.history_events.items()
        }

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    # --------------------------------------------------------------------------- HTTP

    async def _call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: object = None,
        slow: bool = False,
    ) -> httpx.Response:
        options: dict[str, Any] = {}
        if params:
            options["params"] = {key: value for key, value in params.items() if value is not None}
        if json is not None:
            options["json"] = json
        if slow:
            options["timeout"] = SLOW_TIMEOUT
        # Radarr and Sonarr say in the body why they refuse a call ("This movie has already
        # been added", "try searching again"), and a person needs exactly that.
        return await request(
            self._client,
            method,
            f"{API}{path}",
            system=self.name,
            refusal_message=refusal_text,
            **options,
        )

    async def _json(self, method: str, path: str, **options: Any) -> Any:
        response = await self._call(method, path, **options)
        try:
            return response.json()
        except ValueError as exc:
            raise IntegrationResponseError(
                f"{self.name}: response is not valid JSON", status_code=response.status_code
            ) from exc

    def _unexpected(self, what: str) -> IntegrationResponseError:
        return IntegrationResponseError(f"{self.name}: unexpected answer ({what})")

    def _read[T](self, parse: Callable[[Json], T], raw: object, what: str) -> T:
        if not isinstance(raw, dict):
            raise self._unexpected(what)
        try:
            return parse(raw)
        except (KeyError, TypeError, ValueError) as exc:
            raise self._unexpected(what) from exc

    async def _one[T](
        self, parse: Callable[[Json], T], method: str, path: str, *, what: str, **options: Any
    ) -> T:
        return self._read(parse, await self._json(method, path, **options), what)

    async def _many[T](
        self, parse: Callable[[Json], T], path: str, *, what: str, **options: Any
    ) -> list[T]:
        payload = await self._json("GET", path, **options)
        if not isinstance(payload, list):
            raise self._unexpected(what)
        return [self._read(parse, raw, what) for raw in payload]

    async def _paged[T](
        self,
        parse: Callable[[Json], T],
        path: str,
        *,
        what: str,
        page: int,
        page_size: int,
        params: Mapping[str, Any] | None = None,
    ) -> Page[T]:
        payload = await self._json(
            "GET",
            path,
            params={"page": max(page, 1), "pageSize": max(page_size, 1), **(params or {})},
        )
        records = payload.get("records") if isinstance(payload, dict) else None
        if not isinstance(records, list):
            raise self._unexpected(what)
        return Page(
            items=tuple(self._read(parse, raw, what) for raw in records),
            page=number(payload.get("page")) or max(page, 1),
            page_size=number(payload.get("pageSize")) or max(page_size, 1),
            total=number(payload.get("totalRecords")) or 0,
        )

    # ------------------------------------------------------------------- the instance

    async def status(self) -> ServiceStatus:
        try:
            payload = await self._json("GET", "/system/status")
        except IntegrationError as exc:
            return ServiceStatus.failed(exc)
        app = text(obj(payload).get("appName"))
        version = text(obj(payload).get("version"))
        expected = self.dialect.app_name
        if app is None or app.lower() != expected.lower():
            # Radarr, Sonarr and their relatives answer on the same path.
            other = f" (it is {app})" if app else ""
            return ServiceStatus(
                ok=False,
                version=version,
                message=f"{self.name}: the address answers, but it is not {expected}{other}",
            )
        return ServiceStatus(
            ok=True, version=version, instance_name=text(obj(payload).get("instanceName"))
        )

    async def health(self) -> list[HealthMessage]:
        return await self._many(parse_health, "/health", what="health")

    async def disk_space(self) -> list[DiskSpace]:
        return await self._many(parse_disk_space, "/diskspace", what="disk space")

    async def root_folders(self) -> list[RootFolder]:
        return await self._many(parse_root_folder, "/rootfolder", what="root folders")

    async def quality_profiles(self) -> list[QualityProfile]:
        return await self._many(parse_quality_profile, "/qualityprofile", what="quality profiles")

    async def tags(self) -> list[Tag]:
        return await self._many(parse_tag, "/tag", what="tags")

    async def languages(self) -> list[Language]:
        return await self._many(_language, "/language", what="languages")

    async def quality_options(self) -> list[QualityOption]:
        schema = await self._json("GET", "/qualityprofile/schema")
        if not isinstance(schema, dict):
            raise self._unexpected("quality profile schema")
        return schema_options(schema)

    async def custom_formats(self) -> list[CustomFormat]:
        payload = await self._json("GET", "/customformat")
        if not isinstance(payload, list):
            raise self._unexpected("custom formats")
        found = [parse_format(raw) for raw in payload if isinstance(raw, dict)]
        return [entry for entry in found if entry is not None]

    async def save_custom_format(self, draft: CustomFormatDraft) -> Saved:
        payload = await self._json("GET", "/customformat")
        existing = next(
            (
                raw
                for raw in objs(payload)
                if text(raw.get("name")) == draft.name and number(raw.get("id")) is not None
            ),
            None,
        )
        if existing is None:
            created = await self._json("POST", "/customformat", json=format_wire(draft))
            return Saved(id=entry_id(obj(created)), created=True, changed=True)
        format_id = entry_id(existing)
        wire = format_wire(draft, format_id)
        if canonical_format(existing) == canonical_format(wire):
            return Saved(id=format_id, created=False, changed=False)
        await self._call("PUT", f"/customformat/{format_id}", json=wire)
        return Saved(id=format_id, created=False, changed=True)

    async def delete_custom_format(self, format_id: int) -> None:
        await self._call("DELETE", f"/customformat/{format_id}")

    async def save_quality_profile(self, draft: ProfileDraft) -> Saved:
        schema = await self._json("GET", "/qualityprofile/schema")
        if not isinstance(schema, dict):
            raise self._unexpected("quality profile schema")
        formats = {entry.name: entry.id for entry in await self.custom_formats()}
        try:
            wire = profile_wire(draft, schema, formats)
        except ValueError as exc:
            raise IntegrationResponseError(f"{self.name}: cannot write the profile: {exc}") from exc
        existing = next(
            (
                raw
                for raw in objs(await self._json("GET", "/qualityprofile"))
                if text(raw.get("name")) == draft.name and number(raw.get("id")) is not None
            ),
            None,
        )
        if existing is None:
            created = await self._json("POST", "/qualityprofile", json=wire)
            return Saved(id=entry_id(obj(created)), created=True, changed=True)
        profile_id = entry_id(existing)
        wire["id"] = profile_id
        if canonical_profile(existing) == canonical_profile(wire):
            return Saved(id=profile_id, created=False, changed=False)
        await self._call("PUT", f"/qualityprofile/{profile_id}", json=wire)
        return Saved(id=profile_id, created=False, changed=True)

    async def cap_quality_profile(self, profile_id: int, max_resolution: int) -> int:
        profile = await self._json("GET", f"/qualityprofile/{profile_id}")
        if not isinstance(profile, dict):
            raise self._unexpected("quality profile")
        try:
            wire = capped_profile(profile, max_resolution)
        except ValueError as exc:
            raise IntegrationResponseError(f"{self.name}: cannot cap the profile: {exc}") from exc
        if wire is None:
            return profile_id
        existing = next(
            (
                raw
                for raw in objs(await self._json("GET", "/qualityprofile"))
                if text(raw.get("name")) == wire["name"] and number(raw.get("id")) is not None
            ),
            None,
        )
        if existing is None:
            created = await self._json("POST", "/qualityprofile", json=wire)
            return entry_id(obj(created))
        copy_id = entry_id(existing)
        wire["id"] = copy_id
        if canonical_profile(existing) != canonical_profile(wire):
            await self._call("PUT", f"/qualityprofile/{copy_id}", json=wire)
        return copy_id

    async def rescan(self, title_id: int) -> None:
        await self._start(self.dialect.rescan_command, **{self.dialect.rescan_parameter: title_id})

    async def set_file_quality(self, file_id: int, quality: Quality) -> None:
        path = f"/{self.dialect.file_resource}/{file_id}"
        current = await self._json("GET", path)
        if not isinstance(current, dict):
            raise self._unexpected("file")
        await self._call("PUT", path, json={**current, "quality": quality_json(quality)})

    async def download_clients(self) -> list[ManagerDownloadClient]:
        def parse(raw: Json) -> ManagerDownloadClient:
            return parse_download_client(raw, category_prefix=self.dialect.category_prefix)

        return await self._many(parse, "/downloadclient", what="download clients")

    # -------------------------------------------------------------------------- queue

    def _queue_item(self, raw: Json) -> QueueItem:
        return parse_queue_item(raw)

    async def queue(
        self, *, page: int = 1, page_size: int = 200, include_unknown: bool = True
    ) -> Page[QueueItem]:
        return await self._paged(
            self._queue_item,
            "/queue",
            what="queue",
            page=page,
            page_size=page_size,
            params={
                self.dialect.unknown_items_parameter: boolean(include_unknown),
                **self.dialect.entry_parameters,
            },
        )

    async def remove_from_queue(
        self,
        queue_id: int,
        *,
        remove_from_client: bool,
        blocklist: bool,
        skip_redownload: bool,
        change_category: bool = False,
    ) -> None:
        # All switches are sent. Left out, the service would remove the download from the
        # client (its default), which the caller may not have meant.
        await self._call(
            "DELETE",
            f"/queue/{queue_id}",
            params={
                "removeFromClient": boolean(remove_from_client),
                "blocklist": boolean(blocklist),
                "skipRedownload": boolean(skip_redownload),
                "changeCategory": boolean(change_category),
            },
        )

    # ------------------------------------------------------------------------ history

    def _history_record(self, raw: Json) -> HistoryRecord:
        return parse_history_record(raw, self._events_by_word)

    def _event_number(self, event: HistoryEvent | None) -> int | None:
        if event is None:
            return None
        if event not in self.dialect.history_events:
            raise ValueError(f"{self.dialect.app_name} has no history event {event.value}")
        return self.dialect.history_events[event][1]

    async def history(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        events: Sequence[HistoryEvent] = (),
        download_id: str | None = None,
    ) -> Page[HistoryRecord]:
        return await self._paged(
            self._history_record,
            "/history",
            what="history",
            page=page,
            page_size=page_size,
            params={
                "sortKey": "date",
                "sortDirection": "descending",
                "eventType": [self._event_number(event) for event in events] or None,
                "downloadId": download_id,
                **self.dialect.entry_parameters,
            },
        )

    async def history_since(
        self, since: datetime, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]:
        return await self._many(
            self._history_record,
            "/history/since",
            what="history",
            params={
                "date": iso(since),
                "eventType": self._event_number(event),
                **self.dialect.entry_parameters,
            },
        )

    async def mark_failed(self, grab_id: int) -> None:
        await self._call("POST", f"/history/failed/{grab_id}", slow=True)

    # ----------------------------------------------------------------------- commands

    async def _start(self, name: str, **body: Any) -> Command:
        return await self._one(
            parse_command, "POST", "/command", what="command", json={"name": name, **body}
        )

    async def search_missing(self) -> Command:
        return await self._start(self.dialect.missing_search, **self.dialect.search_options)

    async def search_cutoff_unmet(self) -> Command:
        return await self._start(self.dialect.cutoff_search, **self.dialect.search_options)

    async def command(self, command_id: int) -> Command:
        return await self._one(parse_command, "GET", f"/command/{command_id}", what="command")

    async def refresh_downloads(self) -> Command:
        return await self._start("RefreshMonitoredDownloads")

    # ----------------------------------------------------------------------- releases

    def _release(self, raw: Json) -> Release:
        return parse_release(raw)

    async def _releases(self, **params: int) -> list[Release]:
        return await self._many(
            self._release, "/release", what="releases", params=params, slow=True
        )

    async def _grab(
        self, guid: str, indexer_id: int, download_client_id: int | None, **title: int | None
    ) -> None:
        body: dict[str, Any] = {"guid": guid, "indexerId": indexer_id}
        if download_client_id is not None:
            body["downloadClientId"] = download_client_id
        body.update({key: value for key, value in title.items() if value is not None})
        # The service fetches the release from the indexer before it answers.
        await self._call("POST", "/release", json=body, slow=True)

    # ------------------------------------------------------------------ manual import

    def _import_candidate(self, raw: Json) -> ImportCandidate:
        return parse_import_candidate(raw)

    def _import_file(self, choice: ImportChoice) -> dict[str, Any]:
        raise NotImplementedError

    async def import_candidates(self, download_id: str) -> list[ImportCandidate]:
        return await self._many(
            self._import_candidate,
            "/manualimport",
            what="manual import",
            params={"downloadId": download_id, "filterExistingFiles": boolean(False)},
        )

    async def manual_import(
        self, files: Sequence[ImportChoice], *, mode: ImportMode = ImportMode.AUTO
    ) -> Command:
        if not files:
            raise ValueError("a manual import needs at least one file")
        return await self._start(
            "ManualImport",
            files=[self._import_file(choice) for choice in files],
            importMode=mode.value,
        )

    # ---------------------------------------------------------------------- blocklist

    async def blocklist(self, *, page: int = 1, page_size: int = 50) -> Page[BlocklistEntry]:
        return await self._paged(
            parse_blocklist_entry,
            "/blocklist",
            what="blocklist",
            page=page,
            page_size=page_size,
            params={"sortKey": "date", "sortDirection": "descending"},
        )

    async def remove_from_blocklist(self, entry_ids: Sequence[int]) -> None:
        if entry_ids:
            await self._call("DELETE", "/blocklist/bulk", json={"ids": list(entry_ids)})

    # ----------------------------------------------------------------------- webhooks

    def _webhook(self, raw: Json) -> WebhookRegistration:
        return parse_webhook_registration(raw, self.dialect.webhook_flags)

    async def webhooks(self) -> list[WebhookRegistration]:
        notifications = await self._json("GET", "/notification")
        if not isinstance(notifications, list):
            raise self._unexpected("notifications")
        return [
            self._read(self._webhook, raw, "notifications")
            for raw in notifications
            if text(obj(raw).get("implementation")) == _WEBHOOK
        ]

    async def create_webhook(self, spec: WebhookSpec, *, test: bool = True) -> WebhookRegistration:
        # The service may quote what it was given when it refuses the entry.
        for secret in (spec.password, *spec.headers.values()):
            if secret is not None:
                register_secret(secret.get_secret_value())
        return await self._one(
            self._webhook,
            "POST",
            "/notification",
            what="notification",
            # Without the test the service saves the entry unseen.
            params=None if test else {"forceSave": boolean(True)},
            json=webhook_json(spec, self.dialect.webhook_flags),
            # With the test it calls the address first and waits for the answer.
            slow=True,
        )

    async def delete_webhook(self, webhook_id: int) -> None:
        await self._call("DELETE", f"/notification/{webhook_id}")

    def parse_webhook(self, payload: Mapping[str, Any]) -> WebhookEvent:
        return parse_webhook_event(payload, self.dialect.webhook_events)
