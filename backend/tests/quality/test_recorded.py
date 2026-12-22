"""What Filmarr would write, against what Radarr 7.0.3 and Sonarr 4.0.20 really hold.

``customformat_filmarr.json`` and ``qualityprofile_filmarr.json`` (in
``tests/integrations/managers/fixtures``) are the answers of the two services after Filmarr
wrote the rules with their defaults into them (the profile list is cut down to ``Any`` and
``Filmarr``). The services store a profile and a format in their own way (group numbers,
members in a group in another order, numbers as ``15.0``), so a sync that sees these answers
has to find nothing to write: that is how the sync stays quiet every six hours. The same
comparison is made with the plan the code builds today, so a change of the plan that is not
matched by a new recording fails here.
"""

import pytest

from filmarr.core.quality.plan import build_manager_plan
from filmarr.core.settings.sections.quality import QualitySettings
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.managers import radarr as radarr_module
from filmarr.integrations.managers import sonarr as sonarr_module
from tests.integrations.managers.support import FakeArr, connection, fixture

KINDS = [ServiceKind.RADARR, ServiceKind.SONARR]


def recorded(kind: ServiceKind) -> FakeArr:
    api = FakeArr(kind)
    api.serve("GET", "/customformat", "customformat_filmarr")
    api.serve("GET", "/qualityprofile", "qualityprofile_filmarr")
    api.serve("GET", "/qualityprofile/schema", "qualityprofile_schema")
    api.serve("GET", "/language", "language")
    return api


def service(kind: ServiceKind, api: FakeArr) -> radarr_module.Radarr | sonarr_module.Sonarr:
    config = connection(kind)
    if kind is ServiceKind.RADARR:
        return radarr_module.build(config, transport=api.transport)
    return sonarr_module.build(config, transport=api.transport)


def default_plan_inputs() -> QualitySettings:
    return QualitySettings.model_validate({"enabled": True})


@pytest.mark.parametrize("kind", KINDS)
async def test_the_recorded_formats_and_profile_need_no_write(kind: ServiceKind) -> None:
    api = recorded(kind)
    async with service(kind, api) as adapter:
        plan = build_manager_plan(
            kind,
            default_plan_inputs(),
            await adapter.quality_options(),
            await adapter.languages(),
        )
        formats = [await adapter.save_custom_format(draft) for draft in plan.formats]
        profile = await adapter.save_quality_profile(plan.profile)

    assert [(saved.created, saved.changed) for saved in formats] == [(False, False)] * len(formats)
    assert (profile.created, profile.changed) == (False, False)
    assert {request.method for request in api.requests} == {"GET"}


@pytest.mark.parametrize("kind", KINDS)
async def test_the_services_keep_the_qualities_above_the_maximum_unchecked_on_top(
    kind: ServiceKind,
) -> None:
    api = recorded(kind)
    async with service(kind, api) as adapter:
        plan = build_manager_plan(
            kind,
            default_plan_inputs(),
            await adapter.quality_options(),
            await adapter.languages(),
        )
    (ours,) = [
        entry for entry in fixture(kind, "qualityprofile_filmarr") if entry["name"] == "Filmarr"
    ]

    items = ours["items"]
    above = plan.profile.above_quality_ids
    assert [item["allowed"] for item in items[-len(above) :]] == [False] * len(above)
    assert [item["quality"]["id"] for item in items[-len(above) :]] == list(above)
    assert [item["allowed"] for item in items[: -len(above)]].count(True) == 1
    assert items[-len(above) - 1]["allowed"] is True
