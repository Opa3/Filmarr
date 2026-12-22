"""Bazarr's language profiles and their assignment: what Filmarr's quality rules write.

``FakeSettings`` keeps the profiles, languages and defaults the way Bazarr 1.6.2 does: the
settings form carries *all* profiles as one JSON list (a profile that is missing from it is
deleted), ``languages-enabled`` switches languages on, and a flag in the form has to be the word
``true`` (HTTP 406 for ``True``), which the real one showed.
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import ConnectionConfig, IntegrationResponseError, ServiceKind
from filmarr.integrations.subtitles.base import LanguageProfileDraft, ProfileEntry, SavedProfile
from filmarr.integrations.subtitles.bazarr import Bazarr

FIXTURES = Path(__file__).parent / "fixtures"
API_KEY = "bazarr-api-key-0123456789"


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def config() -> ConnectionConfig:
    return ConnectionConfig(
        id=5,
        kind=ServiceKind.BAZARR,
        name="Bazarr",
        base_url="http://bazarr:6767",
        api_key=SecretStr(API_KEY),
    )


class FakeSettings:
    def __init__(self) -> None:
        self.profiles: list[dict[str, Any]] = fixture("system_languages_profiles")
        self.languages: list[dict[str, Any]] = fixture("system_languages")
        self.general: dict[str, Any] = {
            "movie_default_enabled": False,
            "movie_default_profile": "",
            "serie_default_enabled": False,
            "serie_default_profile": "",
        }
        self.settings_forms: list[dict[str, list[str]]] = []
        self.assignments: list[tuple[str, dict[str, list[str]]]] = []
        self.reads: list[tuple[str, dict[str, str]]] = []
        self.refuse_settings: str | None = None
        self.read_timeouts: dict[str, float | None] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == API_KEY
        self.read_timeouts[f"{request.method} {request.url.path.removeprefix('/api/')}"] = (
            request.extensions["timeout"]["read"]
        )
        path = request.url.path.removeprefix("/api/")
        if request.method == "GET":
            query = {
                key: values[-1] for key, values in parse_qs(request.url.query.decode()).items()
            }
            self.reads.append((path, query))
            return self.read(path)
        assert request.headers["content-type"] == "application/x-www-form-urlencoded"
        form = parse_qs(request.content.decode())
        if path == "system/settings":
            return self.change_settings(form)
        assert path in {"movies", "series"}
        self.assignments.append((path, form))
        return httpx.Response(204)

    def read(self, path: str) -> httpx.Response:
        if path == "system/languages":
            return httpx.Response(200, json=self.languages)
        if path == "system/languages/profiles":
            return httpx.Response(200, json=self.profiles)
        if path == "system/settings":
            return httpx.Response(200, json={"general": self.general})
        if path in {"movies", "series"}:
            listing = fixture(path)
            return httpx.Response(200, json=listing)
        raise AssertionError(f"unexpected read of {path}")

    def change_settings(self, form: dict[str, list[str]]) -> httpx.Response:
        if self.refuse_settings:
            return httpx.Response(406, json={"message": self.refuse_settings})
        self.settings_forms.append(form)
        for key, values in form.items():
            if key == "languages-profiles":
                self.profiles = json.loads(values[-1])
            elif key == "languages-enabled":
                for language in self.languages:
                    language["enabled"] = language["code2"] in values
            elif key.startswith("settings-general-"):
                name = key.removeprefix("settings-general-")
                if name.endswith("_enabled"):
                    if values[-1] not in {"true", "false"}:
                        return httpx.Response(406, json={"message": "must is_type_of bool"})
                    self.general[name] = values[-1] == "true"
                else:
                    self.general[name] = values[-1]
        return httpx.Response(204)

    def profile(self, name: str) -> dict[str, Any]:
        return next(entry for entry in self.profiles if entry["name"] == name)

    def scan(self) -> None:
        """What Bazarr does with every profile when it looks for missing subtitles: it reads
        these keys of every item with a plain subscript (a missing one is a ``KeyError``)."""
        for profile in self.profiles:
            for item in profile["items"]:
                for key in ("language", "audio_exclude", "audio_only_include", "hi", "forced"):
                    item[key]


@pytest.fixture
def fake() -> FakeSettings:
    return FakeSettings()


@pytest.fixture
async def bazarr(fake: FakeSettings) -> AsyncIterator[Bazarr]:
    async with Bazarr(config(), transport=httpx.MockTransport(fake)) as adapter:
        yield adapter


def draft(*entries: tuple[str, bool], name: str = "Filmarr") -> LanguageProfileDraft:
    return LanguageProfileDraft(
        name=name,
        entries=tuple(ProfileEntry(code=code, audio_exclude=skip) for code, skip in entries),
    )


# ------------------------------------------------------------------------------ profiles


async def test_a_new_profile_gets_the_next_number_and_the_others_stay_as_they_are(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    before = json.loads(json.dumps(fake.profiles))

    saved = await bazarr.save_language_profile(draft(("de", True), ("en", False)))

    assert saved == SavedProfile(id=4, created=True, changed=True)
    assert fake.profiles[:3] == before
    assert fake.profile("Filmarr") == {
        "profileId": 4,
        "name": "Filmarr",
        "cutoff": None,
        "items": [
            {
                "id": 1,
                "language": "de",
                "audio_exclude": "True",
                "audio_only_include": "False",
                "hi": "False",
                "forced": "False",
            },
            {
                "id": 2,
                "language": "en",
                "audio_exclude": "False",
                "audio_only_include": "False",
                "hi": "False",
                "forced": "False",
            },
        ],
        "mustContain": [],
        "mustNotContain": [],
        "originalFormat": False,
        "tag": None,
    }
    # German and English are on already: no language is switched on or off.
    assert [set(form) for form in fake.settings_forms] == [{"languages-profiles"}]


async def test_the_same_profile_again_sends_nothing(bazarr: Bazarr, fake: FakeSettings) -> None:
    await bazarr.save_language_profile(draft(("de", True), ("en", False)))
    fake.settings_forms.clear()

    saved = await bazarr.save_language_profile(draft(("de", True), ("en", False)))

    assert saved == SavedProfile(id=4, created=False, changed=False)
    assert fake.settings_forms == []


async def test_a_changed_profile_is_written_and_keeps_its_number(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    await bazarr.save_language_profile(draft(("de", True), ("en", False)))

    saved = await bazarr.save_language_profile(draft(("en", False)))

    assert saved == SavedProfile(id=4, created=False, changed=True)
    assert [item["language"] for item in fake.profile("Filmarr")["items"]] == ["en"]
    assert len(fake.profiles) == 4


async def test_a_cutoff_somebody_added_by_hand_is_taken_away(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    await bazarr.save_language_profile(draft(("de", True), ("en", False)))
    fake.profile("Filmarr")["cutoff"] = 2

    saved = await bazarr.save_language_profile(draft(("de", True), ("en", False)))

    assert saved.changed
    assert fake.profile("Filmarr")["cutoff"] is None


async def test_a_condition_somebody_added_by_hand_is_noticed(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    await bazarr.save_language_profile(draft(("de", True), ("en", False)))
    fake.profile("Filmarr")["items"][1]["audio_only_include"] = "True"

    saved = await bazarr.save_language_profile(draft(("de", True), ("en", False)))

    assert saved.changed
    assert fake.profile("Filmarr")["items"][1]["audio_only_include"] == "False"


async def test_what_is_written_survives_the_scan_for_missing_subtitles(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    await bazarr.save_language_profile(draft(("de", True), ("en", False)))

    fake.scan()


async def test_a_profile_without_the_key_bazarr_needs_is_rewritten(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    await bazarr.save_language_profile(draft(("de", True), ("en", False)))
    for item in fake.profile("Filmarr")["items"]:
        del item["audio_only_include"]

    saved = await bazarr.save_language_profile(draft(("de", True), ("en", False)))

    assert saved.changed
    fake.scan()


async def test_a_language_that_is_switched_off_is_switched_on_and_the_others_stay_on(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    saved = await bazarr.save_language_profile(draft(("de", True), ("fr", False)))

    assert saved.created
    assert fake.settings_forms[-1]["languages-enabled"] == ["de", "en", "fr"]
    assert {language["code2"] for language in fake.languages if language["enabled"]} == {
        "de",
        "en",
        "fr",
    }


async def test_a_language_bazarr_does_not_know_is_refused_before_anything_is_sent(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    with pytest.raises(IntegrationResponseError, match=r"Bazarr: does not know the language xx"):
        await bazarr.save_language_profile(draft(("de", True), ("xx", False)))

    assert fake.settings_forms == []


async def test_bazarr_refusing_the_settings_is_an_error_with_its_words(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    fake.refuse_settings = "Input payload validation failed"

    with pytest.raises(IntegrationResponseError, match=r"Input payload validation failed"):
        await bazarr.save_language_profile(draft(("de", True)))


async def test_bazarr_is_given_time_to_write_the_profiles(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    """Bazarr checks every title again within the request, which takes minutes for a big
    library."""
    await bazarr.save_language_profile(draft(("de", True)))
    await bazarr.assign_movie_profile([12], 4)
    await bazarr.movie_profiles()

    assert fake.read_timeouts["POST system/settings"] == 180.0
    assert fake.read_timeouts["POST movies"] == 180.0
    assert fake.read_timeouts["GET movies"] == 180.0


# --------------------------------------------------------------------- default profile


async def test_the_profile_becomes_the_default_for_new_films_and_series(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    assert await bazarr.set_default_language_profile(4) is True

    assert fake.settings_forms == [
        {
            "settings-general-movie_default_enabled": ["true"],
            "settings-general-movie_default_profile": ["4"],
            "settings-general-serie_default_enabled": ["true"],
            "settings-general-serie_default_profile": ["4"],
        }
    ]
    assert fake.general == {
        "movie_default_enabled": True,
        "movie_default_profile": "4",
        "serie_default_enabled": True,
        "serie_default_profile": "4",
    }


async def test_a_default_that_is_set_already_is_left_alone(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    await bazarr.set_default_language_profile(4)
    fake.settings_forms.clear()

    assert await bazarr.set_default_language_profile(4) is False
    assert fake.settings_forms == []


async def test_only_the_default_that_differs_is_written(bazarr: Bazarr, fake: FakeSettings) -> None:
    fake.general["movie_default_enabled"] = True
    fake.general["movie_default_profile"] = 4  # Bazarr stores the number as it was saved
    fake.general["serie_default_enabled"] = True
    fake.general["serie_default_profile"] = "1"

    assert await bazarr.set_default_language_profile(4) is True

    assert fake.settings_forms == [
        {
            "settings-general-serie_default_enabled": ["true"],
            "settings-general-serie_default_profile": ["4"],
        }
    ]


# ------------------------------------------------------------- what titles are on now


async def test_the_profile_of_every_title_is_listed_in_one_read(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    assert await bazarr.movie_profiles() == {12: 1, 27: 1, 41: 2, 55: None}
    assert await bazarr.series_profiles() == {8: 1, 3: 1}

    assert fake.reads == [
        ("movies", {"start": "0", "length": "-1"}),
        ("series", {"start": "0", "length": "-1"}),
    ]


async def test_films_and_series_are_assigned_a_profile_in_one_order_each(
    bazarr: Bazarr, fake: FakeSettings
) -> None:
    await bazarr.assign_movie_profile([12, 27], 4)
    await bazarr.assign_series_profile([8], 4)

    assert fake.assignments == [
        ("movies", {"radarrid": ["12", "27"], "profileid": ["4", "4"]}),
        ("series", {"seriesid": ["8"], "profileid": ["4"]}),
    ]


async def test_assigning_a_profile_to_no_title_is_a_mistake(bazarr: Bazarr) -> None:
    with pytest.raises(ValueError, match="at least one film"):
        await bazarr.assign_movie_profile([], 4)
    with pytest.raises(ValueError, match="at least one series"):
        await bazarr.assign_series_profile([], 4)
