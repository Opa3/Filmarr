"""The settings API of the web UI: read sections, change fields, refuse what does not fit.

How a new section arrives here without a change to a shared file: ``test_self_registration``.
"""

import httpx
import pytest
from fastapi import FastAPI

from filmarr.config import Settings
from filmarr.core.settings import SettingsStore
from filmarr.core.settings import sections as settings_sections
from filmarr.core.settings.sections.auth import OidcSettings
from filmarr.core.settings.sections.general import GeneralSettings
from tests.support import DropIn, running

HIDDEN_SECTIONS = ("auth", "oidc", "roles")
"""Hold the login. They are changed through ``/api/v1/auth`` only."""


def _store(app: FastAPI) -> SettingsStore:
    store: SettingsStore = app.state.settings_store
    return store


# ---------------------------------------------------------------------------------- read


async def test_a_fresh_installation_shows_the_defaults(client: httpx.AsyncClient) -> None:
    everything = await client.get("/api/v1/settings")
    general = await client.get("/api/v1/settings/general")

    assert everything.status_code == 200
    assert everything.json()["general"] == {"public_url": ""}
    assert general.json() == {"public_url": ""}


async def test_only_sections_that_say_so_are_shown(app: FastAPI, client: httpx.AsyncClient) -> None:
    store = _store(app)
    exposed = {name for name, section in store.section_classes.items() if section.exposed}

    shown = (await client.get("/api/v1/settings")).json()

    assert set(shown) == exposed
    assert not exposed & set(HIDDEN_SECTIONS)
    assert set(HIDDEN_SECTIONS) <= set(store.section_classes)


@pytest.mark.parametrize("section", [*HIDDEN_SECTIONS, "nope", "general.public_url"])
async def test_hidden_and_unknown_sections_do_not_exist_here(
    app: FastAPI, client: httpx.AsyncClient, section: str
) -> None:
    read = await client.get(f"/api/v1/settings/{section}")
    changed = await client.patch(f"/api/v1/settings/{section}", json={"enabled": True})

    assert read.status_code == 404
    assert changed.status_code == 404
    assert read.json() == {"detail": f"no settings section {section!r}"}
    # The login cannot be switched on or off through the general API.
    assert _store(app).get(OidcSettings).enabled is False


# -------------------------------------------------------------------------------- change


async def test_a_change_is_stored_and_returned_as_it_is_stored(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    changed = await client.patch(
        "/api/v1/settings/general", json={"public_url": "  https://filmarr.example.org/ "}
    )

    assert changed.status_code == 200
    # Tidied the same way for everyone who reads it: no blanks, no trailing slash.
    assert changed.json() == {"public_url": "https://filmarr.example.org"}
    assert (await client.get("/api/v1/settings/general")).json() == changed.json()
    assert _store(app).get(GeneralSettings).public_url == "https://filmarr.example.org"


async def test_a_change_survives_a_restart(settings: Settings) -> None:
    async with running(settings) as (_app, client):
        await client.patch(
            "/api/v1/settings/general", json={"public_url": "https://filmarr.example.org"}
        )

    async with running(settings) as (_app, client):
        general = (await client.get("/api/v1/settings/general")).json()

    assert general == {"public_url": "https://filmarr.example.org"}


async def test_fields_that_are_left_out_keep_their_value(client: httpx.AsyncClient) -> None:
    await client.patch(
        "/api/v1/settings/general", json={"public_url": "https://filmarr.example.org"}
    )

    untouched = await client.patch("/api/v1/settings/general", json={})

    assert untouched.status_code == 200
    assert untouched.json() == {"public_url": "https://filmarr.example.org"}


async def test_a_value_can_be_emptied_again(client: httpx.AsyncClient) -> None:
    await client.patch(
        "/api/v1/settings/general", json={"public_url": "https://filmarr.example.org"}
    )

    emptied = await client.patch("/api/v1/settings/general", json={"public_url": ""})

    assert emptied.json() == {"public_url": ""}


# -------------------------------------------------------------------------------- refuse


async def test_an_invalid_value_is_refused_per_field_without_echoing_it(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    refused = await client.patch(
        "/api/v1/settings/general", json={"public_url": "ftp://user:hunter2@files.example.org"}
    )

    assert refused.status_code == 422
    # The same shape as FastAPI's own 422, so the web UI shows both the same way.
    assert refused.json() == {
        "detail": [
            {
                "type": "value_error",
                "loc": ["body", "public_url"],
                "msg": "Value error, must start with http:// or https://",
            }
        ]
    }
    # A rejected value may be a credential pasted into the wrong field.
    assert "hunter2" not in refused.text
    assert _store(app).get(GeneralSettings).public_url == ""


async def test_a_value_of_the_wrong_kind_is_refused(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    refused = await client.patch("/api/v1/settings/general", json={"public_url": 8586})

    assert refused.status_code == 422
    (error,) = refused.json()["detail"]
    assert error["loc"] == ["body", "public_url"]
    assert "8586" not in refused.text
    assert _store(app).get(GeneralSettings).public_url == ""


async def test_an_unknown_field_is_refused_and_nothing_is_stored(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    refused = await client.patch(
        "/api/v1/settings/general",
        json={"public_url": "https://filmarr.example.org", "publik_url": "https://typo.test"},
    )

    assert refused.status_code == 422
    assert refused.json() == {
        "detail": [{"type": "value_error", "loc": ["body", "publik_url"], "msg": "unknown setting"}]
    }
    # All or nothing: the field that was fine is not stored either.
    assert _store(app).get(GeneralSettings).public_url == ""


@pytest.mark.parametrize("body", [["public_url"], "https://filmarr.example.org", None, 5])
async def test_the_changes_must_be_an_object(client: httpx.AsyncClient, body: object) -> None:
    refused = await client.patch("/api/v1/settings/general", json=body)

    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"] == ["body"]


SECTION_WITH_A_LIST = """
from typing import ClassVar

from pydantic import BaseModel, Field

from filmarr.core.settings.base import SettingsSection


class Rule(BaseModel):
    name: str = Field(min_length=1)
    weight: int = Field(ge=0, le=10)


class ProbeSettings(SettingsSection):
    section: ClassVar[str] = "probe"
    exposed: ClassVar[bool] = True

    rules: tuple[Rule, ...] = ()
    retries: int = Field(default=3, ge=0)
"""


async def test_an_error_inside_a_list_names_the_entry(settings: Settings, drop_in: DropIn) -> None:
    drop_in(settings_sections, "probe", SECTION_WITH_A_LIST)

    async with running(settings) as (_app, client):
        refused = await client.patch(
            "/api/v1/settings/probe",
            json={
                "rules": [{"name": "first", "weight": 3}, {"name": "second", "weight": 4711}],
                "retries": -1,
            },
        )
        stored = (await client.get("/api/v1/settings/probe")).json()

    assert refused.status_code == 422
    # A form can put each message next to its field: second entry of the list, field "weight".
    assert [error["loc"] for error in refused.json()["detail"]] == [
        ["body", "rules", 1, "weight"],
        ["body", "retries"],
    ]
    assert "4711" not in refused.text
    assert stored == {"rules": [], "retries": 3}
