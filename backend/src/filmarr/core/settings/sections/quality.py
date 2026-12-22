"""Quality rules (FP-21.4): which resolution, how big, which languages.

Edited in the web UI. Off by default: while ``enabled`` is false Filmarr changes nothing in
Radarr, Sonarr and Bazarr. See ``docs/qualitaet.md``.
"""

from typing import ClassVar, Self

from pydantic import Field, field_validator, model_validator

from filmarr.core.quality.languages import LANGUAGES
from filmarr.core.settings.base import SettingsSection

RESOLUTIONS = (480, 720, 1080, 2160)
MAX_LANGUAGES = 4


def _languages(codes: list[str]) -> list[str]:
    cleaned = [code.strip().lower() for code in codes if code.strip()]
    unknown = sorted(set(cleaned) - set(LANGUAGES))
    if unknown:
        raise ValueError(f"unknown language: {', '.join(unknown)}")
    if len(set(cleaned)) != len(cleaned):
        raise ValueError("a language is listed twice")
    if len(cleaned) > MAX_LANGUAGES:
        raise ValueError(f"at most {MAX_LANGUAGES} languages")
    return cleaned


class QualitySettings(SettingsSection):
    section: ClassVar[str] = "quality"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    """Keep the profile "Filmarr" in Radarr and Sonarr and the language profile in Bazarr up to
    date with these rules."""

    min_resolution: int = 720
    """Lowest resolution (lines) a release may have: 480, 720, 1080 or 2160."""
    max_resolution: int = 1080
    """Highest resolution a release may have. Nothing above is ever downloaded."""
    upgrades: bool = True
    """Replace a file when a better release turns up (higher resolution up to the maximum, or
    more of the wanted audio languages), until the best is there."""

    max_movie_gb: float = Field(default=15.0, ge=0, le=10_000)
    """A film release above this size is refused. 0: no limit."""
    max_episode_gb: float = Field(default=4.0, ge=0, le=10_000)
    """An episode release above this size is refused. 0: no limit."""
    max_season_gb: float = Field(default=50.0, ge=0, le=10_000)
    """A season pack above this size is refused. 0: no limit."""

    audio_languages: list[str] = Field(default_factory=lambda: ["de", "en"])
    """Wanted audio languages, the most wanted first. Each counts more than all the later ones
    together, so a release with an earlier language beats one that only has later ones."""
    audio_original: bool = True
    """Also accept (as the last choice) the original language of the title."""
    audio_required: bool = True
    """Refuse a release that has none of the wanted languages. Off: the languages only decide
    which release is taken when there are several."""

    subtitle_languages: list[str] = Field(default_factory=lambda: ["de", "en"])
    """Subtitle languages Bazarr looks for. Empty: Bazarr stays as it is."""
    subtitle_skip_if_audio: bool = True
    """No subtitle in a language that the audio already has."""

    @field_validator("audio_languages", "subtitle_languages")
    @classmethod
    def _known_languages(cls, codes: list[str]) -> list[str]:
        return _languages(codes)

    @field_validator("min_resolution", "max_resolution")
    @classmethod
    def _known_resolution(cls, value: int) -> int:
        if value not in RESOLUTIONS:
            raise ValueError(f"must be one of {', '.join(str(r) for r in RESOLUTIONS)}")
        return value

    @model_validator(mode="after")
    def _range(self) -> Self:
        if self.min_resolution > self.max_resolution:
            raise ValueError("min_resolution must not be above max_resolution")
        return self
