"""SABnzbd adapter, the Usenet download client.

Written against the API of SABnzbd 4.5 and 5.1. The calls and fields used here exist since 3.x.
The job ids changed on the way (``SABnzbd_nzo_…`` before, a UUID in newer versions): the adapter
takes whatever SABnzbd hands out and only refuses what the API would read as something else
(``all``, ``failed``, ``completed`` and lists).

* ``mode=version`` needs no key. ``mode=queue`` and ``mode=history`` list the jobs,
  ``mode=queue&name=pause|resume|delete`` and ``mode=history&name=delete`` change single jobs,
  ``mode=retry`` tries a failed job again, ``mode=pause`` and ``mode=resume`` switch the whole
  client, ``mode=fullstatus`` lists the news servers.
* The API key travels in the address (``apikey``), SABnzbd reads no header. That address never
  appears in an error: errors name the connection and the status only. httpx logs the addresses
  it calls at INFO, which Filmarr switches off, and the key is registered as a secret. A wrong
  key is answered with HTTP 403, by old versions with HTTP 200 and plain text.

A job is in the queue while it downloads and in the history from post-processing on. The history
keeps finished and failed jobs until somebody removes them.

Filmarr adds no jobs. It reads all of them and changes only jobs of the categories the caller
names. SABnzbd writes category names in lower case, so they are compared that way. Its default
category ``*`` is "no category" here and cannot be changed through this adapter.
"""

import math
import re
from collections.abc import Callable, Collection, Mapping
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Any, ClassVar, Literal, Self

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
    UsenetDetails,
    category_names,
    download_key,
    required_categories,
    without_link_secrets,
)
from filmarr.integrations.http import build_client, request
from filmarr.logging import register_secret

HISTORY_LIMIT = 100
"""History entries read per category. Radarr and Sonarr look at the newest 60."""
IDS_PER_CALL = 50
"""Jobs that one call of ``pause_all`` or ``resume_all`` names, so the address stays short."""

_MEBI = 1024 * 1024
_GIBI = 1024 * _MEBI
_TEXT_LIMIT = 500

_JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
_RESERVED_IDS = frozenset({"all", "failed", "completed"})
"""What the changing calls understand in place of a job id."""
_NO_CATEGORY = frozenset({"*", "none", "default"})
"""SABnzbd's names for "no category"."""

_REFUSALS = {
    "api key required": "API key required",
    "api key incorrect": "API key incorrect",
    "missing authentication": "missing authentication",
    "access denied": "refused by SABnzbd",
}
"""How SABnzbd words a refusal, and what the error says then. Its own text is never passed on."""

_QUEUE_STATES: dict[str, tuple[DownloadState, DownloadStage | None]] = {
    "downloading": (DownloadState.DOWNLOADING, None),
    "fetching": (DownloadState.DOWNLOADING, DownloadStage.REPAIRING),  # loads more repair files
    "queued": (DownloadState.QUEUED, None),
    "grabbing": (DownloadState.QUEUED, None),  # SABnzbd still fetches the NZB from a link
    "propagating": (DownloadState.QUEUED, None),  # waits until the post has spread
    "paused": (DownloadState.PAUSED, None),
    "checking": (DownloadState.PROCESSING, DownloadStage.VERIFYING),  # check before download
}
_HISTORY_STATES: dict[str, tuple[DownloadState, DownloadStage | None]] = {
    "completed": (DownloadState.COMPLETED, None),
    "failed": (DownloadState.ERROR, None),
    "queued": (DownloadState.PROCESSING, None),  # waits for its turn in post-processing
    "quickcheck": (DownloadState.PROCESSING, DownloadStage.VERIFYING),
    "verifying": (DownloadState.PROCESSING, DownloadStage.VERIFYING),
    "repairing": (DownloadState.PROCESSING, DownloadStage.REPAIRING),
    "fetching": (DownloadState.PROCESSING, DownloadStage.REPAIRING),
    "extracting": (DownloadState.PROCESSING, DownloadStage.UNPACKING),
    "moving": (DownloadState.PROCESSING, DownloadStage.MOVING),
    "running": (DownloadState.PROCESSING, DownloadStage.SCRIPT),
}
"""Any other word in the history is post-processing too: the files are not final yet."""

_Place = Literal["queue", "history"]


class Sabnzbd:
    """``UsenetClient`` for SABnzbd."""

    kind: ClassVar[ServiceKind] = ServiceKind.SABNZBD
    protocol: ClassVar[DownloadProtocol] = DownloadProtocol.USENET

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        self._system = config.name or "SABnzbd"
        self._api_key = config.api_key.get_secret_value() if config.api_key else ""
        register_secret(self._api_key)
        self._client = build_client(config.base_url, transport=transport)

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
            payload = await self._api("version")
        except IntegrationAuthError as exc:
            # ``version`` needs no key, so it is not the key that SABnzbd refuses.
            return ServiceStatus.failed(
                exc,
                message=f"{exc}. SABnzbd refuses the host name or the address Filmarr comes "
                "from: see host_whitelist (Config → Special) and External internet access "
                "(Config → General).",
            )
        except IntegrationError as exc:
            return ServiceStatus.failed(exc)
        version = _text(payload.get("version")) if isinstance(payload, dict) else ""
        if not version:
            return ServiceStatus(
                ok=False, message=f"{self._system}: the address does not answer like SABnzbd"
            )
        try:
            # The queue shows whether the key is the API key.
            await self._api("queue", {"limit": "1"})
        except IntegrationAuthError as exc:
            return ServiceStatus.failed(
                exc,
                version=version,
                message=f"{exc}. Use the API key from Config → General, not the NZB key.",
            )
        except IntegrationError as exc:
            return ServiceStatus.failed(exc, version=version)
        return ServiceStatus(ok=True, version=version)

    # --- DownloadClient: reading ------------------------------------------------------------

    async def downloads(self, *, categories: Collection[str] | None = None) -> list[Download]:
        """The queue in its order, then the history, newest first.

        The queue is read first: a job that moves to the history in between shows up twice
        instead of not at all, and the entry of the history wins.
        """
        wanted = _reading(categories)
        if wanted is not None and not wanted:
            return []
        queue = [job for job in await self._queue_jobs() if _within(job, wanted)]
        history = await self._history_jobs(wanted)
        processed = {download_key(job.download_id) for job in history}
        return [job for job in queue if download_key(job.download_id) not in processed] + history

    async def get(
        self, download_id: str, *, categories: Collection[str] | None = None
    ) -> Download | None:
        wanted = _reading(categories)
        if wanted is not None and not wanted:
            return None
        found = await self._locate(download_id, wanted)
        return found[1] if found is not None else None

    async def overview(self) -> ClientOverview:
        queue = await self._queue({"limit": "1"})
        speed = _number(queue.get("kbpersec")) or 0.0
        # Free space and size in gigabytes: where SABnzbd downloads to (1) and where it puts
        # finished jobs (2). The one with less room counts.
        space = [
            (free, _number(queue.get(f"diskspacetotal{folder}")))
            for folder in (1, 2)
            if (free := _number(queue.get(f"diskspace{folder}"))) is not None and free >= 0
        ]
        tightest = min(space, key=lambda pair: pair[0]) if space else None
        paused = _flag(queue.get("paused")) or _flag(queue.get("paused_all"))
        return ClientOverview(
            download_speed=max(round(speed * 1024), 0),
            paused=paused,
            pause_ends_in=_pause_rest(queue.get("pause_int")) if paused else None,
            free_space_bytes=round(tightest[0] * _GIBI) if tightest else None,
            total_space_bytes=(
                round(tightest[1] * _GIBI)
                if tightest and tightest[1] is not None and tightest[1] >= tightest[0]
                else None
            ),
            connection=await self._connection(),
        )

    # --- DownloadClient: changing -----------------------------------------------------------

    async def pause(self, download_id: str, *, categories: Collection[str]) -> bool:
        """Pause one job of the queue. A job in post-processing or in the history cannot be
        paused: ``False``."""
        return await self._switch("pause", download_id, categories)

    async def resume(self, download_id: str, *, categories: Collection[str]) -> bool:
        return await self._switch("resume", download_id, categories)

    async def remove(
        self, download_id: str, *, categories: Collection[str], delete_files: bool = False
    ) -> bool:
        """Take a job out of the queue or the history.

        A job of the history goes to SABnzbd's archive, as SABnzbd does it by default. With
        ``delete_files`` SABnzbd deletes what it has loaded of a job that is unfinished or
        failed. It never deletes the folder of a completed job: that is up to Radarr and Sonarr.
        """
        wanted = _changing(categories)
        found = await self._locate(_job_id(download_id), wanted)
        if found is None:
            return False
        place, job = found
        payload = await self._api(
            place,
            {"name": "delete", "value": job.download_id, "del_files": "1" if delete_files else "0"},
            check=False,
        )
        return isinstance(payload, dict) and payload.get("status") is True

    async def pause_all(self, *, categories: Collection[str]) -> int:
        """Pause every job of ``categories`` that is in the queue and not paused yet."""
        return await self._switch_all(
            "pause", categories, lambda job: job.state is not DownloadState.PAUSED
        )

    async def resume_all(self, *, categories: Collection[str]) -> int:
        return await self._switch_all(
            "resume", categories, lambda job: job.state is DownloadState.PAUSED
        )

    # --- UsenetClient -----------------------------------------------------------------------

    async def retry(self, download_id: str, *, categories: Collection[str]) -> str | None:
        """Try a failed job of the history again. SABnzbd takes it out of the history and
        queues it under a new id."""
        wanted = _changing(categories)
        found = await self._locate(_job_id(download_id), wanted)
        if found is None or found[0] != "history" or found[1].state is not DownloadState.ERROR:
            return None
        payload = await self._api("retry", {"value": found[1].download_id}, check=False)
        new_id = _retried(payload)
        if new_id is None:
            # SABnzbd no longer has the NZB file or what it had loaded of the job.
            raise IntegrationResponseError(f"{self._system}: the job cannot be tried again")
        return new_id

    async def pause_queue(self) -> None:
        await self._api("pause")

    async def resume_queue(self) -> None:
        await self._api("resume")

    # --- internals --------------------------------------------------------------------------

    async def _switch(self, action: str, download_id: str, categories: Collection[str]) -> bool:
        wanted = _changing(categories)
        found = await self._locate(_job_id(download_id), wanted)
        if found is None or found[0] != "queue":
            return False
        job_id = found[1].download_id
        payload = await self._api("queue", {"name": action, "value": job_id}, check=False)
        return _changed(payload, [job_id]) == 1

    async def _switch_all(
        self, action: str, categories: Collection[str], pick: Callable[[Download], bool]
    ) -> int:
        wanted = _changing(categories)
        ids = [
            job.download_id
            for job in await self._queue_jobs()
            if _within(job, wanted) and pick(job) and _is_job_id(job.download_id)
        ]
        changed = 0
        for start in range(0, len(ids), IDS_PER_CALL):
            # Never the word "all": only what was just seen in the categories.
            chunk = ids[start : start + IDS_PER_CALL]
            payload = await self._api(
                "queue", {"name": action, "value": ",".join(chunk)}, check=False
            )
            changed += _changed(payload, chunk)
        return changed

    async def _locate(
        self, download_id: str, wanted: frozenset[str] | None
    ) -> tuple[_Place, Download] | None:
        """Where the job is and what it looks like, if it is in ``wanted``."""
        job_id = download_id.strip()
        if not job_id or "," in job_id:
            return None  # the filter ``nzo_ids`` would read it as no filter or as a list
        key = download_key(job_id)
        queued = [
            job
            for job in await self._queue_jobs(nzo_id=job_id)
            if download_key(job.download_id) == key
        ]
        processed = [
            job
            for job in await self._history_jobs(None, nzo_id=job_id)
            if download_key(job.download_id) == key
        ]
        found: tuple[_Place, Download] | None = None
        if processed:
            found = "history", processed[0]
        elif queued:
            found = "queue", queued[0]
        if found is None or not _within(found[1], wanted):
            return None
        return found

    async def _queue_jobs(self, *, nzo_id: str | None = None) -> list[Download]:
        params = {"limit": "0"}
        if nzo_id is not None:
            params["nzo_ids"] = nzo_id
        queue = await self._queue(params)
        jobs = [_from_queue(slot) for slot in self._slots(queue, "queue")]
        return [job for job in jobs if job is not None]

    async def _history_jobs(
        self, wanted: frozenset[str] | None, *, nzo_id: str | None = None
    ) -> list[Download]:
        """The history, by category. SABnzbd filters, checking again keeps a foreign job out."""
        jobs: list[Download] = []
        for category in [None] if wanted is None else sorted(wanted):
            params = {"limit": str(HISTORY_LIMIT)}
            if category is not None:
                # Versions differ in the name of the filter.
                params |= {"cat": category or "*", "category": category or "*"}
            if nzo_id is not None:
                params["nzo_ids"] = nzo_id
            payload = await self._api("history", params)
            history = payload.get("history") if isinstance(payload, dict) else None
            if not isinstance(history, dict):
                raise IntegrationResponseError(f"{self._system}: unexpected history")
            jobs += [
                job
                for slot in self._slots(history, "history")
                if _within(job := _from_history(slot), None if category is None else {category})
            ]
        if wanted is not None and len(wanted) > 1:
            jobs.sort(key=_history_order)
        return jobs

    async def _queue(self, params: Mapping[str, str]) -> dict[str, Any]:
        payload = await self._api("queue", params)
        queue = payload.get("queue") if isinstance(payload, dict) else None
        if not isinstance(queue, dict):
            raise IntegrationResponseError(f"{self._system}: unexpected queue")
        return queue

    def _slots(self, container: Mapping[str, Any], what: str) -> list[Mapping[str, Any]]:
        """The jobs of a list. A single entry without an id is left out, so one odd job does
        not hide all others. If no entry has one, the answer is not what this adapter knows."""
        slots = container.get("slots")
        if slots is None:
            return []
        if not isinstance(slots, list):
            raise IntegrationResponseError(f"{self._system}: unexpected {what}")
        usable: list[Mapping[str, Any]] = [
            slot for slot in slots if isinstance(slot, dict) and _text(slot.get("nzo_id"))
        ]
        if slots and not usable:
            raise IntegrationResponseError(f"{self._system}: unexpected {what}")
        return usable

    async def _connection(self) -> ConnectionState:
        """``disconnected`` when every active news server reports an error (provider down, no
        network), as SABnzbd's status page shows it."""
        payload = await self._api("fullstatus", {"skip_dashboard": "1"})
        status = payload.get("status") if isinstance(payload, dict) else None
        servers = status.get("servers") if isinstance(status, dict) else None
        if not isinstance(servers, list):
            return ConnectionState.UNKNOWN
        active = [
            server
            for server in servers
            if isinstance(server, dict) and _flag(server.get("serveractive"))
        ]
        if not active:
            return ConnectionState.UNKNOWN
        if all(_text(server.get("servererror")) for server in active):
            return ConnectionState.DISCONNECTED
        return ConnectionState.CONNECTED

    async def _api(
        self, mode: str, params: Mapping[str, str] | None = None, *, check: bool = True
    ) -> Any:
        """Call the API. ``check``: an answer with ``status: false`` raises. Calls that answer
        with a status of their own read it themselves."""
        query = {"mode": mode, "output": "json", **(params or {})}
        if self._api_key:
            query["apikey"] = self._api_key
        response = await request(self._client, "GET", "/api", system=self._system, params=query)
        try:
            payload = response.json()
        except ValueError as exc:
            # Old versions answer a wrong key with HTTP 200 and plain text.
            refusal = _refusal(response.text)
            if refusal is not None:
                raise IntegrationAuthError(f"{self._system}: access denied ({refusal})") from exc
            raise IntegrationResponseError(f"{self._system}: response is not valid JSON") from exc
        if isinstance(payload, dict):
            error = payload.get("error")
            refusal = _refusal(error) if isinstance(error, str) else None
            if refusal is not None:
                raise IntegrationAuthError(f"{self._system}: access denied ({refusal})")
            if check and payload.get("status") is False:
                reason = _clean(error) if isinstance(error, str) else ""
                raise IntegrationResponseError(
                    f"{self._system}: request refused" + (f" ({reason})" if reason else "")
                )
        return payload


def build(
    config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> Sabnzbd:
    return Sabnzbd(config, transport=transport)


# --- what SABnzbd says, as Filmarr's types ---------------------------------------------------


def _from_queue(slot: Mapping[str, Any]) -> Download | None:
    word = _text(slot.get("status"))
    if word.lower() == "deleted":
        return None  # on its way out of the queue
    state, stage = _QUEUE_STATES.get(word.lower(), (DownloadState.QUEUED, None))
    size = max(_number(slot.get("mb")) or 0.0, 0.0)
    left = min(max(_number(slot.get("mbleft")) or 0.0, 0.0), size)
    return Download(
        download_id=_text(slot.get("nzo_id")),
        protocol=DownloadProtocol.USENET,
        name=_clean(slot.get("filename")),
        category=_category(slot.get("cat")),
        state=state,
        client_state=word,
        stage=stage,
        progress=(size - left) / size if size > 0 else 0.0,
        size_bytes=round(size * _MEBI) if size > 0 else None,
        remaining_bytes=round(left * _MEBI) if size > 0 else None,
        eta=_duration(_text(slot.get("timeleft"))),
        added_at=_moment(slot.get("time_added")),
        usenet=UsenetDetails(labels=_labels(slot.get("labels"))),
    )


def _from_history(slot: Mapping[str, Any]) -> Download:
    word = _text(slot.get("status"))
    state, stage = _HISTORY_STATES.get(word.lower(), (DownloadState.PROCESSING, None))
    failed = state is DownloadState.ERROR
    size = _number(slot.get("bytes")) or 0.0
    error = None
    if failed:
        error = _clean(slot.get("fail_message")) or "SABnzbd reports the download as failed"
    return Download(
        download_id=_text(slot.get("nzo_id")),
        protocol=DownloadProtocol.USENET,
        name=_clean(slot.get("name")),
        category=_category(slot.get("category")),
        state=state,
        client_state=word,
        stage=stage,
        # The job left the queue: it is loaded as far as it will ever be.
        progress=0.0 if failed else 1.0,
        size_bytes=round(size) if size > 0 else None,
        remaining_bytes=None if failed else 0,
        added_at=_moment(slot.get("time_added")),
        completed_at=(
            _moment(slot.get("completed")) if state is not DownloadState.PROCESSING else None
        ),
        error=error,
        usenet=UsenetDetails(
            action=_clean(slot.get("action_line")) or None,
            can_retry=failed and _flag(slot.get("retry")),
        ),
    )


def _history_order(job: Download) -> float:
    """Post-processing first, then the newest."""
    return -job.completed_at.timestamp() if job.completed_at else -math.inf


def _reading(categories: Collection[str] | None) -> frozenset[str] | None:
    names = category_names(categories)
    if names is None:
        return None
    return frozenset("" if name == "*" else name.lower() for name in names)


def _changing(categories: Collection[str]) -> frozenset[str]:
    names = frozenset(name.lower() for name in required_categories(categories)) - _NO_CATEGORY
    if not names:
        raise ValueError("a category is required")
    return names


def _within(job: Download, wanted: Collection[str] | None) -> bool:
    return wanted is None or job.category.lower() in wanted


def _is_job_id(value: str) -> bool:
    return _JOB_ID.fullmatch(value) is not None and value.lower() not in _RESERVED_IDS


def _job_id(download_id: str) -> str:
    job_id = download_id.strip()
    if not _is_job_id(job_id):
        raise InvalidDownloadIdError("not a SABnzbd job id")
    return job_id


def _changed(payload: Any, sent: list[str]) -> int:
    """How many of the jobs named in a call SABnzbd says it changed."""
    if not isinstance(payload, dict) or payload.get("status") is not True:
        return 0
    confirmed = payload.get("nzo_ids")
    if not isinstance(confirmed, list):
        return len(sent)
    return len({job_id for job_id in sent if job_id in confirmed})


def _retried(payload: Any) -> str | None:
    """The id of the job after ``mode=retry``. ``None``: SABnzbd did not retry it."""
    if not isinstance(payload, dict) or payload.get("status") is False:
        return None
    status = payload.get("status")
    for holder in (payload, status if isinstance(status, dict) else {}):
        new_id = _text(holder.get("nzo_id"))
        if new_id:
            return new_id
    return None


def _refusal(text: str) -> str | None:
    lowered = text.strip().lower()
    for words, meaning in _REFUSALS.items():
        if lowered.startswith(words):
            return meaning
    return None


def _category(value: object) -> str:
    name = _text(value)
    return "" if name == "*" else name


def _labels(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(label for item in value if (label := _clean(item)))


def _clean(value: object) -> str:
    """Text of SABnzbd for people: without credentials in links, of a bounded length."""
    return without_link_secrets(_text(value))[:_TEXT_LIMIT]


def _text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool) or not isinstance(value, int | float):
        return ""
    return str(value)


def _number(value: object) -> float | None:
    """A number SABnzbd sends as a number or as text (``"1277.65"``)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _flag(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return value is True or (isinstance(value, int | float) and value == 1)


def _moment(value: object) -> datetime | None:
    """A Unix time. SABnzbd sends 0 where it has none."""
    seconds = _number(value)
    if seconds is None or seconds <= 0:
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _duration(text: str) -> timedelta | None:
    """``1:02:03`` or ``2:01:02:03`` (with days). ``0:00:00`` means unknown."""
    try:
        numbers = [int(part) for part in text.split(":")]
    except ValueError:
        return None
    if len(numbers) > 4 or any(number < 0 for number in numbers):
        return None
    seconds = sum(
        factor * number
        for factor, number in zip((1, 60, 3600, 86400), reversed(numbers), strict=False)
    )
    return timedelta(seconds=seconds) if seconds else None


def _pause_rest(value: object) -> timedelta | None:
    """``pause_int``: ``0`` without an end, else minutes and seconds until the pause ends."""
    text = _text(value)
    if ":" not in text or text.startswith("-"):
        return None  # a pause that is about to end counts below zero for a moment
    return _duration(text)
