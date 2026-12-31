"""Converting big files down with Tdarr (``docs/verkleinern.md``).

Off by default. Switched on, it converts only what a person asks for (a title page, "Jetzt
verkleinern") until one of the automatics is switched on as well: so a few films can be tried
first. The original is deleted only after the converted copy passed Filmarr's check.
"""

from typing import ClassVar, Literal

from pydantic import Field, field_validator

from filmarr.core.settings.base import SettingsSection, TrimmedStr
from filmarr.core.settings.sections.summary import TimeOfDay

RESOLUTIONS = (720, 1080)


def path_pairs(value: str) -> list[tuple[str, str]]:
    """``/data/media=/media; /data/tv=/tv`` as pairs (Radarr/Sonarr path, Tdarr path)."""
    pairs: list[tuple[str, str]] = []
    for part in value.split(";"):
        if not part.strip():
            continue
        source, sign, target = part.partition("=")
        source, target = source.strip(), target.strip()
        if not sign or not source.startswith("/") or not target.startswith("/"):
            raise ValueError("write paths as /path/in/radarr=/path/in/tdarr, more with ;")
        pairs.append((source.rstrip("/") or "/", target.rstrip("/") or "/"))
    return pairs


class TranscodingSettings(SettingsSection):
    section: ClassVar[str] = "transcoding"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    automatic_new: bool = False
    """Convert new downloads (added after this was switched on) as soon as they are in."""
    automatic_existing: bool = False
    """Convert the files that are there already, the biggest first."""
    movies: bool = True
    """The automatics cover films."""
    series: bool = True
    """The automatics cover episodes."""

    target_resolution: int = 1080
    """Files above this are converted down to it: 720 or 1080 lines."""
    large_files: bool = False
    """Also convert files at the target that take more than ``large_gb_per_hour``."""
    large_gb_per_hour: int = Field(default=5, ge=2, le=50)
    """GB per hour of playing: a 1080p remux takes about 10, a usual download 2 to 5."""
    video_codec: Literal["h264", "h265"] = "h264"
    """``h264`` plays in every browser; ``h265`` is smaller."""
    audio: Literal["aac", "copy"] = "aac"
    container: Literal["keep", "mp4"] = "keep"
    quality: Literal["high", "medium", "small"] = "medium"
    keep_hdr: bool = False
    """H.265 only: leave HDR as HDR. Off: HDR films become SDR."""

    torrent_seed_hours: int = Field(default=72, ge=0, le=24 * 365)
    """A file from a torrent waits until the torrent has seeded this long."""
    delete_torrent: bool = True
    """Delete the torrent and its files after its files are converted, to free their room."""

    pause_while_watching: bool = True
    """Convert only while nobody watches anything in Jellyfin."""
    stop_while_watching: bool = True
    """Someone starts watching: cancel the running conversion, it starts over later. Off:
    it is finished, only no new one starts."""
    window: bool = True
    """Convert the existing files only inside the hours below."""
    window_start: TimeOfDay = "02:00"
    window_end: TimeOfDay = "06:00"

    tdarr_cache: TrimmedStr = "/temp"
    """The folder Tdarr converts into (a volume of its container)."""
    path_map: TrimmedStr = ""
    """Where Tdarr sees the media under another path than Radarr and Sonarr:
    ``/data/media=/media``, more pairs with ``;``."""

    @field_validator("target_resolution")
    @classmethod
    def _known_resolution(cls, value: int) -> int:
        if value not in RESOLUTIONS:
            raise ValueError("must be 720 or 1080")
        return value

    @field_validator("tdarr_cache")
    @classmethod
    def _cache(cls, value: str) -> str:
        if not value.startswith("/"):
            raise ValueError("must be a path like /temp")
        return value

    @field_validator("path_map")
    @classmethod
    def _paths(cls, value: str) -> str:
        path_pairs(value)
        return value
