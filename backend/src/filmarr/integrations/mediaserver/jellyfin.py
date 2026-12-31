"""Jellyfin as the media server.

Built against the stable API description of Jellyfin, version 12.4.0 (read in 12/2026).
Endpoints used:

- ``GET  /System/Info``             version, name and id of the server; proves the API key
- ``GET  /Library/VirtualFolders``  libraries with their type and folders
- ``GET  /Items``                   films, series and episodes page by page, one entry by id,
                                    the search by name, what arrived last, and with ``userId``
                                    what an account has seen
- ``GET  /Shows/{id}/Episodes``     the episodes of one series
- ``GET  /Sessions``                who is watching
- ``GET  /Users``                   accounts with their last activity
- ``GET  /System/ActivityLog/Entries`` the activity log: who started and stopped what, when
- ``POST /Library/Refresh``         scan all libraries
- ``GET  /ScheduledTasks``          how far that scan is, and how the last one ended
- ``POST /Items/{id}/Refresh``      scan one library, look at one entry again

The API key travels in ``Authorization: MediaBrowser Token="..."``. Jellyfin switches the older
ways (``X-Emby-Token``, the key in the address) off with ``EnableLegacyAuthorization``, and a
key must never be part of an address anyway.

An API key is no account: without ``userId`` Jellyfin answers for all libraries and leaves out
everything that belongs to an account. What an account has seen comes from the same listing
with ``userId`` set.

Jellyfin lists episodes it only knows from the metadata ("missing episodes") next to the ones
that have a file. Filmarr asks for "what has really arrived", so every listing excludes them
(``isMissing=false``).
"""

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from ipaddress import IPv6Address, ip_address
from types import TracebackType
from typing import Any, ClassVar, Self
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
)
from filmarr.integrations.http import build_client, request
from filmarr.integrations.mediaserver.base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ActivityEntry,
    ActivityKind,
    LibraryKind,
    LibraryScan,
    MediaEventKind,
    MediaItem,
    MediaKind,
    MediaLibrary,
    MediaNotFoundError,
    MediaServerEvent,
    MediaServerStatus,
    MediaUser,
    Page,
    PlaybackSession,
    PlayMethod,
    ScanResult,
    WatchState,
)
from filmarr.logging import register_secret

_ITEM_TYPES = {
    MediaKind.MOVIE: "Movie",
    MediaKind.SERIES: "Series",
    MediaKind.EPISODE: "Episode",
}
_KINDS = {name: kind for kind, name in _ITEM_TYPES.items()}
_KINDS_LOWER = {name.lower(): kind for name, kind in _KINDS.items()}
_EVENTS = {kind.value.lower(): kind for kind in MediaEventKind}
_ACTIVITIES = {kind.value: kind for kind in ActivityKind if kind is not ActivityKind.OTHER}

_SCAN_TASK = "RefreshLibrary"
"""Key of the scheduled task behind ``POST /Library/Refresh``. Its name is translated."""
_SCAN_RESULTS = {result.value: result for result in ScanResult}

_ITEM_FIELDS = "ProviderIds,DateCreated,Path"
"""What Jellyfin only sends on request. Name, year, type and runtime always come."""
_SIZE_FIELDS = f"{_ITEM_FIELDS},MediaSources"
"""With the files of an entry, which carry their size. Jellyfin looks them up per entry."""
_SEARCH_LIMIT = 100
_EPISODE_PAGE_SIZE = 200
_MAX_EPISODE_PAGES = 250
"""Stops the loop over the episodes of one series if a server keeps answering with pages."""

_TICKS_PER_MICROSECOND = 10
"""Jellyfin counts time in ticks of 100 nanoseconds."""
_EARLIEST_YEAR = 1970
"""Jellyfin writes "never" as the year 1."""

_GUID = re.compile(r"[0-9a-f]{32}")
_NUMBER = re.compile(r"\d+")
_WHOLE_NUMBER = re.compile(r"-?\d+")
_IMDB_ID = re.compile(r"tt\d+")


# ---------------------------------------------------------------------------- what Jellyfin sends


class _Wire(BaseModel):
    """The parts of Jellyfin's JSON this adapter reads. Everything else is ignored."""

    model_config = ConfigDict(extra="ignore")


class _WireSystemInfo(_Wire):
    id: str = Field(alias="Id", min_length=1)
    version: str = Field(alias="Version", min_length=1)
    server_name: str | None = Field(default=None, alias="ServerName")


class _WireFolder(_Wire):
    item_id: str | None = Field(default=None, alias="ItemId")
    name: str | None = Field(default=None, alias="Name")
    collection_type: str | None = Field(default=None, alias="CollectionType")
    locations: list[str] | None = Field(default=None, alias="Locations")


class _WireStream(_Wire):
    type: str | None = Field(default=None, alias="Type")
    bit_rate: int | None = Field(default=None, alias="BitRate")
    is_external: bool | None = Field(default=None, alias="IsExternal")


class _WireUserData(_Wire):
    played: bool | None = Field(default=None, alias="Played")
    play_count: int | None = Field(default=None, alias="PlayCount")
    last_played_date: str | None = Field(default=None, alias="LastPlayedDate")
    playback_position_ticks: int | None = Field(default=None, alias="PlaybackPositionTicks")
    unplayed_item_count: int | None = Field(default=None, alias="UnplayedItemCount")


class _WireMediaSource(_Wire):
    id: str | None = Field(default=None, alias="Id")
    size: int | None = Field(default=None, alias="Size")


class _WireItem(_Wire):
    id: str = Field(alias="Id", min_length=1)
    name: str | None = Field(default=None, alias="Name")
    type: str | None = Field(default=None, alias="Type")
    server_id: str | None = Field(default=None, alias="ServerId")
    production_year: int | None = Field(default=None, alias="ProductionYear")
    provider_ids: dict[str, Any] | None = Field(default=None, alias="ProviderIds")
    date_created: str | None = Field(default=None, alias="DateCreated")
    run_time_ticks: int | None = Field(default=None, alias="RunTimeTicks")
    path: str | None = Field(default=None, alias="Path")
    location_type: str | None = Field(default=None, alias="LocationType")
    series_id: str | None = Field(default=None, alias="SeriesId")
    series_name: str | None = Field(default=None, alias="SeriesName")
    parent_index_number: int | None = Field(default=None, alias="ParentIndexNumber")
    index_number: int | None = Field(default=None, alias="IndexNumber")
    index_number_end: int | None = Field(default=None, alias="IndexNumberEnd")
    recursive_item_count: int | None = Field(default=None, alias="RecursiveItemCount")
    media_sources: list[_WireMediaSource] | None = Field(default=None, alias="MediaSources")
    media_streams: list[_WireStream] | None = Field(default=None, alias="MediaStreams")
    """Only asked for what plays right now (``/Sessions``)."""
    user_data: _WireUserData | None = Field(default=None, alias="UserData")


class _WireItems(_Wire):
    items: list[_WireItem] = Field(alias="Items")
    total: int | None = Field(default=None, alias="TotalRecordCount")


class _WirePlayState(_Wire):
    position_ticks: int | None = Field(default=None, alias="PositionTicks")
    is_paused: bool | None = Field(default=None, alias="IsPaused")
    play_method: str | None = Field(default=None, alias="PlayMethod")


class _WireTranscoding(_Wire):
    is_video_direct: bool | None = Field(default=None, alias="IsVideoDirect")
    is_audio_direct: bool | None = Field(default=None, alias="IsAudioDirect")
    bitrate: int | None = Field(default=None, alias="Bitrate")
    transcode_reasons: list[str] | str | None = Field(default=None, alias="TranscodeReasons")


class _WireSession(_Wire):
    id: str | None = Field(default=None, alias="Id")
    user_id: str | None = Field(default=None, alias="UserId")
    user_name: str | None = Field(default=None, alias="UserName")
    client: str | None = Field(default=None, alias="Client")
    device_name: str | None = Field(default=None, alias="DeviceName")
    last_activity_date: str | None = Field(default=None, alias="LastActivityDate")
    now_playing_item: _WireItem | None = Field(default=None, alias="NowPlayingItem")
    play_state: _WirePlayState | None = Field(default=None, alias="PlayState")
    transcoding_info: _WireTranscoding | None = Field(default=None, alias="TranscodingInfo")
    remote_end_point: str | None = Field(default=None, alias="RemoteEndPoint")


class _WireActivity(_Wire):
    id: int = Field(alias="Id")
    name: str | None = Field(default=None, alias="Name")
    type: str | None = Field(default=None, alias="Type")
    item_id: str | None = Field(default=None, alias="ItemId")
    date: str | None = Field(default=None, alias="Date")
    user_id: str | None = Field(default=None, alias="UserId")


class _WireActivities(_Wire):
    items: list[_WireActivity] = Field(alias="Items")
    total: int | None = Field(default=None, alias="TotalRecordCount")


class _WireTaskResult(_Wire):
    end_time: str | None = Field(default=None, alias="EndTimeUtc")
    status: str | None = Field(default=None, alias="Status")


class _WireTask(_Wire):
    key: str | None = Field(default=None, alias="Key")
    state: str | None = Field(default=None, alias="State")
    progress: float | None = Field(default=None, alias="CurrentProgressPercentage")
    last: _WireTaskResult | None = Field(default=None, alias="LastExecutionResult")


class _WirePolicy(_Wire):
    is_administrator: bool | None = Field(default=None, alias="IsAdministrator")
    is_disabled: bool | None = Field(default=None, alias="IsDisabled")


class _WireUser(_Wire):
    id: str = Field(alias="Id", min_length=1)
    name: str | None = Field(default=None, alias="Name")
    last_login_date: str | None = Field(default=None, alias="LastLoginDate")
    last_activity_date: str | None = Field(default=None, alias="LastActivityDate")
    policy: _WirePolicy | None = Field(default=None, alias="Policy")


# ------------------------------------------------------------------------------- reading values


def _guid(value: str | None) -> str | None:
    """A Jellyfin id as its API writes it: 32 hex digits, no dashes.

    The webhook plugin writes the same ids with dashes. ``None`` for anything that is no such
    id, and for the id of only zeros that Jellyfin uses for "nobody".
    """
    if not value:
        return None
    compact = value.strip().lower().replace("-", "")
    if _GUID.fullmatch(compact) is None or not compact.strip("0"):
        return None
    return compact


def _utc(value: str | None) -> datetime | None:
    """A time of Jellyfin in UTC. ``None`` if it is missing, unreadable or means "never"."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.year < _EARLIEST_YEAR:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _duration(ticks: int | None) -> timedelta | None:
    if ticks is None or ticks < 0:
        return None
    return timedelta(microseconds=ticks // _TICKS_PER_MICROSECOND)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _whole_number(value: Any) -> int | None:
    """A number that may have arrived as text, as templates of the webhook plugin write it."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = _text(value)
    return int(text) if _WHOLE_NUMBER.fullmatch(text) else None


def _flag(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    return {"true": True, "false": False}.get(_text(value).lower())


def _external_number(value: Any) -> int | None:
    text = _text(value)
    return int(text) if _NUMBER.fullmatch(text) and int(text) > 0 else None


def _imdb_id(value: Any) -> str | None:
    text = _text(value).lower()
    return text if _IMDB_ID.fullmatch(text) else None


def _external_ids(raw: Mapping[str, Any] | None) -> tuple[int | None, int | None, str | None]:
    """``(tmdb_id, tvdb_id, imdb_id)`` from ``ProviderIds``.

    Jellyfin keeps the names of the providers as they were written first ("Tmdb", "tmdb",
    "IMDB"), so they are read without regard to case.
    """
    ids = {str(name).lower(): value for name, value in (raw or {}).items()}
    return (
        _external_number(ids.get("tmdb")),
        _external_number(ids.get("tvdb")),
        _imdb_id(ids.get("imdb")),
    )


def _size(sources: Sequence[_WireMediaSource] | None) -> int | None:
    """The files of an entry together: a film can be there in several versions. ``None`` if
    Jellyfin names no size."""
    sizes = {source.id or str(index): source.size for index, source in enumerate(sources or ())}
    known = [size for size in sizes.values() if size is not None and size > 0]
    return sum(known) if known else None


def _progress(position: timedelta | None, runtime: timedelta | None) -> float | None:
    if position is None or not runtime:
        return None
    return min(max(position / runtime, 0.0), 1.0)


def _play_method(session: _WireSession) -> PlayMethod | None:
    """How the playback reaches the device, read the way Jellyfin's dashboard reads it.

    What the running conversion really does wins over what the app reports: apps report
    "Transcode" for a mere change of container too.
    """
    transcoding = session.transcoding_info
    if transcoding is not None and transcoding.is_video_direct is not None:
        if not transcoding.is_video_direct:
            return PlayMethod.TRANSCODE
        return PlayMethod.REMUX if transcoding.is_audio_direct else PlayMethod.DIRECT_STREAM
    reported = session.play_state.play_method if session.play_state else None
    if reported == "Transcode":
        return PlayMethod.TRANSCODE
    if reported in ("DirectPlay", "DirectStream"):
        # "DirectStream" in the report of an app means the server sends the file unchanged.
        return PlayMethod.DIRECT_PLAY
    return None


def _bitrate(session: _WireSession) -> int | None:
    """Bits per second of what reaches the player: Jellyfin names it for a converted stream;
    otherwise the file is sent as it is, video and sound tracks together."""
    transcoding = session.transcoding_info
    if transcoding is not None and transcoding.bitrate:
        return transcoding.bitrate
    item = session.now_playing_item
    streams = (item.media_streams or []) if item else []
    inside = [stream for stream in streams if not stream.is_external]
    if not any(stream.type == "Video" and stream.bit_rate for stream in inside):
        return None  # the sound alone would say far too little
    return sum(stream.bit_rate or 0 for stream in inside if stream.type in ("Video", "Audio"))


def _remote(address: str | None) -> bool | None:
    """Whether ``address`` is outside the home network. ``None``: no address to tell by."""
    text = (address or "").strip()
    if text.startswith("["):  # [v6]:port
        text = text[1:].partition("]")[0]
    elif text.count(":") == 1:  # v4:port
        text = text.partition(":")[0]
    try:
        parsed = ip_address(text.partition("%")[0])
    except ValueError:
        return None
    if isinstance(parsed, IPv6Address) and parsed.ipv4_mapped is not None:
        parsed = parsed.ipv4_mapped
    return not (parsed.is_private or parsed.is_loopback or parsed.is_link_local)


def _reasons(transcoding: _WireTranscoding | None) -> tuple[str, ...]:
    if transcoding is None or not transcoding.transcode_reasons:
        return ()
    reasons = transcoding.transcode_reasons
    if isinstance(reasons, str):  # flags written as one string
        reasons = reasons.split(",")
    return tuple(reason.strip()[:64] for reason in reasons if reason.strip())


def _library_kind(collection_type: str | None) -> LibraryKind:
    if not collection_type:
        return LibraryKind.MIXED
    try:
        return LibraryKind(collection_type.lower())
    except ValueError:
        return LibraryKind.UNKNOWN


def _encoded(token: str) -> str:
    # Jellyfin URL-decodes the value, so anything but letters and digits is percent-encoded.
    return quote(token, safe="")


def _authorization(token: str) -> str:
    return f'MediaBrowser Token="{_encoded(token)}"'


def _window(start: int, limit: int) -> tuple[int, int]:
    return max(start, 0), min(max(limit, 1), MAX_PAGE_SIZE)


def _listing(kinds: Sequence[MediaKind]) -> dict[str, str]:
    """Query of ``GET /Items`` for everything of these kinds that is really there."""
    return {
        "recursive": "true",
        "includeItemTypes": ",".join(_ITEM_TYPES[kind] for kind in kinds),
        "isMissing": "false",
        # Without this Jellyfin 12 answers a request without an account with the collection in
        # place of every film and series that belongs to one, and those look missing.
        "collapseBoxSetItems": "false",
        "fields": _ITEM_FIELDS,
        "enableImages": "false",
        "enableUserData": "false",
        "enableTotalRecordCount": "false",
    }


# -------------------------------------------------------------------------------------- adapter


class Jellyfin:
    """Reads what Jellyfin has, who watches and who has seen what, and starts scans.

    Nothing but a scan (``scan``, ``refresh_item``) changes anything at Jellyfin.
    """

    kind: ClassVar[ServiceKind] = ServiceKind.JELLYFIN

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        self._system = config.name
        token = config.api_key.get_secret_value().strip() if config.api_key else ""
        self._has_key = bool(token)
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = _authorization(token)
            # Masked in logs as it was entered and as it travels.
            register_secret(token)
            register_secret(_encoded(token))
        self._client = build_client(config.base_url, headers=headers, transport=transport)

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

    # ------------------------------------------------------------------------ server

    async def status(self) -> MediaServerStatus:
        try:
            data = await self._get("/System/Info")
            info = self._parse(_WireSystemInfo, data, "system info")
        except IntegrationError as exc:
            return MediaServerStatus.failed(exc)
        return MediaServerStatus(
            ok=True,
            version=info.version,
            instance_name=_text(info.server_name) or None,
            server_id=_guid(info.id) or info.id,
        )

    async def list_libraries(self) -> list[MediaLibrary]:
        data = await self._get("/Library/VirtualFolders")
        libraries: list[MediaLibrary] = []
        for folder in self._parse_list(_WireFolder, data, "libraries"):
            library_id = _guid(folder.item_id)
            if library_id is None:
                # Without its id a library can neither be listed nor scanned on its own.
                continue
            libraries.append(
                MediaLibrary(
                    id=library_id,
                    name=_text(folder.name),
                    kind=_library_kind(folder.collection_type),
                    locations=tuple(folder.locations or ()),
                )
            )
        return libraries

    # ------------------------------------------------------------------------- items

    async def list_items(
        self,
        kind: MediaKind,
        *,
        start: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
        library_id: str | None = None,
        sizes: bool = False,
    ) -> Page[MediaItem]:
        if kind not in _ITEM_TYPES:
            raise ValueError(f"cannot list entries of the kind {kind.value}")
        start, limit = _window(start, limit)
        query = _listing([kind]) | {
            # Oldest first: what arrives while the pages are read lands behind the last page.
            "sortBy": "DateCreated,SortName",
            "sortOrder": "Ascending",
            "startIndex": str(start),
            "limit": str(limit),
            "enableTotalRecordCount": "true",
        }
        if sizes:
            query["fields"] = _SIZE_FIELDS
        if library_id is not None:
            query["parentId"] = self._known_id(library_id, "library")
        data = await self._get(
            "/Items", query, missing="library" if library_id is not None else None
        )
        wire = self._parse(_WireItems, data, "items")
        items = tuple(self._item(entry) for entry in wire.items)
        return Page[MediaItem](items=items, start=start, total=self._total(wire, start))

    async def list_episodes(self, series_id: str, *, sizes: bool = False) -> list[MediaItem]:
        series = self._known_id(series_id, "series")
        query = {
            "isMissing": "false",
            "fields": _SIZE_FIELDS if sizes else _ITEM_FIELDS,
            "enableImages": "false",
            "enableUserData": "false",
            "limit": str(_EPISODE_PAGE_SIZE),
        }
        episodes: list[MediaItem] = []
        seen: set[str] = set()
        start = 0
        for _ in range(_MAX_EPISODE_PAGES):
            data = await self._get(
                f"/Shows/{series}/Episodes", query | {"startIndex": str(start)}, missing="series"
            )
            wire = self._parse(_WireItems, data, "episodes")
            fresh = [entry for entry in wire.items if entry.id not in seen]
            seen.update(entry.id for entry in fresh)
            episodes.extend(
                self._item(entry) for entry in fresh if entry.location_type != "Virtual"
            )
            start += len(wire.items)
            # The count decides where the end is. Without a count that fits, a page that is
            # not full is the last one.
            counted = wire.total is not None and wire.total >= start
            done = start == wire.total if counted else len(wire.items) < _EPISODE_PAGE_SIZE
            if done or not fresh:
                break
        return episodes

    async def get_item(self, item_id: str) -> MediaItem | None:
        wanted = _guid(item_id)
        if wanted is None:
            return None
        data = await self._get(
            "/Items",
            {
                "ids": wanted,
                "fields": _ITEM_FIELDS,
                "enableImages": "false",
                "enableUserData": "false",
            },
        )
        wire = self._find(self._parse(_WireItems, data, "item"), wanted)
        return self._item(wire) if wire is not None else None

    async def find_titles(
        self,
        kind: MediaKind,
        names: Sequence[str],
        *,
        tmdb_id: int | None = None,
        tvdb_id: int | None = None,
        imdb_id: str | None = None,
    ) -> list[MediaItem]:
        if kind not in (MediaKind.MOVIE, MediaKind.SERIES):
            raise ValueError("only films and series are found by their ids")
        imdb = _imdb_id(imdb_id)
        if tmdb_id is None and tvdb_id is None and imdb is None:
            raise ValueError("an id of TMDB, TVDB or IMDb is needed")

        tried: set[str] = set()
        for name in [names] if isinstance(names, str) else names:
            term = name.strip()
            if not term or term.casefold() in tried:
                continue
            tried.add(term.casefold())
            data = await self._get(
                "/Items", _listing([kind]) | {"searchTerm": term, "limit": str(_SEARCH_LIMIT)}
            )
            found: dict[str, MediaItem] = {}
            for entry in self._parse(_WireItems, data, "search").items:
                item = self._item(entry)
                if (
                    (tmdb_id is not None and item.tmdb_id == tmdb_id)
                    or (tvdb_id is not None and item.tvdb_id == tvdb_id)
                    or (imdb is not None and item.imdb_id == imdb)
                ):
                    found.setdefault(item.id, item)
            if found:
                return list(found.values())
        return []

    async def recently_added(self, *, limit: int = 20) -> list[MediaItem]:
        _, limit = _window(0, limit)
        query = _listing([MediaKind.MOVIE, MediaKind.EPISODE]) | {
            "sortBy": "DateCreated",
            "sortOrder": "Descending",
            "limit": str(limit),
        }
        data = await self._get("/Items", query)
        return [self._item(entry) for entry in self._parse(_WireItems, data, "items").items]

    # ---------------------------------------------------------- sessions and accounts

    async def list_sessions(self) -> list[PlaybackSession]:
        data = await self._get("/Sessions")
        sessions: list[PlaybackSession] = []
        for session in self._parse_list(_WireSession, data, "sessions"):
            if session.now_playing_item is None:
                continue
            item = self._item(session.now_playing_item)
            state = session.play_state
            position = _duration(state.position_ticks) if state else None
            sessions.append(
                PlaybackSession(
                    id=_text(session.id),
                    user_id=_guid(session.user_id),
                    user_name=_text(session.user_name) or None,
                    item=item,
                    device=_text(session.device_name) or None,
                    client=_text(session.client) or None,
                    position=position,
                    progress=_progress(position, item.runtime),
                    paused=bool(state.is_paused) if state else False,
                    method=_play_method(session),
                    bitrate=_bitrate(session),
                    remote=_remote(session.remote_end_point),
                    transcode_reasons=_reasons(session.transcoding_info),
                    last_activity_at=_utc(session.last_activity_date),
                )
            )
        return sessions

    async def list_users(self) -> list[MediaUser]:
        data = await self._get("/Users")
        return [
            MediaUser(
                id=_guid(user.id) or user.id,
                name=_text(user.name),
                last_login_at=_utc(user.last_login_date),
                last_activity_at=_utc(user.last_activity_date),
                is_admin=bool(user.policy.is_administrator) if user.policy else False,
                is_disabled=bool(user.policy.is_disabled) if user.policy else False,
            )
            for user in self._parse_list(_WireUser, data, "accounts")
        ]

    async def watch_state(self, user_id: str, item_id: str) -> WatchState | None:
        user = self._known_id(user_id, "account")
        wanted = _guid(item_id)
        if wanted is None:
            return None
        data = await self._get(
            "/Items",
            {
                "ids": wanted,
                "userId": user,
                "fields": f"{_ITEM_FIELDS},RecursiveItemCount",
                "enableImages": "false",
                "enableUserData": "true",
            },
            missing="account",
        )
        wire = self._find(self._parse(_WireItems, data, "item"), wanted)
        if wire is None:
            return None
        state = self._watch_state(user, wire)
        if state.item.kind is not MediaKind.SERIES:
            return state
        # Jellyfin keeps "when" only per episode: ask for the one that was played last.
        data = await self._get(
            "/Items",
            _listing([MediaKind.EPISODE])
            | {
                "userId": user,
                "parentId": wanted,
                "isPlayed": "true",
                "sortBy": "DatePlayed",
                "sortOrder": "Descending",
                "limit": "1",
                "enableUserData": "true",
            },
            missing="account",
        )
        last = [
            played
            for entry in self._parse(_WireItems, data, "episodes").items
            if entry.user_data and (played := _utc(entry.user_data.last_played_date))
        ]
        return state.model_copy(update={"last_played_at": last[0]}) if last else state

    async def list_watched(
        self, user_id: str, *, start: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[WatchState]:
        user = self._known_id(user_id, "account")
        start, limit = _window(start, limit)
        query = _listing([MediaKind.MOVIE, MediaKind.EPISODE]) | {
            "userId": user,
            "isPlayed": "true",
            "sortBy": "DatePlayed,SortName",
            "sortOrder": "Descending,Ascending",
            "startIndex": str(start),
            "limit": str(limit),
            "enableUserData": "true",
            "enableTotalRecordCount": "true",
        }
        data = await self._get("/Items", query, missing="account")
        wire = self._parse(_WireItems, data, "items")
        states = tuple(self._watch_state(user, entry) for entry in wire.items)
        return Page[WatchState](items=states, start=start, total=self._total(wire, start))

    async def list_started(
        self, user_id: str, *, start: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[WatchState]:
        user = self._known_id(user_id, "account")
        start, limit = _window(start, limit)
        query = _listing([MediaKind.MOVIE, MediaKind.EPISODE]) | {
            "userId": user,
            # "Resumable": Jellyfin keeps a position, which it does from a few percent on and
            # forgets again once the entry counts as watched.
            "filters": "IsResumable",
            "sortBy": "DatePlayed,SortName",
            "sortOrder": "Descending,Ascending",
            "startIndex": str(start),
            "limit": str(limit),
            "enableUserData": "true",
            "enableTotalRecordCount": "true",
        }
        data = await self._get("/Items", query, missing="account")
        wire = self._parse(_WireItems, data, "items")
        states = tuple(self._watch_state(user, entry) for entry in wire.items)
        return Page[WatchState](items=states, start=start, total=self._total(wire, start))

    # ------------------------------------------------------------------- activity log

    async def activity_log(
        self, since: datetime, *, start: int = 0, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[ActivityEntry]:
        start, limit = _window(start, limit)
        moment = since.astimezone(UTC) if since.tzinfo else since.replace(tzinfo=UTC)
        query = {
            "minDate": moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            # Lines of an account only: playbacks always have one, tasks and plugins never.
            "hasUserId": "true",
            "startIndex": str(start),
            "limit": str(limit),
        }
        data = await self._get("/System/ActivityLog/Entries", query)
        wire = self._parse(_WireActivities, data, "activity log")
        entries: list[ActivityEntry] = []
        for line in wire.items:
            at = _utc(line.date)
            if at is None:
                # Every line has its time. Skipping one would shift the pages that follow.
                raise IntegrationResponseError(
                    f"{self._system}: unexpected response format (activity log)"
                )
            raw = _text(line.type)
            entries.append(
                ActivityEntry(
                    id=line.id,
                    kind=_ACTIVITIES.get(raw, ActivityKind.OTHER),
                    type=raw,
                    at=at,
                    user_id=_guid(line.user_id),
                    item_id=_guid(line.item_id),
                    text=_text(line.name),
                )
            )
        if wire.total is None:
            raise IntegrationResponseError(f"{self._system}: unexpected response format (count)")
        total = max(wire.total, start + len(wire.items)) if wire.items else wire.total
        return Page[ActivityEntry](items=tuple(entries), start=start, total=total)

    # -------------------------------------------------------------------------- scans

    async def scan(self, library_id: str | None = None) -> None:
        if library_id is None:
            await self._post("/Library/Refresh")
        else:
            await self._refresh(self._known_id(library_id, "library"), "library")

    async def scan_state(self) -> LibraryScan:
        tasks = self._parse_list(_WireTask, await self._get("/ScheduledTasks"), "tasks")
        task = next((task for task in tasks if task.key == _SCAN_TASK), None)
        if task is None:
            raise IntegrationResponseError(f"{self._system}: no library scan among its tasks")
        # "Cancelling" is a scan that has not stopped yet.
        running = task.state in ("Running", "Cancelling")
        progress = None
        if running and task.progress is not None:
            progress = min(1.0, max(0.0, task.progress / 100))
        last = task.last
        return LibraryScan(
            running=running,
            progress=progress,
            finished_at=_utc(last.end_time) if last else None,
            result=_SCAN_RESULTS.get(last.status or "") if last else None,
        )

    async def refresh_item(self, item_id: str) -> None:
        await self._refresh(self._known_id(item_id, "item"), "item")

    async def _refresh(self, item_id: str, what: str) -> None:
        # "Default" is the dashboard's "scan for new and updated files": new files are picked
        # up and changed ones read again, without fetching metadata that is already there.
        await self._post(
            f"/Items/{item_id}/Refresh",
            {"metadataRefreshMode": "Default", "imageRefreshMode": "Default"},
            missing=what,
        )

    # ----------------------------------------------------------------- links, webhook

    def item_url(self, item_id: str, *, server_id: str | None = None) -> str:
        url = f"{self.config.link_url}/web/#/details?id={quote(item_id, safe='')}"
        if server_id:
            url += f"&serverId={quote(server_id, safe='')}"
        return url

    def parse_webhook(self, payload: Mapping[str, Any]) -> MediaServerEvent | None:
        # The plugin names its values the same in every message, but a template written by
        # hand may not keep the case.
        values = {str(name).lower(): value for name, value in payload.items()}
        kind = _EVENTS.get(_text(values.get("notificationtype")).lower())
        item_kind = _KINDS_LOWER.get(_text(values.get("itemtype")).lower())
        if kind is None or item_kind is None:
            return None
        item_id = _guid(_text(values.get("itemid")))
        if item_id is None:
            raise IntegrationResponseError(
                f"{self._system}: the webhook message does not say which item it is about"
            )

        server_id = _guid(_text(values.get("serverid")))
        tmdb_id, tvdb_id, imdb_id = _external_ids(
            {
                "tmdb": values.get("provider_tmdb"),
                "tvdb": values.get("provider_tvdb"),
                "imdb": values.get("provider_imdb"),
            }
        )
        is_episode = item_kind is MediaKind.EPISODE
        item = MediaItem(
            id=item_id,
            kind=item_kind,
            name=_text(values.get("name")),
            year=_whole_number(values.get("year")),
            tmdb_id=tmdb_id,
            tvdb_id=tvdb_id,
            imdb_id=imdb_id,
            runtime=_duration(_whole_number(values.get("runtimeticks"))) or None,
            url=self.item_url(item_id, server_id=server_id),
            series_id=_guid(_text(values.get("seriesid"))) if is_episode else None,
            series_name=(_text(values.get("seriesname")) or None) if is_episode else None,
            season_number=_whole_number(values.get("seasonnumber")) if is_episode else None,
            episode_number=_whole_number(values.get("episodenumber")) if is_episode else None,
            episode_number_end=(
                _whole_number(values.get("episodenumberend")) if is_episode else None
            ),
        )
        event = MediaServerEvent(
            kind=kind,
            item=item,
            occurred_at=_utc(_text(values.get("utctimestamp"))),
            server_id=server_id,
        )
        if kind is MediaEventKind.ITEM_ADDED:
            return event
        return event.model_copy(
            update={
                "user_id": _guid(_text(values.get("userid"))),
                "user_name": _text(values.get("notificationusername")) or None,
                "device": _text(values.get("devicename")) or None,
                "client": _text(values.get("clientname")) or None,
                "position": _duration(_whole_number(values.get("playbackpositionticks"))),
                "played_to_completion": (
                    _flag(values.get("playedtocompletion"))
                    if kind is MediaEventKind.PLAYBACK_STOP
                    else None
                ),
            }
        )

    # ------------------------------------------------------------------------ helpers

    def _item(self, wire: _WireItem) -> MediaItem:
        kind = _KINDS.get(wire.type or "", MediaKind.OTHER)
        item_id = _guid(wire.id) or wire.id
        tmdb_id, tvdb_id, imdb_id = _external_ids(wire.provider_ids)
        is_episode = kind is MediaKind.EPISODE
        return MediaItem(
            id=item_id,
            kind=kind,
            name=_text(wire.name),
            year=wire.production_year,
            tmdb_id=tmdb_id,
            tvdb_id=tvdb_id,
            imdb_id=imdb_id,
            added_at=_utc(wire.date_created),
            runtime=_duration(wire.run_time_ticks) or None,
            path=wire.path or None,
            size_bytes=_size(wire.media_sources),
            url=self.item_url(item_id, server_id=_guid(wire.server_id)),
            series_id=_guid(wire.series_id) if is_episode else None,
            series_name=(_text(wire.series_name) or None) if is_episode else None,
            season_number=wire.parent_index_number if is_episode else None,
            episode_number=wire.index_number if is_episode else None,
            episode_number_end=wire.index_number_end if is_episode else None,
        )

    def _watch_state(self, user_id: str, wire: _WireItem) -> WatchState:
        data = wire.user_data
        if data is None:
            # For an account Jellyfin knows, every entry carries a state, also one that was
            # never played. Without it the answer was given without regard to the account.
            raise MediaNotFoundError(f"{self._system}: account not found")
        item = self._item(wire)
        is_series = item.kind is MediaKind.SERIES
        return WatchState(
            user_id=user_id,
            item=item,
            # Jellyfin calls a series without a single episode played. Nobody has seen that.
            played=bool(data.played) and not (is_series and wire.recursive_item_count == 0),
            # The count on a series only says how often it was marked as played by hand.
            play_count=0 if is_series else max(data.play_count or 0, 0),
            last_played_at=_utc(data.last_played_date),
            position=_duration(data.playback_position_ticks) or None,
            episodes_total=wire.recursive_item_count if is_series else None,
            episodes_unplayed=data.unplayed_item_count if is_series else None,
        )

    @staticmethod
    def _find(wire: _WireItems, wanted: str) -> _WireItem | None:
        """The entry that was asked for by id, if it is really there.

        Jellyfin skips an id it cannot read and then answers as if none had been given, so the
        first entry of the answer is not necessarily the one that was asked for. An episode
        Jellyfin only knows from the metadata has an id too, but it has not arrived.
        """
        return next(
            (
                entry
                for entry in wire.items
                if _guid(entry.id) == wanted and entry.location_type != "Virtual"
            ),
            None,
        )

    def _total(self, wire: _WireItems, start: int) -> int:
        if wire.total is None:
            # Without the count nobody can tell whether another page follows.
            raise IntegrationResponseError(f"{self._system}: unexpected response format (count)")
        # Something may have arrived between counting and reading: the count never says less
        # than what this page has shown.
        return max(wire.total, start + len(wire.items)) if wire.items else wire.total

    def _known_id(self, value: str, what: str) -> str:
        """The id as Jellyfin writes it. An id of another shape cannot exist there."""
        found = _guid(value)
        if found is None:
            raise MediaNotFoundError(f"{self._system}: {what} not found")
        return found

    def _parse[W: _Wire](self, model: type[W], data: Any, what: str) -> W:
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            raise IntegrationResponseError(
                f"{self._system}: unexpected response format ({what})"
            ) from exc

    def _parse_list[W: _Wire](self, model: type[W], data: Any, what: str) -> list[W]:
        if not isinstance(data, list):
            raise IntegrationResponseError(f"{self._system}: unexpected response format ({what})")
        return [self._parse(model, entry, what) for entry in data]

    def _check_key(self) -> None:
        if not self._has_key:
            raise IntegrationAuthError(f"{self._system}: no API key set")

    async def _get(
        self, path: str, query: Mapping[str, str] | None = None, *, missing: str | None = None
    ) -> Any:
        """``missing`` says what an HTTP 404 means for this call ("series", "account")."""
        response = await self._send("GET", path, query, missing)
        try:
            return response.json()
        except ValueError as exc:
            raise IntegrationResponseError(f"{self._system}: response is not valid JSON") from exc

    async def _post(
        self, path: str, query: Mapping[str, str] | None = None, *, missing: str | None = None
    ) -> None:
        await self._send("POST", path, query, missing)

    async def _send(
        self, method: str, path: str, query: Mapping[str, str] | None, missing: str | None
    ) -> httpx.Response:
        self._check_key()
        try:
            return await request(self._client, method, path, system=self._system, params=query)
        except IntegrationResponseError as exc:
            self._raise_if_missing(exc, missing)
            raise

    def _raise_if_missing(self, exc: IntegrationResponseError, missing: str | None) -> None:
        if missing is not None and exc.status_code == 404:
            raise MediaNotFoundError(
                f"{self._system}: {missing} not found", status_code=404
            ) from exc


def build(
    config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> Jellyfin:
    return Jellyfin(config, transport=transport)
