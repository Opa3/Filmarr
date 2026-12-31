"""The Tdarr adapter against a small imitation of Tdarr 3.14 (the answers as recorded there)."""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.transcoder.base import ConvertOptions, FileState
from filmarr.integrations.transcoder.tdarr import PLUGIN_ID, Tdarr, build, library_id, read_report

KEY = "tapi_test_0123456789"
PATH = "/data/movies/Dune (2021)/Dune.mkv"
REPORT = """2026-12-30T22:00:01.000Z Starting
2026-12-30T22:00:02.000Z FILMARR {"result":"convert","pipeline":"qsv","encoder":"h264_qsv"}
2026-12-30T22:10:00.000Z Done
"""


class FakeTdarr:
    """cruddb over plain dictionaries, one node, the plugin store and reports."""

    def __init__(self) -> None:
        self.db: dict[str, dict[str, dict[str, Any]]] = {
            "SettingsGlobalJSONDB": {"globalsettings": {"_id": "globalsettings"}},
            "LibrarySettingsJSONDB": {},
            "FileJSONDB": {},
            "StagedJSONDB": {},
        }
        self.node: dict[str, Any] = {
            "nodeName": "node",
            "nodePaused": False,
            "workerLimits": {"transcodecpu": 0, "transcodegpu": 0},
            "workers": {},
        }
        self.plugins: dict[str, str] = {}
        self.calls: list[tuple[str, Any]] = []
        self.reports: dict[str, str] = {}

    def done(self, name: str) -> list[Any]:
        return [data for call, data in self.calls if call == name]

    def handle(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.removeprefix("/api/v2/")
        if name == "status":
            return httpx.Response(200, json={"status": "good", "version": "3.14.00"})
        if request.headers.get("x-api-key") != KEY:
            return httpx.Response(401, json={"message": "Unauthorized"})
        data = json.loads(request.content)["data"] if request.content else None
        self.calls.append((name, data))
        return self.answer(name, data)

    def answer(self, name: str, data: Any) -> httpx.Response:
        if name == "cruddb":
            table = self.db[data["collection"]]
            doc = data.get("docID")
            match data["mode"]:
                case "getById":
                    return (
                        httpx.Response(200, json=table[doc])
                        if doc in table
                        else httpx.Response(200)
                    )
                case "insert":
                    table[doc] = data["obj"]
                case "update":
                    table[doc] = data["obj"]
                case "removeOne":
                    table.pop(doc, None)
            return httpx.Response(200, text="OK")
        if name == "read-plugin-text":
            text = self.plugins.get(data["pluginID"], "")
            return httpx.Response(200, json=[bool(text), data["pluginID"], text])
        if name == "save-plugin-text":
            self.plugins[data["pluginID"]] = data["text"]
            return httpx.Response(200, text="OK")
        if name in ("sync-plugins", "scan-files", "cancel-worker-item"):
            return httpx.Response(200, text="OK")
        if name == "get-nodes":
            return httpx.Response(200, json={"abc": self.node})
        if name == "alter-worker-limit":
            self.node["workerLimits"][data["workerType"]] += 1
            return httpx.Response(200, text="OK")
        if name == "transcode-user-verdict":
            path = data["obj"]["_id"]
            self.db["StagedJSONDB"].pop(path, None)
            decision = "Transcode success" if data["verdict"] == "accept" else "Transcode error"
            self.db["FileJSONDB"][path] = {"_id": path, "TranscodeDecisionMaker": decision}
            return httpx.Response(200, text="OK")
        if name == "list-footprintId-reports":
            names = ["fp()3.14.00()transcode()job1()1767000000.txt"] if self.reports else []
            return httpx.Response(200, json=names)
        if name.startswith("job-reports/"):
            job = name.removeprefix("job-reports/")
            return httpx.Response(200, json={"jobId": job, "text": self.reports[job]})
        return httpx.Response(404, json={"message": "Not Found"})


def config(key: str = KEY) -> ConnectionConfig:
    return ConnectionConfig(
        id=1,
        kind=ServiceKind.TDARR,
        name="Tdarr",
        base_url="http://tdarr:8266",
        api_key=SecretStr(key),
    )


@pytest.fixture
def server() -> FakeTdarr:
    return FakeTdarr()


@pytest.fixture
async def tdarr(server: FakeTdarr) -> AsyncIterator[Tdarr]:
    async with build(config(), transport=httpx.MockTransport(server.handle)) as adapter:
        yield adapter


async def test_the_check_needs_the_key(server: FakeTdarr, tdarr: Tdarr) -> None:
    status = await tdarr.status()

    assert (status.ok, status.version) == (True, "3.14.00")
    async with build(config("wrong"), transport=httpx.MockTransport(server.handle)) as other:
        refused = await other.status()
    assert not refused.ok


async def test_the_plugin_and_a_library_per_folder_are_set_up_once(
    server: FakeTdarr, tdarr: Tdarr
) -> None:
    options = ConvertOptions(target="1080", video="h264")

    libraries = await tdarr.prepare(["/data/movies"], options, cache_path="/temp")

    assert libraries == {"/data/movies": library_id("/data/movies")}
    assert PLUGIN_ID in server.plugins[PLUGIN_ID]
    library = server.db["LibrarySettingsJSONDB"][libraries["/data/movies"]]
    assert (library["folder"], library["cache"]) == ("/data/movies", "/temp")
    assert library["folderWatching"] is False
    assert library["pluginIDs"][0]["InputsDB"]["video"] == "h264"

    library["priority"] = 7  # a person's choice in Tdarr stays
    server.calls.clear()
    await tdarr.prepare(["/data/movies"], options, cache_path="/temp")
    assert server.done("save-plugin-text") == []
    assert [data["mode"] for data in server.done("cruddb")] == ["getById"]

    await tdarr.prepare(
        ["/data/movies"], options.model_copy(update={"video": "h265"}), cache_path="/temp"
    )
    changed = server.db["LibrarySettingsJSONDB"][libraries["/data/movies"]]
    assert changed["pluginIDs"][0]["InputsDB"]["video"] == "h265"
    assert changed["priority"] == 7


async def test_a_worker_of_each_kind_is_started_where_there_is_none(
    server: FakeTdarr, tdarr: Tdarr
) -> None:
    server.node["workerLimits"]["transcodecpu"] = 2

    assert await tdarr.ensure_workers() == ["node: transcodegpu"]
    assert server.node["workerLimits"] == {"transcodecpu": 2, "transcodegpu": 1}
    assert await tdarr.ensure_workers() == []


async def test_queueing_forgets_the_old_record_and_scans_the_one_file(
    server: FakeTdarr, tdarr: Tdarr
) -> None:
    server.db["FileJSONDB"][PATH] = {"_id": PATH, "TranscodeDecisionMaker": "Transcode success"}

    await tdarr.queue("filmarr_x", PATH)

    assert PATH not in server.db["FileJSONDB"]
    assert server.done("scan-files") == [
        {"scanConfig": {"dbID": "filmarr_x", "mode": "scanFolderWatcher", "arrayOrPath": [PATH]}}
    ]


def staged(status: str = "transcodeSuccess") -> dict[str, Any]:
    streams = [
        {
            "codec_type": "video",
            "codec_name": "hevc",
            "width": 3840,
            "height": 1600,
            "color_transfer": "smpte2084",
        },
        {"codec_type": "audio", "codec_name": "ac3"},
    ]
    output = [
        {
            "codec_type": "video",
            "codec_name": "h264",
            "width": 1920,
            "height": 800,
            "color_transfer": "bt709",
        },
        {"codec_type": "audio", "codec_name": "aac"},
    ]
    return {
        "_id": PATH,
        "status": status,
        "job": {"footprintId": "fp", "jobId": "job1"},
        "originalLibraryFile": {
            "_id": PATH,
            "ffProbeData": {"streams": streams, "format": {"duration": "9000.5"}},
            "statSync": {"size": 60_000_000_000},
            "container": "mkv",
        },
        "lastCompletedCacheFile": {
            "_id": "/temp/x.mkv",
            "ffProbeData": {"streams": output},
            "file_size": 8000.0,
            "duration": 9000.4,
            "container": "mkv",
        },
    }


async def test_what_happens_to_a_file_is_read_from_the_staged_and_the_file_records(
    server: FakeTdarr, tdarr: Tdarr
) -> None:
    assert (await tdarr.progress(PATH)).state is FileState.UNKNOWN

    server.db["FileJSONDB"][PATH] = {"_id": PATH, "TranscodeDecisionMaker": "Queued"}
    assert (await tdarr.progress(PATH)).state is FileState.QUEUED

    server.node["workers"] = {"w1": {"file": PATH, "percentage": 41.5, "fps": 80, "ETA": "0:20:00"}}
    server.db["StagedJSONDB"][PATH] = staged("processing")
    running = await tdarr.progress(PATH)
    assert (running.state, running.percent, running.eta) == (FileState.RUNNING, 41.5, "0:20:00")
    assert running.encoder is None

    server.node["workers"]["w1"]["preset"] = "-i<io>-map 0:0 -c copy -c:v h264_qsv -preset slow"
    assert (await tdarr.progress(PATH)).encoder == "h264_qsv"

    server.node["workers"] = {}
    server.db["StagedJSONDB"][PATH] = staged()
    server.reports = {"job1": REPORT}
    ready = await tdarr.progress(PATH)
    assert ready.state is FileState.READY
    assert ready.original is not None and ready.output is not None
    assert (ready.original.width, ready.original.duration, ready.original.size_bytes) == (
        3840,
        9000.5,
        60_000_000_000,
    )
    assert (ready.output.width, ready.output.video_codec, ready.output.size_bytes) == (
        1920,
        "h264",
        8000 * 1024 * 1024,
    )
    assert ready.encoder == "h264_qsv"


async def test_a_file_left_alone_says_why(server: FakeTdarr, tdarr: Tdarr) -> None:
    server.db["FileJSONDB"][PATH] = {
        "_id": PATH,
        "TranscodeDecisionMaker": "Not required",
        "footprintId": "fp",
    }
    server.reports = {"job1": 'x FILMARR {"result":"skip","reason":"dolby_vision"}\n'}

    progress = await tdarr.progress(PATH)

    assert (progress.state, progress.reason) == (FileState.NOT_REQUIRED, "dolby_vision")


async def test_only_a_ready_result_is_accepted(server: FakeTdarr, tdarr: Tdarr) -> None:
    assert await tdarr.accept(PATH) is False
    server.db["StagedJSONDB"][PATH] = staged("processing")
    assert await tdarr.accept(PATH) is False

    server.db["StagedJSONDB"][PATH] = staged()
    assert await tdarr.accept(PATH) is True
    assert (await tdarr.progress(PATH)).state is FileState.DONE


async def test_discarding_stops_the_worker_and_throws_the_copy_away(
    server: FakeTdarr, tdarr: Tdarr
) -> None:
    server.node["workers"] = {"w1": {"file": PATH}}
    server.db["StagedJSONDB"][PATH] = staged()
    server.db["FileJSONDB"][PATH] = {"_id": PATH, "TranscodeDecisionMaker": "Queued"}

    await tdarr.discard(PATH)

    assert server.done("cancel-worker-item") == [
        {"nodeID": "abc", "workerID": "w1", "cause": "user"}
    ]
    assert [data["verdict"] for data in server.done("transcode-user-verdict")] == ["fail"]
    assert PATH not in server.db["StagedJSONDB"]
    assert PATH not in server.db["FileJSONDB"]


def test_the_report_of_the_plugin_is_read_out_of_the_log() -> None:
    said, error = read_report(REPORT + "2026-12-30T22:11:00.000Z ffmpeg Error: no device\n")

    assert said["encoder"] == "h264_qsv"
    assert error is not None and "no device" in error
