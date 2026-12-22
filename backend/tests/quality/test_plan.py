"""From the quality rules to the profile and the custom formats (``core.quality.plan``).

The qualities are the ones Radarr 7.0.3 and Sonarr 4.0.20 reported, recorded in
``tests/integrations/managers/fixtures``.
"""

import pytest

from filmarr.core.quality.plan import (
    FORMAT_PREFIX,
    LANGUAGE_WEIGHT,
    NO_LIMIT_GB,
    PROFILE_NAME,
    RESOLUTION_WEIGHT,
    TOO_BIG,
    PlanError,
    audio_weights,
    build_manager_plan,
    build_steps,
    build_subtitle_draft,
    qualities_above,
    resolution_formats,
    resolution_of,
)
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers.base import FormatKind, Language, QualityOption
from filmarr.integrations.managers.profiles import schema_options
from tests.integrations.managers.support import fixture

LANGUAGES = [
    Language(id=-1, name="Any"),
    Language(id=-2, name="Original"),
    Language(id=1, name="English"),
    Language(id=2, name="French"),
    Language(id=3, name="Spanish"),
    Language(id=4, name="German"),
]


def options(kind: ServiceKind) -> list[QualityOption]:
    return schema_options(fixture(kind, "qualityprofile_schema"))


def rules(**values: object) -> QualitySettings:
    return QualitySettings.model_validate({"enabled": True, **values})


def steps(kind: ServiceKind, **values: object) -> dict[str, tuple[int, ...]]:
    return {step.name: step.quality_ids for step in build_steps(options(kind), rules(**values))}


# ------------------------------------------------------------------------- resolution


def test_radarr_gets_one_step_with_every_quality_from_the_minimum_to_the_maximum() -> None:
    assert steps(ServiceKind.RADARR) == {"720p-1080p": (3, 4, 5, 6, 7, 9, 14, 15, 30)}


def test_sonarr_gets_the_same_step_with_its_own_numbers_and_no_raw_captures() -> None:
    assert steps(ServiceKind.SONARR) == {"720p-1080p": (3, 4, 5, 6, 7, 9, 14, 15, 20)}


def test_the_maximum_is_never_exceeded_and_the_minimum_never_undercut() -> None:
    low = steps(ServiceKind.RADARR, min_resolution=1080, max_resolution=1080)
    high = steps(ServiceKind.RADARR, min_resolution=2160, max_resolution=2160)

    assert low == {"1080p": (3, 7, 9, 15, 30)}
    assert high == {"2160p": (16, 17, 18, 19, 31)}


def test_the_step_spans_every_resolution_in_between() -> None:
    wide = steps(ServiceKind.RADARR, min_resolution=480, max_resolution=2160)

    (name, ids) = next(iter(wide.items()))
    assert name == "480p-2160p"
    assert {3, 4, 7, 14, 16, 17, 31} <= set(ids)
    assert len(wide) == 1


def test_standard_definition_takes_the_dvd_without_lines_and_leaves_the_junk_out() -> None:
    sd = steps(ServiceKind.RADARR, min_resolution=480, max_resolution=480)

    # Camera copies, screeners, regional DVDs, disc images and raw captures are in no step.
    assert sd == {"480p": (1, 2, 8, 12, 20, 21, 23)}
    unwanted = {0, 24, 25, 26, 27, 28, 29, 22, 10}
    assert not unwanted & {
        number
        for ids in steps(ServiceKind.RADARR, min_resolution=480, max_resolution=2160).values()
        for number in ids
    }


def test_what_is_sharper_than_the_maximum_is_listed_to_rank_on_top() -> None:
    radarr = options(ServiceKind.RADARR)
    sonarr = options(ServiceKind.SONARR)

    # In the order of the service, worst first: that order is what the profile ranks by.
    assert qualities_above(radarr, rules()) == (16, 18, 17, 19, 31)
    assert qualities_above(sonarr, rules()) == (16, 17, 18, 19, 21)
    assert qualities_above(radarr, rules(max_resolution=2160)) == ()
    assert set(qualities_above(radarr, rules(min_resolution=480, max_resolution=720))) == {
        *(9, 3, 15, 7, 30),
        *(16, 18, 17, 19, 31),
    }


def test_no_quality_is_in_the_step_and_above_it() -> None:
    for kind in (ServiceKind.RADARR, ServiceKind.SONARR):
        for low, high in [(720, 1080), (480, 720), (1080, 1080), (480, 2160)]:
            settings = rules(min_resolution=low, max_resolution=high)
            (step,) = build_steps(options(kind), settings)
            assert not set(step.quality_ids) & set(qualities_above(options(kind), settings))


@pytest.mark.parametrize(
    ("source", "resolution", "modifier", "wanted"),
    [
        ("webdl", 1080, None, 1080),
        ("bluray", 576, None, 480),
        ("tv", 720, None, 720),
        ("dvd", 0, None, 480),
        ("webdl", 0, None, None),
        ("cam", 0, None, None),
        ("telesync", 1080, None, None),
        ("televisionRaw", 1080, None, None),
        ("bluray", 1080, "brdisk", None),
        ("dvd", 480, "screener", None),
        ("bluray", 2160, "remux", 2160),
        ("bluray", 1440, None, 2160),
    ],
)
def test_where_a_quality_belongs(
    source: str, resolution: int, modifier: str | None, wanted: int | None
) -> None:
    option = QualityOption(id=1, name="x", source=source, resolution=resolution, modifier=modifier)

    assert resolution_of(option) == wanted


def test_a_service_without_any_wanted_quality_is_an_error_that_names_it() -> None:
    only_uhd = [option for option in options(ServiceKind.RADARR) if option.resolution == 2160]

    with pytest.raises(PlanError, match=r"Radarr has no quality between 720p and 1080p"):
        build_manager_plan(ServiceKind.RADARR, rules(), only_uhd, LANGUAGES)


# --------------------------------------------------------------------------- languages


def test_every_language_is_worth_more_than_all_later_ones_together() -> None:
    weights = audio_weights(rules())

    assert weights == [
        (f"{FORMAT_PREFIX}Audio de", 400),
        (f"{FORMAT_PREFIX}Audio en", 200),
        (f"{FORMAT_PREFIX}Audio Original", 100),
    ]
    assert audio_weights(rules(audio_original=False)) == [
        (f"{FORMAT_PREFIX}Audio de", 200),
        (f"{FORMAT_PREFIX}Audio en", 100),
    ]
    four = audio_weights(rules(audio_languages=["de", "en", "fr", "es"]))
    assert [weight for _, weight in four] == [1600, 800, 400, 200, 100]
    for index, (_, weight) in enumerate(four):
        assert weight > sum(later for _, later in four[index + 1 :])


def test_the_language_formats_name_the_languages_by_the_ids_of_the_service() -> None:
    plan = build_manager_plan(ServiceKind.RADARR, rules(), options(ServiceKind.RADARR), LANGUAGES)

    german, english, original = plan.formats[:3]
    assert [entry.name for entry in plan.formats[:3]] == [
        "Filmarr: Audio de",
        "Filmarr: Audio en",
        "Filmarr: Audio Original",
    ]
    assert german.conditions[0].kind is FormatKind.LANGUAGE
    assert german.conditions[0].fields == {"value": 4, "exceptLanguage": False}
    assert english.conditions[0].fields["value"] == 1
    assert original.conditions[0].fields["value"] == -2
    assert all(entry.conditions[0].required for entry in plan.formats[:3])


def test_a_language_the_service_does_not_know_stops_the_plan_and_says_which() -> None:
    without_german = [language for language in LANGUAGES if language.name != "German"]

    with pytest.raises(PlanError, match=r"Sonarr does not know the language German"):
        build_manager_plan(ServiceKind.SONARR, rules(), options(ServiceKind.SONARR), without_german)


# ------------------------------------------------------------------- resolution points


def test_every_resolution_but_the_smallest_earns_a_few_points() -> None:
    formats = {
        entry.name: score
        for entry, score in resolution_formats(rules(min_resolution=480, max_resolution=2160))
    }

    assert formats == {
        "Filmarr: Auflösung 720p": 10,
        "Filmarr: Auflösung 1080p": 20,
        "Filmarr: Auflösung 2160p": 30,
    }


def test_one_resolution_alone_needs_no_points() -> None:
    assert resolution_formats(rules(min_resolution=1080, max_resolution=1080)) == []


def test_a_resolution_format_asks_the_service_for_that_resolution() -> None:
    ((entry, score),) = resolution_formats(rules())

    (condition,) = entry.conditions
    assert condition.kind is FormatKind.RESOLUTION
    assert condition.fields == {"value": 1080}
    assert condition.required
    assert score == RESOLUTION_WEIGHT


def test_no_resolution_can_stand_in_for_a_language() -> None:
    # The sharpest of the widest range is worth less than the least wanted language.
    widest = rules(
        min_resolution=480, max_resolution=2160, audio_languages=["de", "en", "fr", "es"]
    )
    plan = build_manager_plan(ServiceKind.RADARR, widest, options(ServiceKind.RADARR), LANGUAGES)
    resolution_points = [
        score for name, score in plan.profile.format_scores.items() if "Auflösung" in name
    ]

    assert max(resolution_points) < LANGUAGE_WEIGHT
    assert max(resolution_points) < plan.profile.min_format_score


# ----------------------------------------------------------------------------- profile


def test_the_profile_asks_for_a_wanted_language_and_aims_for_all_of_them() -> None:
    plan = build_manager_plan(ServiceKind.RADARR, rules(), options(ServiceKind.RADARR), LANGUAGES)
    profile = plan.profile

    assert profile.name == PROFILE_NAME == "Filmarr"
    assert [step.name for step in profile.steps] == ["720p-1080p"]
    assert profile.cutoff == "720p-1080p"
    assert profile.upgrade_allowed is True
    assert profile.min_format_score == 100
    # All languages (700) and the sharpest resolution (10).
    assert profile.cutoff_format_score == 710
    assert profile.above_quality_ids == (16, 18, 17, 19, 31)
    assert profile.any_language is True
    assert profile.format_scores == {
        "Filmarr: Audio de": 400,
        "Filmarr: Audio en": 200,
        "Filmarr: Audio Original": 100,
        "Filmarr: Auflösung 1080p": 10,
        "Filmarr: Film zu groß": TOO_BIG,
    }


def test_without_the_requirement_a_release_in_no_wanted_language_is_still_taken() -> None:
    plan = build_manager_plan(
        ServiceKind.RADARR,
        rules(audio_required=False),
        options(ServiceKind.RADARR),
        LANGUAGES,
    )

    assert plan.profile.min_format_score == 0
    assert plan.profile.cutoff_format_score == 710


def test_without_upgrades_the_profile_never_replaces_a_file() -> None:
    plan = build_manager_plan(
        ServiceKind.RADARR, rules(upgrades=False), options(ServiceKind.RADARR), LANGUAGES
    )

    assert plan.profile.upgrade_allowed is False
    assert plan.profile.cutoff_format_score == 0


def test_without_any_audio_language_nothing_is_demanded() -> None:
    plan = build_manager_plan(
        ServiceKind.SONARR,
        rules(audio_languages=[], audio_original=False),
        options(ServiceKind.SONARR),
        LANGUAGES,
    )

    assert [entry.name for entry in plan.formats] == [
        "Filmarr: Auflösung 1080p",
        "Filmarr: Folge zu groß",
        "Filmarr: Staffel zu groß",
    ]
    assert plan.profile.min_format_score == 0
    assert plan.profile.cutoff_format_score == 10


def test_the_original_language_alone_is_a_wanted_language_too() -> None:
    plan = build_manager_plan(
        ServiceKind.RADARR,
        rules(audio_languages=[], audio_original=True),
        options(ServiceKind.RADARR),
        LANGUAGES,
    )

    assert next(entry.name for entry in plan.formats) == "Filmarr: Audio Original"
    assert plan.profile.min_format_score == plan.profile.format_scores["Filmarr: Audio Original"]


# ------------------------------------------------------------------------------- size


def test_radarr_refuses_a_film_above_the_limit_by_a_format_with_a_very_low_score() -> None:
    plan = build_manager_plan(
        ServiceKind.RADARR, rules(max_movie_gb=12.5), options(ServiceKind.RADARR), LANGUAGES
    )

    size = next(entry for entry in plan.formats if entry.name == "Filmarr: Film zu groß")
    (condition,) = size.conditions
    assert condition.kind is FormatKind.SIZE
    assert condition.name == "Mehr als 12.5 GB"
    assert condition.fields == {"min": 12.5, "max": NO_LIMIT_GB}
    assert condition.required
    assert plan.profile.format_scores[size.name] == TOO_BIG
    # Nothing a release can earn elsewhere brings it back over the minimum.
    earned = sum(score for name, score in plan.profile.format_scores.items() if score > 0)
    assert TOO_BIG + earned < plan.profile.min_format_score


def test_sonarr_has_a_limit_for_one_episode_and_one_for_a_season_pack() -> None:
    plan = build_manager_plan(
        ServiceKind.SONARR,
        rules(max_episode_gb=3, max_season_gb=40),
        options(ServiceKind.SONARR),
        LANGUAGES,
    )

    by_name = {entry.name: entry for entry in plan.formats}
    episode = by_name["Filmarr: Folge zu groß"]
    season = by_name["Filmarr: Staffel zu groß"]
    assert "Filmarr: Film zu groß" not in by_name
    assert [(c.kind, c.fields) for c in episode.conditions] == [
        (FormatKind.SIZE, {"min": 3, "max": NO_LIMIT_GB}),
        (FormatKind.RELEASE_TYPE, {"value": 1}),
    ]
    assert [(c.kind, c.fields) for c in season.conditions] == [
        (FormatKind.SIZE, {"min": 40, "max": NO_LIMIT_GB}),
        (FormatKind.RELEASE_TYPE, {"value": 3}),
    ]
    assert all(c.required for entry in (episode, season) for c in entry.conditions)
    assert plan.profile.format_scores[episode.name] == TOO_BIG
    assert plan.profile.format_scores[season.name] == TOO_BIG


def test_a_limit_of_zero_means_no_format_for_it() -> None:
    radarr = build_manager_plan(
        ServiceKind.RADARR, rules(max_movie_gb=0), options(ServiceKind.RADARR), LANGUAGES
    )
    sonarr = build_manager_plan(
        ServiceKind.SONARR,
        rules(max_episode_gb=0),
        options(ServiceKind.SONARR),
        LANGUAGES,
    )

    assert not any("zu groß" in entry.name for entry in radarr.formats)
    assert [entry.name for entry in sonarr.formats if "zu groß" in entry.name] == [
        "Filmarr: Staffel zu groß"
    ]


# ---------------------------------------------------------------------------- subtitles


def test_bazarr_gets_the_wanted_languages_in_order() -> None:
    draft = build_subtitle_draft(rules(subtitle_languages=["en", "de", "fr"]))

    assert draft is not None
    assert draft.name == "Filmarr"
    assert [(entry.code, entry.audio_exclude) for entry in draft.entries] == [
        ("en", True),
        ("de", True),
        ("fr", True),
    ]


def test_a_subtitle_in_the_language_of_the_audio_can_be_wanted_too() -> None:
    draft = build_subtitle_draft(rules(subtitle_skip_if_audio=False))

    assert draft is not None
    assert [entry.audio_exclude for entry in draft.entries] == [False, False]


def test_no_subtitle_language_means_bazarr_is_left_alone() -> None:
    assert build_subtitle_draft(rules(subtitle_languages=[])) is None
