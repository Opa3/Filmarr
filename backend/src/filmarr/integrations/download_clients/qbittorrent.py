"""qBittorrent adapter (WebAPI v2), the torrent download client.

Written against qBittorrent 5.0 to 5.2 (WebAPI 2.11 to 2.14) and tolerant of the names of 4.x
(``pausedDL``, ``torrents/pause``).

Three ways to get in, chosen by what the connection holds:

* API key (qBittorrent 5.2.0 and newer): sent as ``Authorization: Bearer`` with every request,
  no session. It wins if a user name is stored as well.
* User name and password: a cookie session via ``auth/login``. The session is renewed on its
  own when qBittorrent answers 401 or 403, for example after it restarted. The cookie is
  registered as a secret.
* Neither: requests go out as they are. That works when qBittorrent is set to skip the login
  for Filmarr's address.

qBittorrent bans an address after a few failed logins. Adapters live only for a moment, so the
memory of a rejection is kept here for all of them: credentials that qBittorrent rejected are
not tried again for ``LOGIN_COOLDOWN``.

Filmarr adds no torrents. It reads all of them and changes only torrents of the categories the
caller names. Category names are compared exactly as qBittorrent writes them, a subcategory
(``movies/4k``) is a category of its own. The address of the tracker and the magnet link of a
torrent carry its passkey and never leave this module.
"""

import asyncio
import hashlib
import math
import re
from collections.abc import Collection, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from time import monotonic
from types import TracebackType
from typing import Any, ClassVar, Self

import httpx

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.download_clients.base import (
    ClientOverview,
    ConnectionState,
    Download,
    DownloadProtocol,
    DownloadStage,
    DownloadState,
    InvalidDownloadIdError,
    TorrentDetails,
    category_names,
    download_key,
    required_categories,
    without_link_secrets,
)
from filmarr.integrations.http import build_client, request
from filmarr.logging import register_secret

API_KEY_MIN_VERSION = "5.2.0"

LOGIN_COOLDOWN = timedelta(minutes=5)
"""How long rejected credentials are not tried again, by any adapter of this process."""

_INFINITE_ETA = 8_640_000
"""What qBittorrent reports as the time left when it cannot tell."""
_TEXT_LIMIT = 500
_HASH = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_VERSION = re.compile(r"v?(\d+(?:\.\d+)+\S*)")

_STATES: dict[str, tuple[DownloadState, DownloadStage | None]] = {
    # Still loading
    "allocating": (DownloadState.DOWNLOADING, None),
    "downloading": (DownloadState.DOWNLOADING, None),
    "forcedDL": (DownloadState.DOWNLOADING, None),
    "metaDL": (DownloadState.DOWNLOADING, None),
    "forcedMetaDL": (DownloadState.DOWNLOADING, None),
    "stalledDL": (DownloadState.STALLED, None),
    "queuedDL": (DownloadState.QUEUED, None),
    "stoppedDL": (DownloadState.PAUSED, None),
    "pausedDL": (DownloadState.PAUSED, None),  # the name before qBittorrent 5.0
    # Busy with the files
    "checkingDL": (DownloadState.PROCESSING, DownloadStage.VERIFYING),
    "checkingUP": (DownloadState.PROCESSING, DownloadStage.VERIFYING),
    "checkingResumeData": (DownloadState.PROCESSING, DownloadStage.VERIFYING),
    "moving": (DownloadState.PROCESSING, DownloadStage.MOVING),
    # Complete, the files are final
    "uploading": (DownloadState.SEEDING, None),
    "forcedUP": (DownloadState.SEEDING, None),
    "stalledUP": (DownloadState.SEEDING, None),
    "queuedUP": (DownloadState.SEEDING, None),
    "stoppedUP": (DownloadState.COMPLETED, None),
    "pausedUP": (DownloadState.COMPLETED, None),  # the name before qBittorrent 5.0
    # Broken
    "error": (DownloadState.ERROR, None),
    "missingFiles": (DownloadState.ERROR, None),
    "unknown": (DownloadState.ERROR, None),
}

_STATE_ERRORS = {
    "error": "qBittorrent reports an error for this torrent",
    "missingFiles": "The files of this torrent are missing in the download folder",
    "unknown": "qBittorrent cannot tell the state of this torrent",
}

_rejected: dict[tuple[str, str], tuple[float, str, int | None]] = {}
"""Credentials qBittorrent rejected, by address and a hash of the credentials: until when (on
the monotonic clock) they are not tried again, what the error said and its HTTP status."""


def forget_refusals() -> None:
    """Try rejected credentials again at once. For tests."""
    _rejected.clear()


class QBittorrent:
    """``DownloadClient`` for qBittorrent."""

    kind: ClassVar[ServiceKind] = ServiceKind.QBITTORRENT
    protocol: ClassVar[DownloadProtocol] = DownloadProtocol.TORRENT

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        self._system = config.name or "qBittorrent"
        self._api_key = config.api_key.get_secret_value() if config.api_key else ""
        self._username = config.username or ""
        self._password = config.password.get_secret_value() if config.password else ""
        register_secret(self._api_key)
        register_secret(self._password)

        base_url = config.base_url.rstrip("/")
        # qBittorrent's protection against forged requests wants a Referer that matches the
        # address it is called by.
        headers = {"Referer": base_url}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        self._client = build_client(config.base_url, headers=headers, transport=transport)

        self._uses_session = not self._api_key and bool(self._username or self._password)
        self._credentials: tuple[str, str] | None = None
        if self._api_key or self._uses_session:
            secret = self._api_key or f"{self._username}\n{self._password}"
            self._credentials = (base_url, hashlib.sha256(secret.encode()).hexdigest())
        self._login_lock = asyncio.Lock()
        self._session_generation = 0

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

    # --- ServiceAdapter ---------------------------------------------------------------------

    async def status(self) -> ServiceStatus:
        try:
            text = (await self._api("GET", "app/version")).text.strip()
        except IntegrationAuthError as exc:
            message = str(exc)
            if self._api_key:
                message += f". API keys need qBittorrent {API_KEY_MIN_VERSION} or newer."
            elif not self._uses_session:
                message += ". Enter an API key or a user name and password."
            return ServiceStatus.failed(exc, message=message)
        except IntegrationError as exc:
            return ServiceStatus.failed(exc)
        match = _VERSION.fullmatch(text)
        if match is None:
            return ServiceStatus(
                ok=False, message=f"{self._system}: the address does not answer like qBittorrent"
            )
        return ServiceStatus(ok=True, version=match.group(1))

    # --- DownloadClient: reading ------------------------------------------------------------

    async def downloads(self, *, categories: Collection[str] | None = None) -> list[Download]:
        """The torrents, newest first."""
        wanted = category_names(categories)
        if wanted is not None and not wanted:
            return []
        return await self._torrents(wanted)

    async def get(
        self, download_id: str, *, categories: Collection[str] | None = None
    ) -> Download | None:
        wanted = category_names(categories)
        torrent_hash = download_key(download_id)
        if (wanted is not None and not wanted) or not _HASH.fullmatch(torrent_hash):
            return None
        return await self._torrent(torrent_hash, wanted)

    async def file_names(self, download_id: str) -> list[str] | None:
        """The names of the files of a torrent, whatever its category (reading only).

        ``None``: qBittorrent does not have the torrent, or does not know its files yet (a
        magnet link whose metadata has not arrived).
        """
        torrent_hash = download_key(download_id)
        if not _HASH.fullmatch(torrent_hash):
            return None
        try:
            payload = await self._json("GET", "torrents/files", params={"hash": torrent_hash})
        except IntegrationResponseError as exc:
            if exc.status_code in {404, 409}:
                return None
            raise
        if not isinstance(payload, list):
            raise IntegrationResponseError(f"{self._system}: unexpected file list")
        return [
            name
            for entry in payload
            if isinstance(entry, dict) and (name := _text(entry.get("name")))
        ]

    async def overview(self) -> ClientOverview:
        """What the status bar of qBittorrent shows.

        ``sync/maindata`` is the only call that knows the free space. It also lists every
        torrent, so on a client with thousands of torrents the answer is large.
        """
        payload = await self._json("GET", "sync/maindata", params={"rid": "0"})
        state = payload.get("server_state") if isinstance(payload, dict) else None
        if not isinstance(state, dict):
            raise IntegrationResponseError(f"{self._system}: unexpected state of the client")
        return ClientOverview(
            download_speed=_whole(state.get("dl_info_speed")) or 0,
            upload_speed=_whole(state.get("up_info_speed")) or 0,
            # qBittorrent has no switch that pauses everything.
            paused=False,
            free_space_bytes=_whole(state.get("free_space_on_disk")),
            connection=_connection(state.get("connection_status")),
        )

    # --- DownloadClient: changing -----------------------------------------------------------

    async def pause(self, download_id: str, *, categories: Collection[str]) -> bool:
        """Stop one torrent. A torrent that is complete stops seeding."""
        torrent = await self._ours(download_id, categories)
        if torrent is None:
            return False
        await self._switch([download_key(torrent.download_id)], "stop", "pause")
        return True

    async def resume(self, download_id: str, *, categories: Collection[str]) -> bool:
        torrent = await self._ours(download_id, categories)
        if torrent is None:
            return False
        await self._switch([download_key(torrent.download_id)], "start", "resume")
        return True

    async def remove(
        self, download_id: str, *, categories: Collection[str], delete_files: bool = False
    ) -> bool:
        """Take a torrent out of qBittorrent. With ``delete_files`` qBittorrent deletes
        everything the torrent has loaded, also a completed download."""
        torrent = await self._ours(download_id, categories)
        if torrent is None:
            return False
        await self._api(
            "POST",
            "torrents/delete",
            data={
                "hashes": download_key(torrent.download_id),
                "deleteFiles": "true" if delete_files else "false",
            },
        )
        return True

    async def pause_all(self, *, categories: Collection[str]) -> int:
        """Stop every torrent of ``categories`` that is not complete yet. Complete torrents
        keep seeding."""
        wanted = required_categories(categories)
        hashes = _hashes(torrent for torrent in await self._torrents(wanted) if _loading(torrent))
        if hashes:
            await self._switch(hashes, "stop", "pause")
        return len(hashes)

    async def resume_all(self, *, categories: Collection[str]) -> int:
        """Start every stopped torrent of ``categories`` that is not complete yet. A complete
        torrent that was stopped stays stopped."""
        wanted = required_categories(categories)
        hashes = _hashes(
            torrent
            for torrent in await self._torrents(wanted)
            if torrent.state is DownloadState.PAUSED
        )
        if hashes:
            await self._switch(hashes, "start", "resume")
        return len(hashes)

    # --- internals --------------------------------------------------------------------------

    async def _ours(self, download_id: str, categories: Collection[str]) -> Download | None:
        """The torrent a changing call names, if it is in ``categories``."""
        wanted = required_categories(categories)
        torrent_hash = download_key(download_id)
        if not _HASH.fullmatch(torrent_hash):
            # ``hashes`` also understands "all" and lists. Never pass those on.
            raise InvalidDownloadIdError("not a torrent info hash")
        return await self._torrent(torrent_hash, wanted)

    async def _torrent(self, torrent_hash: str, wanted: frozenset[str] | None) -> Download | None:
        for torrent in await self._torrents(wanted, torrent_hash=torrent_hash):
            if download_key(torrent.download_id) == torrent_hash:
                return torrent
        return None

    async def _torrents(
        self, wanted: frozenset[str] | None, *, torrent_hash: str | None = None
    ) -> list[Download]:
        """Torrents of ``wanted``, newest first. The only place that reads torrents.

        qBittorrent filters by one category per call. Checking again keeps a foreign torrent
        out, whatever the server answers.
        """
        found: dict[str, Download] = {}
        whole_list = wanted is None or torrent_hash is not None
        for category in [None] if whole_list else sorted(wanted or ()):
            params: dict[str, str] = {}
            if category is not None:
                params["category"] = category  # empty: torrents without a category
            if torrent_hash is not None:
                params["hashes"] = torrent_hash
            payload = await self._json("GET", "torrents/info", params=params)
            for entry in self._entries(payload):
                torrent = _from_torrent(entry)
                if wanted is None or torrent.category in wanted:
                    found.setdefault(download_key(torrent.download_id), torrent)
        return sorted(found.values(), key=_newest_first)

    def _entries(self, payload: Any) -> list[Mapping[str, Any]]:
        """The torrents of an answer. A single entry without a hash is left out, so one odd
        torrent does not hide all others. If no entry has one, the answer is not what this
        adapter knows."""
        if not isinstance(payload, list):
            raise IntegrationResponseError(f"{self._system}: unexpected torrent list")
        usable: list[Mapping[str, Any]] = [
            entry
            for entry in payload
            if isinstance(entry, dict) and _HASH.fullmatch(_text(entry.get("hash")).lower())
        ]
        if payload and not usable:
            raise IntegrationResponseError(f"{self._system}: unexpected torrent list")
        return usable

    async def _switch(self, hashes: list[str], call: str, before_5: str) -> None:
        # Never the word "all": only hashes that were just seen in the categories.
        data = {"hashes": "|".join(hashes)}
        try:
            await self._api("POST", f"torrents/{call}", data=data)
        except IntegrationResponseError as exc:
            if exc.status_code != 404:
                raise
            # Before qBittorrent 5.0 the calls were named "pause" and "resume".
            await self._api("POST", f"torrents/{before_5}", data=data)

    async def _json(self, method: str, endpoint: str, **kwargs: Any) -> Any:
        response = await self._api(method, endpoint, **kwargs)
        try:
            return response.json()
        except ValueError as exc:
            raise IntegrationResponseError(f"{self._system}: response is not valid JSON") from exc

    async def _api(self, method: str, endpoint: str, **kwargs: Any) -> httpx.Response:
        url = f"/api/v2/{endpoint}"
        self._respect_cooldown()
        if not self._uses_session:
            try:
                return await request(self._client, method, url, system=self._system, **kwargs)
            except IntegrationAuthError as exc:
                if self._api_key:
                    raise self._refused(str(exc), exc.status_code) from exc
                raise

        generation = await self._session()
        try:
            return await request(self._client, method, url, system=self._system, **kwargs)
        except IntegrationAuthError:
            # The session timed out or qBittorrent restarted: log in again and try once more.
            await self._session(stale=generation)
            return await request(self._client, method, url, system=self._system, **kwargs)

    async def _session(self, stale: int | None = None) -> int:
        """Make sure there is a session newer than ``stale`` and return its generation.

        The generation keeps parallel requests that all hit an expired session from logging in
        once each.
        """
        async with self._login_lock:
            if self._session_generation == 0 or self._session_generation == stale:
                await self._login()
                self._session_generation += 1
            return self._session_generation

    async def _login(self) -> None:
        self._respect_cooldown()
        self._client.cookies.clear()
        try:
            response = await request(
                self._client,
                "POST",
                "/api/v2/auth/login",
                system=self._system,
                data={"username": self._username, "password": self._password},
            )
        except IntegrationAuthError as exc:
            if exc.status_code == 403:
                raise self._refused(
                    f"{self._system}: login refused (HTTP 403). qBittorrent bans an address "
                    "after several failed logins",
                    exc.status_code,
                ) from exc
            # qBittorrent 5.2 and newer answer wrong credentials with 401.
            raise self._refused(
                f"{self._system}: user name or password rejected (HTTP {exc.status_code})",
                exc.status_code,
            ) from exc
        # Before 5.2 wrong credentials are answered with 200 and this text.
        if response.text.strip() == "Fails.":
            raise self._refused(f"{self._system}: user name or password rejected", None)
        for cookie in self._client.cookies.jar:
            register_secret(cookie.value)

    def _refused(self, message: str, status_code: int | None) -> IntegrationAuthError:
        """Remember that qBittorrent rejected these credentials."""
        if self._credentials is not None:
            until = monotonic() + LOGIN_COOLDOWN.total_seconds()
            _rejected[self._credentials] = (until, message, status_code)
        return IntegrationAuthError(message, status_code=status_code)

    def _respect_cooldown(self) -> None:
        if self._credentials is None:
            return
        refusal = _rejected.get(self._credentials)
        if refusal is None:
            return
        until, message, status_code = refusal
        rest = until - monotonic()
        if rest <= 0:
            _rejected.pop(self._credentials, None)
            return
        raise IntegrationAuthError(
            f"{message}. Filmarr tries these credentials again in {math.ceil(rest / 60)} min, "
            "so that qBittorrent does not ban it",
            status_code=status_code,
        )


def build(
    config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> QBittorrent:
    return QBittorrent(config, transport=transport)


# --- what qBittorrent says, as Filmarr's types -----------------------------------------------


def _from_torrent(entry: Mapping[str, Any]) -> Download:
    word = _text(entry.get("state")) or "unknown"
    state, stage = _state(word)
    progress = min(max(_number(entry.get("progress")) or 0.0, 0.0), 1.0)
    complete = state in (DownloadState.SEEDING, DownloadState.COMPLETED) or progress >= 1.0
    size = _whole(entry.get("size"))
    if size is None:
        size = _whole(entry.get("total_size"))
    eta = _whole(entry.get("eta"))
    seeding_time = _whole(entry.get("seeding_time"))
    return Download(
        # Radarr and Sonarr write the hash in upper case.
        download_id=_text(entry.get("hash")).upper(),
        protocol=DownloadProtocol.TORRENT,
        name=without_link_secrets(_text(entry.get("name")))[:_TEXT_LIMIT],
        category=_text(entry.get("category")),
        state=state,
        client_state=word,
        stage=stage,
        progress=progress,
        size_bytes=size,
        remaining_bytes=_whole(entry.get("amount_left")),
        download_speed=_whole(entry.get("dlspeed")),
        # For a complete torrent qBittorrent counts down to its seeding limit instead.
        eta=timedelta(seconds=eta) if eta and eta < _INFINITE_ETA and not complete else None,
        added_at=_moment(entry.get("added_on")),
        completed_at=_moment(entry.get("completion_on")) if complete else None,
        error=_STATE_ERRORS.get(word) if state is DownloadState.ERROR else None,
        torrent=TorrentDetails(
            seeders=_whole(entry.get("num_seeds")),
            seeders_total=_whole(entry.get("num_complete")),
            leechers=_whole(entry.get("num_leechs")),
            leechers_total=_whole(entry.get("num_incomplete")),
            availability=_fraction(entry.get("availability")),
            ratio=_fraction(entry.get("ratio")),
            downloaded_bytes=_whole(entry.get("downloaded")),
            uploaded_bytes=_whole(entry.get("uploaded")),
            upload_speed=_whole(entry.get("upspeed")),
            seeding_time=timedelta(seconds=seeding_time) if seeding_time is not None else None,
            content_path=_text(entry.get("content_path")) or None,
            last_activity_at=_moment(entry.get("last_activity")),
        ),
    )


def _state(word: str) -> tuple[DownloadState, DownloadStage | None]:
    """A word this adapter does not know is read by its ending, as qBittorrent names its
    states: ``…UP`` is complete, ``…DL`` is not. Anything else keeps the client busy."""
    known = _STATES.get(word)
    if known is not None:
        return known
    if word.endswith("UP"):
        return DownloadState.SEEDING, None
    if word.endswith("DL"):
        return DownloadState.DOWNLOADING, None
    return DownloadState.PROCESSING, None


def _loading(torrent: Download) -> bool:
    """Not complete yet and not stopped: what ``pause_all`` stops."""
    if torrent.state in (DownloadState.QUEUED, DownloadState.DOWNLOADING, DownloadState.STALLED):
        return True
    return torrent.state is DownloadState.PROCESSING and torrent.progress < 1.0


def _hashes(torrents: Iterable[Download]) -> list[str]:
    return [download_key(torrent.download_id) for torrent in torrents]


def _newest_first(torrent: Download) -> tuple[float, str]:
    return (-torrent.added_at.timestamp() if torrent.added_at else 0.0, torrent.name)


def _connection(value: object) -> ConnectionState:
    try:
        return ConnectionState(_text(value))
    except ValueError:
        return ConnectionState.UNKNOWN


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _whole(value: object) -> int | None:
    """A count, a size or a number of seconds. qBittorrent reports -1 where it has none."""
    number = _number(value)
    return int(number) if number is not None and number >= 0 else None


def _fraction(value: object) -> float | None:
    """A ratio or an availability. qBittorrent reports -1 where there is none."""
    number = _number(value)
    return number if number is not None and number >= 0 else None


def _moment(value: object) -> datetime | None:
    """A Unix time. qBittorrent reports 0 or less where it has none."""
    seconds = _number(value)
    if seconds is None or seconds <= 0:
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (OverflowError, OSError, ValueError):
        return None
