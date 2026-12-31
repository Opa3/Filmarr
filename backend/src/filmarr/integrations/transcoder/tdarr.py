"""Tdarr (https://tdarr.io), tried against version 3.14.

Filmarr brings its own plugin (``tdarr_plugin.js``), makes one library per media folder of Radarr
and Sonarr, and queues single files itself: Tdarr never scans those libraries on its own. A
converted file waits for review ("staged") until Filmarr accepts it, so the setting "Auto-accept
successful transcodes" must stay off.

Everything goes through ``/api/v2``. With authentication on (the default) every call but
``status`` needs an API key in ``x-api-key``.
"""

import asyncio
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from functools import cache
from importlib.resources import files
from types import TracebackType
from typing import Any, Self

import httpx

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.http import build_client, request
from filmarr.integrations.transcoder.base import (
    ConvertOptions,
    FileProgress,
    FileState,
    MediaSummary,
    TranscoderNode,
    TranscoderSetup,
)

API = "/api/v2"
PLUGIN_ID = "Tdarr_Plugin_filmarr_downscale"
LIBRARY_PREFIX = "filmarr_"
VIDEO_CONTAINERS = "mkv,mp4,m4v,avi,ts,m2ts,mov,wmv,mpg,mpeg,webm,flv"

_FILES = "FileJSONDB"
_STAGED = "StagedJSONDB"
_LIBRARIES = "LibrarySettingsJSONDB"
_DECISIONS = {
    "Transcode success": FileState.DONE,
    "Not required": FileState.NOT_REQUIRED,
    "Transcode error": FileState.FAILED,
    "Transcode cancelled": FileState.CANCELLED,
}
_REPORT_LINE = re.compile(r'FILMARR (\{"result".*\})\s*$')
_VIDEO_ENCODER = re.compile(r"-c:v\s+(\S+)")
"""The video encoder in the ffmpeg arguments Tdarr shows for a running worker."""
_WAIT_FOR_VERDICT = 20
"""Half seconds to wait until a discarded result is gone."""


@cache
def plugin_source() -> str:
    return files("filmarr.integrations.transcoder").joinpath("tdarr_plugin.js").read_text("utf-8")


def library_id(folder: str) -> str:
    return LIBRARY_PREFIX + hashlib.sha256(folder.encode()).hexdigest()[:12]


def _schedule() -> list[dict[str, Any]]:
    days = ("Sun", "Mon", "Tue", "Wed", "Thur", "Fri", "Sat")
    return [
        {"_id": f"{day}:{hour:02}-{(hour + 1) % 24:02}", "checked": True}
        for day in days
        for hour in range(24)
    ]


def _managed(folder: str, options: ConvertOptions, cache_path: str) -> dict[str, Any]:
    """The fields of a library Filmarr decides; the rest is left as it is in Tdarr."""
    return {
        "name": f"Filmarr: {folder}",
        "folder": folder,
        "cache": cache_path,
        "containerFilter": VIDEO_CONTAINERS,
        "folderWatching": False,
        "scheduledScanFindNew": False,
        "scanOnStart": False,
        "processLibrary": True,
        "processTranscodes": True,
        "processHealthChecks": False,
        "folderToFolderConversion": False,
        "filterHardlinked": False,
        "pluginIDs": [
            {
                "_id": "filmarr",
                "id": PLUGIN_ID,
                "checked": True,
                "source": "Local",
                "priority": 0,
                "InputsDB": options.model_dump(),
            }
        ],
    }


def _new_library(folder: str, options: ConvertOptions, cache_path: str) -> dict[str, Any]:
    """A complete library record, as Tdarr makes one, with Filmarr's choices."""
    return {
        "_id": library_id(folder),
        "priority": 0,
        "foldersToIgnore": "",
        "foldersToIgnoreCaseInsensitive": False,
        "folderWatchScanInterval": 30,
        "scannerThreadCount": 2,
        "output": ".",
        "folderToFolderConversionDeleteSource": False,
        "folderToFolderRecordHistory": True,
        "copyIfConditionsMet": False,
        "container": ".mkv",
        "useFsEvents": False,
        "exifToolScan": True,
        "mediaInfoScan": True,
        "ffprobeShowData": False,
        "isDirectoryLibrary": False,
        "closedCaptionScan": False,
        "scanButtons": True,
        "scanFound": "Files found:0",
        "navItemSelected": "navSourceFolder",
        "pluginCommunity": True,
        "handbrake": True,
        "ffmpeg": False,
        "handbrakescan": True,
        "ffmpegscan": False,
        "preset": '-Z "Very Fast 1080p30"',
        "decisionMaker": {
            "settingsPlugin": True,
            "settingsFlows": False,
            "settingsVideo": False,
            "videoExcludeSwitch": True,
            "video_codec_names_exclude": [],
            "video_size_range_include": {"min": 0, "max": 100000},
            "video_height_range_include": {"min": 0, "max": 100000},
            "video_width_range_include": {"min": 0, "max": 100000},
            "settingsAudio": False,
            "audioExcludeSwitch": True,
            "audio_codec_names_exclude": [],
            "audio_size_range_include": {"min": 0, "max": 100000},
        },
        "schedule": _schedule(),
        "totalHealthCheckCount": 0,
        "totalTranscodeCount": 0,
        "sizeDiff": 0,
        "holdNewFiles": False,
        "holdFor": 3600,
        "holdForDisplayUnit": "hours",
        "pluginStackOverview": True,
        "filterResolutionsSkip": "",
        "filterCodecsSkip": "",
        "filterContainersSkip": "",
        "processPluginsSequentially": True,
        **_managed(folder, options, cache_path),
    }


def _summary(doc: object) -> MediaSummary | None:
    if not isinstance(doc, dict):
        return None
    probe = doc.get("ffProbeData")
    streams = probe.get("streams") if isinstance(probe, dict) else None
    streams = [s for s in streams or [] if isinstance(s, dict)]
    video: dict[str, Any] = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic")
        ),
        {},
    )
    stat = doc.get("statSync")
    size = stat.get("size") if isinstance(stat, dict) else None
    if not size:
        size = _float(doc.get("file_size")) * 1024 * 1024
    duration = _float(doc.get("duration"))
    if not duration and isinstance(probe, dict):
        duration = _float((probe.get("format") or {}).get("duration"))
    return MediaSummary(
        path=str(doc.get("_id") or doc.get("file") or ""),
        size_bytes=int(_float(size)),
        duration=duration,
        width=int(_float(video.get("width"))),
        height=int(_float(video.get("height"))),
        video_codec=str(video.get("codec_name") or ""),
        color_transfer=str(video.get("color_transfer") or ""),
        audio_tracks=sum(1 for s in streams if s.get("codec_type") == "audio"),
        container=str(doc.get("container") or ""),
    )


def _float(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


def _latest_report(names: object) -> str | None:
    """The job id of the newest transcode report in a list of report file names
    (``footprint()version()type()jobId()time.txt``)."""
    found: list[tuple[float, str]] = []
    for name in names if isinstance(names, list) else []:
        parts = str(name).removesuffix(".txt").split("()")
        if len(parts) == 5 and parts[2] == "transcode":
            found.append((_float(parts[4]), parts[3]))
    return max(found)[1] if found else None


def read_report(text: str) -> tuple[dict[str, Any], str | None]:
    """What the plugin said (its ``FILMARR`` line) and the last line that names an error."""
    result: dict[str, Any] = {}
    error: str | None = None
    for line in text.splitlines():
        match = _REPORT_LINE.search(line)
        if match:
            try:
                parsed = json.loads(match.group(1))
            except ValueError:
                continue
            if isinstance(parsed, dict):
                result = parsed
        elif "error" in line.lower() and "infoLog" not in line:
            error = line.split(" ", 1)[-1].strip()[:300]
    return result, error


class Tdarr:
    """The Tdarr of one connection. See ``filmarr.integrations.transcoder.base``."""

    kind = ServiceKind.TDARR

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        self.name = config.name
        headers = {"x-api-key": config.api_key.get_secret_value()} if config.api_key else {}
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

    # --------------------------------------------------------------------------- HTTP

    async def _call(self, method: str, path: str, data: object = None) -> Any:
        options: dict[str, Any] = {} if data is None else {"json": {"data": data}}
        response = await request(self._client, method, f"{API}/{path}", system=self.name, **options)
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            # Some calls answer with a bare "OK".
            return response.text

    async def _db(self, collection: str, mode: str, **body: Any) -> Any:
        return await self._call("POST", "cruddb", {"collection": collection, "mode": mode, **body})

    async def _doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        found = await self._db(collection, "getById", docID=doc_id)
        return found if isinstance(found, dict) and found else None

    async def _nodes_raw(self) -> Mapping[str, Any]:
        found = await self._call("GET", "get-nodes")
        if not isinstance(found, dict):
            raise IntegrationResponseError(f"{self.name}: unexpected answer (nodes)")
        return {key: value for key, value in found.items() if isinstance(value, dict)}

    async def _workers_on(self, path: str) -> list[tuple[str, str, dict[str, Any]]]:
        found = []
        for node_id, node in (await self._nodes_raw()).items():
            for worker_id, worker in (node.get("workers") or {}).items():
                if isinstance(worker, dict) and worker.get("file") == path:
                    found.append((node_id, worker_id, worker))
        return found

    # ------------------------------------------------------------------ the instance

    async def status(self) -> ServiceStatus:
        try:
            info = await self._call("GET", "status")
            if not isinstance(info, dict) or not info.get("version"):
                return ServiceStatus(
                    ok=False, message=f"{self.name}: the address answers, but it is not Tdarr"
                )
            # "status" is open to everyone; this call checks the API key.
            await self._doc("SettingsGlobalJSONDB", "globalsettings")
        except IntegrationError as exc:
            return ServiceStatus.failed(exc)
        return ServiceStatus(ok=True, version=str(info["version"]))

    async def setup(self) -> TranscoderSetup:
        settings = await self._doc("SettingsGlobalJSONDB", "globalsettings") or {}
        return TranscoderSetup(
            auto_accept=bool(settings.get("autoAcceptTranscodes")),
            paused=bool(settings.get("pauseAllNodes") or settings.get("softPauseAllNodes")),
        )

    async def nodes(self) -> list[TranscoderNode]:
        found = []
        for node_id, node in (await self._nodes_raw()).items():
            limits = node.get("workerLimits") or {}
            found.append(
                TranscoderNode(
                    id=node_id,
                    name=str(node.get("nodeName") or node_id),
                    paused=bool(node.get("nodePaused")),
                    cpu_workers=int(_float(limits.get("transcodecpu"))),
                    gpu_workers=int(_float(limits.get("transcodegpu"))),
                )
            )
        return found

    async def ensure_workers(self) -> list[str]:
        nodes = [node for node in await self.nodes() if not node.paused]
        if not nodes:
            return []
        raised = []
        for kind, count in (
            ("transcodecpu", sum(node.cpu_workers for node in nodes)),
            ("transcodegpu", sum(node.gpu_workers for node in nodes)),
        ):
            if count:
                continue
            await self._call(
                "POST",
                "alter-worker-limit",
                {"nodeID": nodes[0].id, "process": "increase", "workerType": kind},
            )
            raised.append(f"{nodes[0].name}: {kind}")
        return raised

    # ------------------------------------------------------------- plugin and libraries

    async def prepare(
        self, folders: Sequence[str], options: ConvertOptions, *, cache_path: str
    ) -> dict[str, str]:
        await self._upload_plugin()
        libraries = {}
        for folder in folders:
            doc_id = library_id(folder)
            existing = await self._doc(_LIBRARIES, doc_id)
            if existing is None:
                await self._db(
                    _LIBRARIES,
                    "insert",
                    docID=doc_id,
                    obj=_new_library(folder, options, cache_path),
                )
            else:
                wanted = _managed(folder, options, cache_path)
                if any(existing.get(key) != value for key, value in wanted.items()):
                    await self._db(_LIBRARIES, "update", docID=doc_id, obj={**existing, **wanted})
            libraries[folder] = doc_id
        return libraries

    async def _upload_plugin(self) -> None:
        source = plugin_source()
        found = await self._call(
            "POST", "read-plugin-text", {"pluginSource": "Local", "pluginID": PLUGIN_ID}
        )
        # The answer is [found, id, text].
        if isinstance(found, list) and len(found) == 3 and found[0] and found[2] == source:
            return
        await self._call(
            "POST",
            "save-plugin-text",
            {"pluginSource": "Local", "pluginID": PLUGIN_ID, "text": source},
        )
        await self._call("POST", "sync-plugins", {})

    # --------------------------------------------------------------------------- files

    async def queue(self, library: str, path: str) -> None:
        if await self._doc(_STAGED, path) is not None:
            await self.discard(path)
        await self._db(_FILES, "removeOne", docID=path)
        await self._call(
            "POST",
            "scan-files",
            {
                "scanConfig": {
                    "dbID": library,
                    "mode": "scanFolderWatcher",
                    "arrayOrPath": [path],
                }
            },
        )

    async def progress(self, path: str) -> FileProgress:
        staged = await self._doc(_STAGED, path)
        if staged is not None:
            return await self._staged_progress(path, staged)
        found = await self._doc(_FILES, path)
        if found is None:
            return FileProgress(state=FileState.UNKNOWN)
        state = _DECISIONS.get(str(found.get("TranscodeDecisionMaker")), FileState.QUEUED)
        if state is FileState.QUEUED:
            return await self._running(path, FileState.QUEUED)
        progress = FileProgress(state=state, output=_summary(found))
        if state in (FileState.NOT_REQUIRED, FileState.FAILED):
            await self._add_report(progress, found.get("footprintId"))
        return progress

    async def _staged_progress(self, path: str, staged: dict[str, Any]) -> FileProgress:
        status = str(staged.get("status") or "")
        if status == "transcodeSuccess":
            progress = FileProgress(
                state=FileState.READY,
                original=_summary(staged.get("originalLibraryFile")),
                output=_summary(staged.get("lastCompletedCacheFile")),
            )
            await self._add_report(progress, (staged.get("job") or {}).get("footprintId"))
            return progress
        if status == "transcodeCancelled":
            return FileProgress(state=FileState.CANCELLED)
        if status == "transcodeError":
            return FileProgress(state=FileState.FAILED, detail=staged.get("transcodeErrorReason"))
        return await self._running(path, FileState.RUNNING)

    async def _running(self, path: str, otherwise: FileState) -> FileProgress:
        workers = await self._workers_on(path)
        if not workers:
            return FileProgress(state=otherwise)
        worker = workers[0][2]
        percent = _float(worker.get("percentage"))
        eta = str(worker.get("ETA") or "") or None
        encoder = _VIDEO_ENCODER.search(str(worker.get("preset") or ""))
        return FileProgress(
            state=FileState.RUNNING,
            percent=min(max(percent, 0.0), 100.0),
            eta=eta if eta and eta != "Calculating..." else None,
            fps=_float(worker.get("fps")) or None,
            encoder=encoder.group(1) if encoder else None,
        )

    async def _add_report(self, progress: FileProgress, footprint: object) -> None:
        """What the plugin said about the file. Tdarr writes the report a moment after the job,
        so it may not be there yet; the state stands either way."""
        if not footprint:
            return
        try:
            names = await self._call("POST", "list-footprintId-reports", {"footprintId": footprint})
            job = _latest_report(names)
            if job is None:
                return
            report = await self._call("GET", f"job-reports/{job}")
        except IntegrationResponseError:
            return
        if not isinstance(report, dict):
            return
        said, error = read_report(str(report.get("text") or ""))
        if said.get("result") == "skip":
            progress.reason = str(said.get("reason") or "")
        progress.encoder = str(said["encoder"]) if said.get("encoder") else None
        if progress.state is FileState.FAILED:
            progress.detail = error

    async def accept(self, path: str) -> bool:
        staged = await self._doc(_STAGED, path)
        if staged is None or staged.get("status") != "transcodeSuccess":
            return False
        await self._verdict(staged, "accept")
        return True

    async def _verdict(self, staged: dict[str, Any], verdict: str) -> None:
        await self._call("POST", "transcode-user-verdict", {"obj": staged, "verdict": verdict})

    async def discard(self, path: str) -> None:
        for node_id, worker_id, _ in await self._workers_on(path):
            await self._call(
                "POST",
                "cancel-worker-item",
                {"nodeID": node_id, "workerID": worker_id, "cause": "user"},
            )
        staged = await self._doc(_STAGED, path)
        if staged is not None and staged.get("status") == "transcodeSuccess":
            # "fail" also deletes the converted copy. Tdarr does that a moment later.
            await self._verdict(staged, "fail")
            for _ in range(_WAIT_FOR_VERDICT):
                if await self._doc(_STAGED, path) is None:
                    break
                await asyncio.sleep(0.5)
        elif staged is not None:
            await self._db(_STAGED, "removeOne", docID=path)
        await self._db(_FILES, "removeOne", docID=path)


def build(config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> Tdarr:
    return Tdarr(config, transport=transport)
