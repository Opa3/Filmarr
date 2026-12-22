"""From the rules to what Radarr, Sonarr and Bazarr are told: no HTTP, no database.

**How the rules become a profile.** A Radarr or Sonarr profile ranks releases by quality first,
then by the score of the custom formats, then by smaller things (protocol, age, size). The
language has to win over the resolution, so the profile gives it no way to rank by quality:

* *Resolution.* The profile has **one** step with every real quality (HDTV, WEB, Bluray, Remux)
  from the minimum to the maximum resolution. Inside a step all qualities are equal, so the
  custom formats below decide. Each resolution above the smallest one earns ``RESOLUTION_WEIGHT``
  points more than the one below it, far less than any language: of two releases with the same
  languages the sharper one wins, but a release with a better language wins over a sharper one.
  The cutoff is the step. Qualities below the minimum and the junk (camera copies and the like)
  are not allowed and rank at the bottom, so a file of such a quality counts as worse than
  anything allowed and gets replaced. Qualities above the maximum are not allowed either, but
  they rank at the **top**: a file of such a quality (a 4K file when 1080p is the maximum) counts
  as better than anything allowed, so it is neither replaced nor searched an upgrade for. A new
  release of such a quality is never downloaded.
* *Audio languages.* One custom format per wanted language (and one for the original language
  of the title), each worth a power of two times ``LANGUAGE_WEIGHT``: each language counts more
  than all the later ones together, so a release with the first language beats one with only
  later ones, and with the same first language the one with more of the rest wins. With
  ``audio_required`` the minimum score is the weight of the least wanted language, so a release
  without any is refused; the upgrade goal is the sum of all weights plus the points of the
  sharpest resolution.
* *Size.* A custom format worth ``TOO_BIG`` for a release above the limit. The score is below
  every minimum, so the release is refused. Radarr and Sonarr compare the size of the whole
  release: a season pack is one release, so it has its own limit. A file that is already there
  scores like a release, so a file above the limit counts as worse than any release within it.
* *Subtitles.* Bazarr gets a language profile with the wanted languages, none of them a cutoff.

The services parse a language from the release name; where the name says none they assume the
original language of the title. That is why a plain English release of an English film counts as
English without any tag.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from filmarr.core.quality.languages import LANGUAGES
from filmarr.core.settings.sections.quality import RESOLUTIONS, QualitySettings
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import (
    CustomFormatDraft,
    FormatCondition,
    FormatKind,
    Language,
    ProfileDraft,
    QualityOption,
    QualityStep,
)
from filmarr.integrations.subtitles.base import LanguageProfileDraft, ProfileEntry

PROFILE_NAME = "Filmarr"
"""Name of the quality profile in Radarr and Sonarr and of the language profile in Bazarr."""
FORMAT_PREFIX = "Filmarr: "
"""Every custom format Filmarr writes starts with this. Others are never touched."""
LANGUAGE_WEIGHT = 100
RESOLUTION_WEIGHT = 10
"""Points one resolution earns over the next smaller one. At most three steps (30) make up the
sharpest resolution, below ``LANGUAGE_WEIGHT``: no resolution can stand in for a language."""
TOO_BIG = -100_000
"""Far below any sum of language weights (at most 5 languages: 3100)."""
NO_LIMIT_GB = 100_000
"""Upper end of a size condition. The services take no open end."""
ORIGINAL = "Original"
"""The language the services call the original language of each title (id -2)."""

_RELEASE_SINGLE = 1
_RELEASE_SEASON_PACK = 3
_JUNK_SOURCES = frozenset({"unknown", "workprint", "cam", "telesync", "telecine", "televisionraw"})
_JUNK_MODIFIERS = frozenset({"regional", "screener", "brdisk", "rawhd"})


class PlanError(Exception):
    """The rules cannot be written to this service. The message is English, for the logs and
    the page (it names the service and what is missing)."""


@dataclass(frozen=True)
class ManagerPlan:
    """What Radarr or Sonarr get: the custom formats first, then the profile that scores them."""

    formats: tuple[CustomFormatDraft, ...]
    profile: ProfileDraft


# ---------------------------------------------------------------------------- resolution


def resolution_of(option: QualityOption) -> int | None:
    """The step of the rules (480, 720, 1080, 2160) a quality belongs to, ``None`` for
    qualities nobody wants: camera copies, screeners, raw captures, disc images, unknown."""
    source = (option.source or "").lower()
    if source in _JUNK_SOURCES or (option.modifier or "").lower() in _JUNK_MODIFIERS:
        return None
    lines = option.resolution or 0
    if lines == 0:
        return 480 if source == "dvd" else None
    if lines <= 576:
        return 480
    if lines <= 720:
        return 720
    if lines <= 1080:
        return 1080
    return 2160


def allowed_resolutions(settings: QualitySettings) -> list[int]:
    """The resolutions between the minimum and the maximum, smallest first."""
    return [r for r in RESOLUTIONS if settings.min_resolution <= r <= settings.max_resolution]


def step_name(settings: QualitySettings) -> str:
    low, high = settings.min_resolution, settings.max_resolution
    return f"{low}p" if low == high else f"{low}p-{high}p"


def build_steps(
    options: Sequence[QualityOption], settings: QualitySettings
) -> tuple[QualityStep, ...]:
    """One step with every real quality from the minimum to the maximum resolution, or none
    where the service has no such quality."""
    wanted = set(allowed_resolutions(settings))
    ids = tuple(sorted(option.id for option in options if resolution_of(option) in wanted))
    return (QualityStep(name=step_name(settings), quality_ids=ids),) if ids else ()


def qualities_above(options: Sequence[QualityOption], settings: QualitySettings) -> tuple[int, ...]:
    """The real qualities sharper than the maximum, in the order of the service (worst
    first)."""
    return tuple(
        option.id
        for option in options
        if (resolution := resolution_of(option)) is not None
        and resolution > settings.max_resolution
    )


# ----------------------------------------------------------------------------- languages


def audio_weights(settings: QualitySettings) -> list[tuple[str, int]]:
    """``(name of the custom format, weight)`` per wanted audio language, best first. The
    original language comes last."""
    names = [f"{FORMAT_PREFIX}Audio {code}" for code in settings.audio_languages]
    if settings.audio_original:
        names.append(f"{FORMAT_PREFIX}Audio {ORIGINAL}")
    count = len(names)
    return [(name, LANGUAGE_WEIGHT * 2 ** (count - 1 - index)) for index, name in enumerate(names)]


def _language_id(service: str, languages: Sequence[Language], name: str) -> int:
    for language in languages:
        if language.name.lower() == name.lower():
            return language.id
    raise PlanError(f"{service} does not know the language {name}")


def _language_format(
    service: str, languages: Sequence[Language], format_name: str, language: str
) -> CustomFormatDraft:
    return CustomFormatDraft(
        name=format_name,
        conditions=(
            FormatCondition(
                kind=FormatKind.LANGUAGE,
                name=language,
                fields={
                    "value": _language_id(service, languages, language),
                    "exceptLanguage": False,
                },
                required=True,
            ),
        ),
    )


# ------------------------------------------------------------------------------ resolution


def resolution_formats(settings: QualitySettings) -> list[tuple[CustomFormatDraft, int]]:
    """A format and its score for every allowed resolution but the smallest."""
    formats: list[tuple[CustomFormatDraft, int]] = []
    for rank, resolution in enumerate(allowed_resolutions(settings)):
        if rank == 0:
            continue
        formats.append(
            (
                CustomFormatDraft(
                    name=f"{FORMAT_PREFIX}Auflösung {resolution}p",
                    conditions=(
                        FormatCondition(
                            kind=FormatKind.RESOLUTION,
                            name=f"{resolution}p",
                            fields={"value": resolution},
                            required=True,
                        ),
                    ),
                ),
                RESOLUTION_WEIGHT * rank,
            )
        )
    return formats


# --------------------------------------------------------------------------------- size


def _too_big(name: str, condition_name: str, limit_gb: float) -> CustomFormatDraft:
    return CustomFormatDraft(
        name=f"{FORMAT_PREFIX}{name}",
        conditions=(_size_over(condition_name, limit_gb),),
    )


def _size_over(name: str, limit_gb: float) -> FormatCondition:
    return FormatCondition(
        kind=FormatKind.SIZE,
        name=name,
        fields={"min": limit_gb, "max": NO_LIMIT_GB},
        required=True,
    )


def _release_type(name: str, value: int) -> FormatCondition:
    return FormatCondition(
        kind=FormatKind.RELEASE_TYPE, name=name, fields={"value": value}, required=True
    )


def _size_formats(kind: ServiceKind, settings: QualitySettings) -> list[CustomFormatDraft]:
    if kind is ServiceKind.RADARR:
        if settings.max_movie_gb <= 0:
            return []
        return [
            _too_big(
                "Film zu groß", f"Mehr als {settings.max_movie_gb:g} GB", settings.max_movie_gb
            )
        ]
    formats: list[CustomFormatDraft] = []
    if settings.max_episode_gb > 0:
        formats.append(
            CustomFormatDraft(
                name=f"{FORMAT_PREFIX}Folge zu groß",
                conditions=(
                    _size_over(f"Mehr als {settings.max_episode_gb:g} GB", settings.max_episode_gb),
                    _release_type("Einzelne Folge", _RELEASE_SINGLE),
                ),
            )
        )
    if settings.max_season_gb > 0:
        formats.append(
            CustomFormatDraft(
                name=f"{FORMAT_PREFIX}Staffel zu groß",
                conditions=(
                    _size_over(f"Mehr als {settings.max_season_gb:g} GB", settings.max_season_gb),
                    _release_type("Staffelpaket", _RELEASE_SEASON_PACK),
                ),
            )
        )
    return formats


# ------------------------------------------------------------------------------ the plan


def build_manager_plan(
    kind: ServiceKind,
    settings: QualitySettings,
    options: Sequence[QualityOption],
    languages: Sequence[Language],
) -> ManagerPlan:
    """The custom formats and the profile for Radarr (``kind`` radarr) or Sonarr."""
    service = "Radarr" if kind is ServiceKind.RADARR else "Sonarr"
    steps = build_steps(options, settings)
    if not steps:
        raise PlanError(
            f"{service} has no quality between {settings.min_resolution}p and "
            f"{settings.max_resolution}p"
        )

    formats: list[CustomFormatDraft] = []
    scores: dict[str, int] = {}
    weights = audio_weights(settings)
    wanted = [*(LANGUAGES[code] for code in settings.audio_languages)]
    if settings.audio_original:
        wanted.append(ORIGINAL)
    for (format_name, weight), language in zip(weights, wanted, strict=True):
        formats.append(_language_format(service, languages, format_name, language))
        scores[format_name] = weight

    sharpest = 0
    for draft, score in resolution_formats(settings):
        formats.append(draft)
        scores[draft.name] = score
        sharpest = max(sharpest, score)

    for draft in _size_formats(kind, settings):
        formats.append(draft)
        scores[draft.name] = TOO_BIG

    lowest = min((weight for _, weight in weights), default=0)
    profile = ProfileDraft(
        name=PROFILE_NAME,
        upgrade_allowed=settings.upgrades,
        steps=steps,
        above_quality_ids=qualities_above(options, settings),
        cutoff=steps[-1].name,
        min_format_score=lowest if settings.audio_required else 0,
        cutoff_format_score=(sum(weight for _, weight in weights) + sharpest)
        if settings.upgrades
        else 0,
        format_scores=scores,
        any_language=True,
    )
    return ManagerPlan(formats=tuple(formats), profile=profile)


def build_subtitle_draft(settings: QualitySettings) -> LanguageProfileDraft | None:
    """The language profile for Bazarr, ``None`` where no subtitle language is wanted."""
    if not settings.subtitle_languages:
        return None
    return LanguageProfileDraft(
        name=PROFILE_NAME,
        entries=tuple(
            ProfileEntry(code=code, audio_exclude=settings.subtitle_skip_if_audio)
            for code in settings.subtitle_languages
        ),
    )
