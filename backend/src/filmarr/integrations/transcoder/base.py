"""What Filmarr asks of a service that converts videos.

The service works on the files in place: a file is queued, converted into a temporary copy, and
only replaced when Filmarr accepts the result. Until then the original stays untouched.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel

from filmarr.integrations.base import ServiceAdapter


class ConvertOptions(BaseModel):
    """How files should look after the conversion. All values are words the plugin reads."""

    target: str = "1080"
    """``1080`` or ``720``."""
    video: str = "h264"
    """``h264`` or ``h265``."""
    audio: str = "aac"
    """``aac`` or ``copy``."""
    container: str = "keep"
    """``keep`` or ``mp4``."""
    quality: str = "medium"
    """``high``, ``medium`` or ``small``."""
    keep_hdr: str = "false"
    """``true``: HDR stays HDR (h265 only)."""
    large_gb_per_hour: str = "0"
    """A file at the target is converted too from this many GB an hour, ``0``: never."""


class FileState(StrEnum):
    UNKNOWN = "unknown"
    """The service does not know the file (not seen yet, or it cannot find it)."""
    QUEUED = "queued"
    RUNNING = "running"
    READY = "ready"
    """Converted, waits for Filmarr to accept or discard it."""
    DONE = "done"
    """The original was replaced."""
    NOT_REQUIRED = "not_required"
    FAILED = "failed"
    CANCELLED = "cancelled"


class MediaSummary(BaseModel):
    """The facts of a file Filmarr checks before it lets the original go."""

    path: str
    size_bytes: int = 0
    duration: float = 0.0
    """Seconds."""
    width: int = 0
    height: int = 0
    video_codec: str = ""
    color_transfer: str = ""
    audio_tracks: int = 0
    container: str = ""


class FileProgress(BaseModel):
    state: FileState
    percent: float | None = None
    """0 to 100 while converting."""
    eta: str | None = None
    fps: float | None = None
    original: MediaSummary | None = None
    output: MediaSummary | None = None
    reason: str | None = None
    """Why the plugin left the file alone (``dolby_vision``, ``no_encoder``, ``no_video``)."""
    encoder: str | None = None
    """What converts it, for example ``h264_qsv``."""
    detail: str | None = None
    """The service's own words about a failure."""


class TranscoderNode(BaseModel):
    """A machine of the service that converts."""

    id: str
    name: str
    paused: bool = False
    cpu_workers: int = 0
    gpu_workers: int = 0


class TranscoderSetup(BaseModel):
    """Settings of the service that matter for Filmarr."""

    auto_accept: bool = False
    """The service replaces originals without asking: Filmarr cannot check the result first."""
    paused: bool = False


class Transcoder(ServiceAdapter, Protocol):
    async def setup(self) -> TranscoderSetup: ...

    async def prepare(
        self, folders: Sequence[str], options: ConvertOptions, *, cache_path: str
    ) -> dict[str, str]:
        """Install the plugin and a library per folder. Returns library id by folder."""
        ...

    async def queue(self, library: str, path: str) -> None:
        """Ask for the file to be converted (again, if it was converted before)."""
        ...

    async def progress(self, path: str) -> FileProgress: ...

    async def accept(self, path: str) -> bool:
        """Replace the original with the converted copy. ``False``: there is none."""
        ...

    async def discard(self, path: str) -> None:
        """Stop converting the file, or throw the converted copy away. The original stays."""
        ...

    async def nodes(self) -> list[TranscoderNode]: ...

    async def ensure_workers(self) -> list[str]:
        """Give a node a CPU and a GPU worker where none has one. Returns what was raised."""
        ...
