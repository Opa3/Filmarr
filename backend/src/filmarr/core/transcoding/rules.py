"""The decisions of the converting that need no service: which files are too big, where they are,
when to convert them and whether a result may replace its original."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import time
from pathlib import PurePosixPath

from filmarr.core.settings.sections.summary import time_of_day
from filmarr.core.settings.sections.transcoding import TranscodingSettings
from filmarr.integrations.managers.base import MediaFile
from filmarr.integrations.transcoder.base import ConvertOptions, MediaSummary

GIB = 1024**3
FRAMES = {1080: (1920, 1080), 720: (1280, 720)}
TOLERANCE = 1.1
"""A file only just above the target (1088 lines, 1998 pixels wide) is not converted."""
DURATION_SLACK = 3.0
"""Seconds a converted file may differ in length (or 1 %, whatever is more)."""
_HDR = ("smpte2084", "arib-std-b67")
_HASH = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")


@dataclass(frozen=True)
class Limits:
    """Which files are converted."""

    target: int
    """Files above this resolution."""
    large: int = 0
    """Files at it that take at least this many GB an hour, 0: none."""


def above(width: int, height: int, target: int) -> bool:
    max_width, max_height = FRAMES[target]
    return width > max_width * TOLERANCE or height > max_height * TOLERANCE


def dimensions(file: MediaFile) -> tuple[int, int]:
    """Width and height of a file as Radarr and Sonarr read them from it, else the lines of its
    quality (width 0)."""
    if file.resolution:
        width, _, height = file.resolution.partition("x")
        if width.isdigit() and height.isdigit():
            return int(width), int(height)
    lines = file.quality.resolution if file.quality else None
    return 0, lines or 0


def limits(settings: TranscodingSettings) -> Limits:
    large = settings.large_gb_per_hour if settings.large_files else 0
    return Limits(settings.target_resolution, large)


def large(file: MediaFile, limit: int) -> bool:
    """Whether the file takes at least ``limit`` GB an hour (0: no limit)."""
    seconds = file.duration_seconds or 0
    return bool(limit and seconds) and file.size_bytes * 3600 >= limit * GIB * seconds


def wanted(file: MediaFile, limits: Limits) -> bool:
    """Whether the file is one to convert."""
    return above(*dimensions(file), limits.target) or large(file, limits.large)


def is_torrent(download_id: str | None) -> bool:
    """A torrent's info hash; SABnzbd numbers its jobs otherwise."""
    return bool(download_id) and _HASH.fullmatch(download_id or "") is not None


def map_path(path: str, pairs: Sequence[tuple[str, str]]) -> str:
    """The path as Tdarr sees it. The longest matching pair wins."""
    for source, target in sorted(pairs, key=lambda pair: len(pair[0]), reverse=True):
        if path.rstrip("/") == source.rstrip("/"):
            return target
        prefix = source if source.endswith("/") else f"{source}/"
        if path.startswith(prefix):
            return f"{target.rstrip('/')}/{path[len(prefix) :]}"
    return path


def within(path: str, folder: str) -> bool:
    """Whether ``path`` is ``folder`` or lies below it."""
    folder = folder.rstrip("/")
    return path.rstrip("/") == folder or path.startswith(f"{folder}/")


def with_container(path: str, container: str) -> str:
    """The path of the file after the conversion, which may change its extension."""
    if not container:
        return path
    current = PurePosixPath(path).suffix.lstrip(".")
    if current.lower() == container.lower():
        return path
    return f"{path[: -len(current) - 1] if current else path}.{container}"


def in_window(now: time, start: str, end: str) -> bool:
    """Whether the time of day lies in the window; it may go over midnight (22:00 to 06:00)."""
    begin = time(*time_of_day(start))
    finish = time(*time_of_day(end))
    if begin == finish:
        return True
    if begin < finish:
        return begin <= now < finish
    return now >= begin or now < finish


def options(settings: TranscodingSettings) -> ConvertOptions:
    return ConvertOptions(
        target=str(settings.target_resolution),
        video=settings.video_codec,
        audio=settings.audio,
        container=settings.container,
        quality=settings.quality,
        keep_hdr="true" if settings.keep_hdr else "false",
        large_gb_per_hour=str(limits(settings).large),
    )


def check_result(
    original: MediaSummary | None, output: MediaSummary | None, settings: TranscodingSettings
) -> str | None:
    """Why the converted file must not replace the original, or ``None`` when it may."""
    if original is None or output is None or output.size_bytes <= 0 or output.width <= 0:
        return "no_result"
    slack = max(DURATION_SLACK, original.duration * 0.01)
    if original.duration > 0 and abs(original.duration - output.duration) > slack:
        return "duration"
    target = settings.target_resolution
    if above(output.width, output.height, target):
        return "too_large"
    max_width, max_height = FRAMES[target]
    if original.width and original.height:
        factor = min(max_width / original.width, max_height / original.height, 1.0)
        if output.width < original.width * factor * 0.9:
            return "too_small"
    if output.video_codec != ("hevc" if settings.video_codec == "h265" else "h264"):
        return "codec"
    if output.audio_tracks < original.audio_tracks:
        return "audio_lost"
    keeps_hdr = settings.keep_hdr and settings.video_codec == "h265"
    if not keeps_hdr and output.color_transfer in _HDR:
        return "hdr"
    if output.size_bytes >= original.size_bytes:
        return "bigger"
    return None
