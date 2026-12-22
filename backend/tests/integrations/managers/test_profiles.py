"""Quality profiles and custom formats of Radarr and Sonarr (FP-21.4).

The schemas in ``fixtures/<service>/qualityprofile_schema.json`` were recorded from Radarr
7.0.3 and Sonarr 4.0.20. The writing was tried against both of them; here ``FakeArr`` plays
their answers.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from filmarr.integrations.base import IntegrationResponseError, ServiceKind
from filmarr.integrations.managers import radarr as radarr_module
from filmarr.integrations.managers import sonarr as sonarr_module
from filmarr.integrations.managers.base import (
    CustomFormatDraft,
    FormatCondition,
    FormatKind,
    ProfileDraft,
    QualityStep,
)
from filmarr.integrations.managers.profiles import GROUP_ID_BASE, canonical_profile
from filmarr.integrations.managers.radarr import Radarr
from filmarr.integrations.managers.sonarr import Sonarr
from tests.integrations.managers.support import FakeArr, connection, fixture


@pytest.fixture
def radarr_api() -> FakeArr:
    api = FakeArr(ServiceKind.RADARR)
    api.serve("GET", "/qualityprofile/schema", "qualityprofile_schema")
    api.serve("GET", "/language", "language")
    return api


@pytest.fixture
async def radarr(radarr_api: FakeArr) -> AsyncIterator[Radarr]:
    config = connection(ServiceKind.RADARR)
    async with radarr_module.build(config, transport=radarr_api.transport) as adapter:
        yield adapter


@pytest.fixture
def sonarr_api() -> FakeArr:
    api = FakeArr(ServiceKind.SONARR)
    api.serve("GET", "/qualityprofile/schema", "qualityprofile_schema")
    return api


@pytest.fixture
async def sonarr(sonarr_api: FakeArr) -> AsyncIterator[Sonarr]:
    config = connection(ServiceKind.SONARR)
    async with sonarr_module.build(config, transport=sonarr_api.transport) as adapter:
        yield adapter


class Store:
    """The custom formats and profiles of one instance: ``GET`` lists them, ``POST`` adds one
    with the next number, ``PUT`` replaces."""

    def __init__(self, api: FakeArr, name: str) -> None:
        self.entries: dict[int, dict[str, Any]] = {}
        self.writes: list[tuple[str, dict[str, Any]]] = []
        self._path = name
        api.on(
            "GET", f"/{name}", lambda request: httpx.Response(200, json=list(self.entries.values()))
        )
        api.on("POST", f"/{name}", self._post)
        self._api = api

    def _post(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        number = max(self.entries, default=0) + 1
        self.entries[number] = {**body, "id": number}
        self.writes.append(("POST", body))
        return httpx.Response(201, json=self.entries[number])

    def allow_put(self, number: int) -> None:
        def put(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.entries[number] = body
            self.writes.append(("PUT", body))
            return httpx.Response(202, json=body)

        self._api.on("PUT", f"/{self._path}/{number}", put)


def too_big(limit: float = 15) -> CustomFormatDraft:
    return CustomFormatDraft(
        name="Filmarr: Film zu groß",
        conditions=(
            FormatCondition(
                kind=FormatKind.SIZE,
                name=f"Mehr als {limit} GB",
                fields={"min": limit, "max": 100000},
                required=True,
            ),
        ),
    )


def german() -> CustomFormatDraft:
    return CustomFormatDraft(
        name="Filmarr: Audio de",
        conditions=(
            FormatCondition(
                kind=FormatKind.LANGUAGE,
                name="German",
                fields={"value": 4, "exceptLanguage": False},
                required=True,
            ),
        ),
    )


# ------------------------------------------------------------------------------ reading


async def test_qualities_come_from_the_schema_of_each_service(
    radarr: Radarr, sonarr: Sonarr
) -> None:
    films = {option.id: option for option in await radarr.quality_options()}
    series = {option.id: option for option in await sonarr.quality_options()}

    assert films[7].name == "Bluray-1080p"
    assert (films[7].source, films[7].resolution, films[7].modifier) == ("bluray", 1080, None)
    assert films[30].modifier == "remux"
    # Radarr gives the DVD no lines at all, Sonarr 480.
    assert (films[2].name, films[2].resolution, films[2].source) == ("DVD", 0, "dvd")
    assert series[2].resolution == 480
    assert series[20].name == "Bluray-1080p Remux"
    # The qualities inside the groups of the schema are listed too.
    assert 3 in films and 15 in films


async def test_languages_are_read_with_any_and_original(radarr: Radarr) -> None:
    names = {language.name: language.id for language in await radarr.languages()}

    assert names["German"] == 4
    assert names["Original"] == -2
    assert names["Any"] == -1


# --------------------------------------------------------------------------- the formats


async def test_a_custom_format_is_created_then_left_alone(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    formats = Store(radarr_api, "customformat")

    first = await radarr.save_custom_format(german())
    again = await radarr.save_custom_format(german())

    assert (first.created, first.changed) == (True, True)
    assert (again.id, again.created, again.changed) == (first.id, False, False)
    assert [method for method, _ in formats.writes] == ["POST"]
    sent = formats.writes[0][1]
    assert sent["name"] == "Filmarr: Audio de"
    assert sent["includeCustomFormatWhenRenaming"] is False
    assert sent["specifications"] == [
        {
            "name": "German",
            "implementation": "LanguageSpecification",
            "negate": False,
            "required": True,
            "fields": [
                {"name": "value", "value": 4},
                {"name": "exceptLanguage", "value": False},
            ],
        }
    ]


async def test_a_changed_limit_changes_the_format_it_does_not_add_one(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    formats = Store(radarr_api, "customformat")
    first = await radarr.save_custom_format(too_big(15))
    formats.allow_put(first.id)
    # The service hands numbers back as it likes: 15 as 15.0 is the same limit.
    formats.entries[first.id]["specifications"][0]["fields"][0]["value"] = 15.0
    same = await radarr.save_custom_format(too_big(15))

    changed = await radarr.save_custom_format(too_big(10))

    assert same.changed is False
    assert (changed.id, changed.created, changed.changed) == (first.id, False, True)
    assert formats.writes[-1][0] == "PUT"
    fields = formats.writes[-1][1]["specifications"][0]["fields"]
    assert fields == [{"name": "min", "value": 10}, {"name": "max", "value": 100000}]


async def test_a_custom_format_is_deleted_by_its_number(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    radarr_api.on("DELETE", "/customformat/3", status=200)

    await radarr.delete_custom_format(3)

    assert radarr_api.last.method == "DELETE"
    assert radarr_api.last.url.path.endswith("/customformat/3")


# --------------------------------------------------------------------------- the profile


def draft(**changes: Any) -> ProfileDraft:
    base: dict[str, Any] = {
        "name": "Filmarr",
        "upgrade_allowed": True,
        "steps": (
            QualityStep(name="720p", quality_ids=(4, 5, 14, 6)),
            QualityStep(name="1080p", quality_ids=(9, 3, 15, 7, 30)),
        ),
        "cutoff": "1080p",
        "min_format_score": 100,
        "cutoff_format_score": 300,
        "format_scores": {"Filmarr: Audio de": 200, "Filmarr: Film zu groß": -100000},
    }
    return ProfileDraft(**{**base, **changes})


async def seeded(api: FakeArr, adapter: Radarr | Sonarr) -> Store:
    formats = Store(api, "customformat")
    await adapter.save_custom_format(german())
    await adapter.save_custom_format(too_big())
    return formats


async def test_a_profile_is_written_the_way_the_services_store_it(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")

    saved = await radarr.save_quality_profile(draft())

    assert (saved.created, saved.changed) == (True, True)
    sent = profiles.writes[0][1]
    assert sent["name"] == "Filmarr"
    assert sent["upgradeAllowed"] is True
    assert (sent["minFormatScore"], sent["cutoffFormatScore"]) == (100, 300)
    assert sent["language"] == {"id": -1, "name": "Any"}
    assert {item["name"]: item["score"] for item in sent["formatItems"]} == {
        "Filmarr: Audio de": 200,
        "Filmarr: Film zu groß": -100000,
    }
    allowed = [item for item in sent["items"] if item["allowed"]]
    # Worst first: what is not allowed is at the bottom, the steps follow in order.
    assert sent["items"][: -len(allowed)] == [i for i in sent["items"] if not i["allowed"]]
    assert [(item["id"], item["name"]) for item in allowed] == [
        (GROUP_ID_BASE, "720p"),
        (GROUP_ID_BASE + 1, "1080p"),
    ]
    assert [member["quality"]["name"] for member in allowed[1]["items"]] == [
        "HDTV-1080p",
        "WEBDL-1080p",
        "WEBRip-1080p",
        "Bluray-1080p",
        "Remux-1080p",
    ]
    assert all(member["allowed"] for member in allowed[1]["items"])
    assert sent["cutoff"] == GROUP_ID_BASE + 1


ABOVE = (16, 18, 17, 19, 31)
"""The 2160p qualities of Radarr, in the order of its schema."""


async def test_qualities_above_the_steps_are_written_unchecked_on_top(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")

    await radarr.save_quality_profile(draft(above_quality_ids=ABOVE))

    items = profiles.writes[0][1]["items"]
    # Worst first: not allowed and below, the steps, then what is not allowed and ranks above.
    assert [bool(item["allowed"]) for item in items] == (
        [False] * (len(items) - len(ABOVE) - 2) + [True, True] + [False] * len(ABOVE)
    )
    assert [item["quality"]["id"] for item in items[-len(ABOVE) :]] == list(ABOVE)
    assert not {item["quality"]["id"] for item in items[: -len(ABOVE) - 2]} & set(ABOVE)


async def test_a_profile_in_the_old_layout_is_rewritten_with_the_new_one(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")
    first = await radarr.save_quality_profile(draft())
    profiles.allow_put(first.id)

    again = await radarr.save_quality_profile(draft(above_quality_ids=ABOVE))
    unchanged = await radarr.save_quality_profile(draft(above_quality_ids=ABOVE))

    assert again.changed is True
    assert unchanged.changed is False
    assert [kind for kind, _ in profiles.writes] == ["POST", "PUT"]


def test_the_canonical_profile_knows_what_ranks_above_the_steps() -> None:
    def single(number: int, *, allowed: bool) -> dict[str, Any]:
        return {"quality": {"id": number, "name": str(number)}, "items": [], "allowed": allowed}

    below = {"items": [single(1, allowed=False), single(2, allowed=True)], "cutoff": 2}
    above = {
        "items": [single(1, allowed=False), single(2, allowed=True), single(3, allowed=False)],
        "cutoff": 2,
    }

    assert canonical_profile(below)["above"] == ()
    assert canonical_profile(above)["above"] == (3,)
    assert canonical_profile(below) != canonical_profile(above)


async def test_a_profile_that_is_there_is_not_sent_again(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")
    first = await radarr.save_quality_profile(draft())

    again = await radarr.save_quality_profile(draft())

    assert (again.id, again.created, again.changed) == (first.id, False, False)
    assert len(profiles.writes) == 1


async def test_a_profile_that_differs_is_put_back(radarr_api: FakeArr, radarr: Radarr) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")
    first = await radarr.save_quality_profile(draft())
    profiles.allow_put(first.id)

    changed = await radarr.save_quality_profile(draft(min_format_score=0))

    assert (changed.id, changed.created, changed.changed) == (first.id, False, True)
    assert profiles.writes[-1][0] == "PUT"
    assert profiles.writes[-1][1]["id"] == first.id
    assert profiles.writes[-1][1]["minFormatScore"] == 0


async def test_somebody_ticking_a_quality_in_the_service_is_noticed(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")
    first = await radarr.save_quality_profile(draft())
    profiles.allow_put(first.id)
    for item in profiles.entries[first.id]["items"]:
        if item.get("quality", {}).get("name") == "HDTV-2160p":
            item["allowed"] = True

    again = await radarr.save_quality_profile(draft())

    assert again.changed is True


async def test_sonarr_has_no_language_in_the_profile(sonarr_api: FakeArr, sonarr: Sonarr) -> None:
    formats = Store(sonarr_api, "customformat")
    await sonarr.save_custom_format(german())
    await sonarr.save_custom_format(too_big())
    assert len(formats.entries) == 2
    profiles = Store(sonarr_api, "qualityprofile")
    steps = (
        QualityStep(name="720p", quality_ids=(4, 5, 12, 6)),
        QualityStep(name="1080p", quality_ids=(9, 3, 15, 7, 20)),
    )

    await sonarr.save_quality_profile(draft(steps=steps))

    assert "language" not in profiles.writes[0][1]
    sent = profiles.writes[0][1]
    assert canonical_profile(sent)["cutoff"] == "1080p"


async def test_a_single_quality_is_a_plain_item_not_a_group(
    radarr_api: FakeArr, radarr: Radarr
) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")

    await radarr.save_quality_profile(
        draft(steps=(QualityStep(name="Bluray", quality_ids=(7,)),), cutoff="Bluray")
    )

    sent = profiles.writes[0][1]
    allowed = [item for item in sent["items"] if item["allowed"]]
    assert [item["quality"]["name"] for item in allowed] == ["Bluray-1080p"]
    assert sent["cutoff"] == 7


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"steps": (QualityStep(name="x", quality_ids=(999,)),), "cutoff": "x"}, "no quality 999"),
        (
            {
                "steps": (
                    QualityStep(name="a", quality_ids=(7, 9)),
                    QualityStep(name="b", quality_ids=(9, 3)),
                ),
                "cutoff": "a",
            },
            "two steps",
        ),
        ({"cutoff": "4k"}, "is no step"),
        ({"above_quality_ids": (999,)}, "no quality 999"),
        ({"above_quality_ids": (7,)}, "listed twice"),
        ({"above_quality_ids": (16, 16)}, "listed twice"),
        ({"format_scores": {"Filmarr: Gibt es nicht": 5}}, "no custom format"),
    ],
)
async def test_a_profile_the_service_cannot_hold_is_refused_before_sending(
    radarr_api: FakeArr, radarr: Radarr, changes: dict[str, Any], words: str
) -> None:
    await seeded(radarr_api, radarr)
    profiles = Store(radarr_api, "qualityprofile")

    with pytest.raises(IntegrationResponseError, match=words):
        await radarr.save_quality_profile(draft(**changes))

    assert profiles.writes == []


# ---------------------------------------------------------------------------- titles


async def test_films_and_series_move_to_a_profile_in_one_call(
    radarr_api: FakeArr, radarr: Radarr, sonarr_api: FakeArr, sonarr: Sonarr
) -> None:
    radarr_api.on("PUT", "/movie/editor", status=202)
    sonarr_api.on("PUT", "/series/editor", status=202)

    await radarr.set_quality_profile([3, 5], 9)
    await sonarr.set_quality_profile([7], 4)

    assert radarr_api.body() == {"movieIds": [3, 5], "qualityProfileId": 9}
    assert sonarr_api.body() == {"seriesIds": [7], "qualityProfileId": 4}
    with pytest.raises(ValueError, match="at least one"):
        await radarr.set_quality_profile([], 9)


def test_the_recorded_schemas_have_what_the_rules_rely_on() -> None:
    for kind in (ServiceKind.RADARR, ServiceKind.SONARR):
        schema = fixture(kind, "qualityprofile_schema")
        assert schema["items"], kind
        assert ("language" in schema) is (kind is ServiceKind.RADARR)
