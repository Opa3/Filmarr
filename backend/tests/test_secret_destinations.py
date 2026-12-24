"""A stored secret stays with the server it was entered for (``core/settings/destinations.py``)."""

from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.crypto import SecretCipher
from filmarr.core.settings import InvalidSettingError, SettingsStore
from filmarr.core.settings.destinations import same_server
from filmarr.core.settings.sections import section_classes

SECRET = "stored-secret-0123456789"


@pytest.fixture
async def store(session_factory: async_sessionmaker[AsyncSession]) -> SettingsStore:
    settings = SettingsStore(session_factory, SecretCipher(Fernet.generate_key()))
    await settings.load()
    return settings


@pytest.mark.parametrize(
    ("before", "after", "same"),
    [
        ("http://prowlarr:9696", "http://prowlarr:9696/prowlarr", True),
        ("https://abs.example.com", "https://ABS.example.com:443", True),
        ("http://abs.example.com", "https://abs.example.com", False),
        ("http://prowlarr:9696", "http://prowlarr:9697", False),
        ("http://prowlarr:9696", "http://prowlarr:9696@other.example.com", False),
        ("", "http://prowlarr:9696", False),
        ("mail.example.com", "mail.example.org", False),
        (587, 587, True),
        (587, 25, False),
    ],
)
def test_which_addresses_are_the_same_server(before: object, after: object, same: bool) -> None:
    assert same_server(before, after) is same


FIRST: dict[str, Any] = {"host": "mail.example.com", "port": 587, "security": "starttls"}
OTHER: dict[str, Any] = {"host": "mail.example.org", "port": 25, "security": "none"}
MOVES = [
    (section.section, secret, field)
    for section in section_classes().values()
    for secret, fields in section.secret_destinations.items()
    for field in fields
]


@pytest.mark.parametrize(("section", "secret", "field"), MOVES)
async def test_every_secret_has_to_be_entered_again_for_another_server(
    store: SettingsStore, section: str, secret: str, field: str
) -> None:
    fields = section_classes()[section].secret_destinations[secret]
    address = {name: FIRST.get(name, "http://first.example.com:8080") for name in fields}
    await store.update(section, {**address, secret: SECRET})
    changes = {field: OTHER.get(field, "http://second.example.com:8080")}

    with pytest.raises(InvalidSettingError) as tested:
        store.preview(section, changes)
    with pytest.raises(InvalidSettingError) as saved:
        await store.update(section, changes)
    for refused in (tested.value, saved.value):
        assert set(refused.errors) == {secret}
        assert SECRET not in str(refused)

    # With the secret for the new server, without any, or without a server it goes through.
    assert store.preview(section, {**changes, secret: "another"}).public_dump()[f"{secret}_set"]
    assert not store.preview(section, {**changes, secret: None}).public_dump()[f"{secret}_set"]
    if fields[0] == field:
        assert store.preview(section, {field: ""}).public_dump()[f"{secret}_set"]


async def test_the_way_over_an_empty_address_is_closed_too(store: SettingsStore) -> None:
    await store.update("audioarr", {"url": "http://audioarr:8585", "api_key": SECRET})
    await store.update("audioarr", {"url": ""})

    with pytest.raises(InvalidSettingError):
        await store.update("audioarr", {"url": "http://other.example.com"})


def test_a_new_secret_says_where_it_goes() -> None:
    """Secrets of sections with an address, that are not in ``secret_destinations``: they never
    leave Filmarr, or their server is fixed."""
    undeclared = {
        f"{name}.{secret}"
        for name, section in section_classes().items()
        if any(
            field.endswith(("url", "host")) and field not in ("public_url", "link_url")
            for field in section.model_fields
        )
        for secret in section.secret_fields() - set(section.secret_destinations)
    }
    fixed_providers = {
        f"ai.{name}_api_key"
        for name in (
            "anthropic",
            "deepseek",
            "gemini",
            "groq",
            "mistral",
            "moonshot",
            "ollama_cloud",
            "openai",
            "openrouter",
            "qwen",
            "xai",
            "zai",
        )
    }
    assert undeclared == fixed_providers | {
        "hermes_reports.webhook_secret",  # signs the messages, is never sent itself
        "webhook.url",  # the address itself
    }


async def test_the_api_key_does_not_switch_sharing_on(
    client: httpx.AsyncClient, signed_in: httpx.AsyncClient
) -> None:
    """With ``share_settings`` on, the key reads every secret in plain text."""
    path, on = "/api/v1/settings/audioarr", {"share_settings": True}

    assert (await client.patch(path, json=on)).status_code == 403
    assert (await signed_in.patch(path, json=on)).json()["share_settings"] is True
    # Nothing changes, and switching it off is fine.
    assert (await client.patch(path, json=on)).status_code == 200
    assert (await client.patch(path, json={"share_settings": False})).status_code == 200


async def test_the_api_key_still_connects(client: httpx.AsyncClient) -> None:
    entered = {"url": "http://audioarr:8585", "api_key": SECRET}
    assert (await client.patch("/api/v1/settings/audioarr", json=entered)).status_code == 200
    assert (await client.post("/api/v1/companions/audioarr/test", json={})).status_code == 200
    updates = await client.patch("/api/v1/settings/updates", json={"enabled": True})
    assert updates.status_code == 200

    moved = {"url": "http://other.example.com"}
    for refused in (
        await client.patch("/api/v1/settings/audioarr", json=moved),
        await client.post("/api/v1/companions/audioarr/test", json=moved),
    ):
        assert refused.status_code == 422
        assert [error["loc"] for error in refused.json()["detail"]] == [["body", "api_key"]]
