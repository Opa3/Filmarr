import json
import logging
from pathlib import Path

import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.config import Settings
from filmarr.core.crypto import SecretCipher
from filmarr.core.roles import Role
from filmarr.core.settings import (
    InvalidSettingError,
    SettingsStore,
    UnknownSettingError,
    section_classes,
)
from filmarr.core.settings.sections.auth import (
    AuthSettings,
    OidcSettings,
    RoleMapping,
    RoleSource,
    RolesSettings,
)
from filmarr.core.settings.sections.general import GeneralSettings
from filmarr.db.models.settings import Setting
from filmarr.logging import redact

CLIENT_SECRET = "keycloak-0123456789abcdef"


@pytest.fixture
def cipher(tmp_path: Path) -> SecretCipher:
    return SecretCipher.load_or_create(tmp_path / "secret.key")


@pytest.fixture
async def store(
    session_factory: async_sessionmaker[AsyncSession], cipher: SecretCipher
) -> SettingsStore:
    settings_store = SettingsStore(session_factory, cipher)
    await settings_store.load()
    return settings_store


async def _raw_settings(session_factory: async_sessionmaker[AsyncSession]) -> dict[str, str]:
    async with session_factory() as session:
        rows = (await session.execute(text("SELECT key, value FROM settings"))).all()
    return {row[0]: row[1] for row in rows}


async def test_an_empty_database_gives_the_defaults(store: SettingsStore) -> None:
    assert store.get(GeneralSettings) == GeneralSettings()
    assert store.get(OidcSettings).provider_name == "Keycloak"
    assert store.get(OidcSettings).client_secret is None
    assert store.get(RolesSettings).mappings == ()
    assert store.sections() == {name: cls() for name, cls in section_classes().items()}


async def test_a_section_is_available_by_class_and_by_name(store: SettingsStore) -> None:
    assert store.section("oidc") is store.get(OidcSettings)
    assert {"general", "auth", "oidc", "roles"} <= set(store.section_classes)
    with pytest.raises(UnknownSettingError):
        store.section("nope")


async def test_settings_survive_a_restart(
    store: SettingsStore,
    session_factory: async_sessionmaker[AsyncSession],
    cipher: SecretCipher,
) -> None:
    await store.update(
        OidcSettings,
        {"issuer_url": "https://sso.test/realms/home/", "client_secret": CLIENT_SECRET},
    )
    await store.update(
        "roles", {"mappings": [{"source": "group", "value": "/filmarr-admins", "role": "admin"}]}
    )

    restarted = SettingsStore(session_factory, cipher)
    await restarted.load()

    oidc = restarted.get(OidcSettings)
    assert oidc.issuer_url == "https://sso.test/realms/home"
    assert oidc.client_secret is not None
    assert oidc.client_secret.get_secret_value() == CLIENT_SECRET
    assert restarted.get(RolesSettings).mappings == (
        RoleMapping(source=RoleSource.GROUP, value="filmarr-admins", role=Role.ADMIN),
    )
    assert restarted.sections() == store.sections()


async def test_update_returns_the_section_in_its_own_type(store: SettingsStore) -> None:
    by_class = await store.update(GeneralSettings, {"public_url": "https://filmarr.test/"})
    by_name = await store.update("general", {})

    assert by_class.public_url == "https://filmarr.test"
    assert by_name == by_class


async def test_secrets_are_stored_encrypted(
    store: SettingsStore, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await store.update(
        "oidc", {"issuer_url": "https://sso.test/realms/home", "client_secret": CLIENT_SECRET}
    )

    raw = await _raw_settings(session_factory)

    assert json.loads(raw["oidc.issuer_url"]) == "https://sso.test/realms/home"
    assert CLIENT_SECRET not in raw["oidc.client_secret"]
    assert CLIENT_SECRET not in json.dumps(raw)
    async with session_factory() as session:
        row = (
            await session.scalars(select(Setting).where(Setting.key == "oidc.client_secret"))
        ).one()
    assert row.is_secret


async def test_secrets_never_leave_through_the_public_view_or_repr(store: SettingsStore) -> None:
    section = await store.update(
        "oidc", {"issuer_url": "https://sso.test/realms/home", "client_secret": CLIENT_SECRET}
    )

    assert section.public_dump() == {
        "enabled": False,
        "issuer_url": "https://sso.test/realms/home",
        "client_id": "",
        "client_secret_set": True,
        "provider_name": "Keycloak",
        "username_claim": "preferred_username",
        "auto_redirect": False,
        "logout_at_provider": False,
    }
    assert CLIENT_SECRET not in repr(store.sections())
    assert CLIENT_SECRET not in str(section)
    assert CLIENT_SECRET not in section.model_dump_json()


def test_every_section_hides_all_its_secrets() -> None:
    # Guards new sections: whatever is typed as a secret must not show up in the public view.
    for name, section_class in section_classes().items():
        secrets = section_class.secret_fields()
        filled = section_class.model_validate(
            {field: SecretStr(f"secret-value-of-{field}") for field in secrets}
        )
        public = json.dumps(filled.public_dump())

        assert "secret-value-of" not in public, name
        for field in secrets:
            assert field not in filled.public_dump(), f"{name}.{field}"
            assert filled.public_dump()[f"{field}_set"] is True

    assert OidcSettings.secret_fields() == {"client_secret"}
    assert AuthSettings.secret_fields() == {"admin_password_hash", "api_key_hash", "session_key"}


async def test_saved_secrets_are_masked_in_logs(store: SettingsStore) -> None:
    await store.update("oidc", {"client_secret": "client-secret-9f8e7d6c5b4a"})

    assert redact("client_secret=client-secret-9f8e7d6c5b4a") == "client_secret=***"


async def test_loaded_secrets_are_masked_in_logs(
    session_factory: async_sessionmaker[AsyncSession], cipher: SecretCipher
) -> None:
    # Written behind the back of the logging module, as if by an earlier run of the program.
    async with session_factory() as session:
        session.add(
            Setting(
                key="oidc.client_secret",
                value=cipher.encrypt("client-secret-from-last-run"),
                is_secret=True,
            )
        )
        await session.commit()
    assert "client-secret-from-last-run" in redact("client-secret-from-last-run")

    await SettingsStore(session_factory, cipher).load()

    assert redact("secret=client-secret-from-last-run") == "secret=***"


async def test_fields_that_are_not_mentioned_keep_their_value(store: SettingsStore) -> None:
    await store.update(
        "oidc", {"issuer_url": "https://sso.test/realms/home", "client_secret": "pw-123456"}
    )

    section = await store.update("oidc", {"client_id": "filmarr"})

    assert section.public_dump()["issuer_url"] == "https://sso.test/realms/home"
    assert section.public_dump()["client_id"] == "filmarr"
    assert section.public_dump()["client_secret_set"] is True
    secret = store.get(OidcSettings).client_secret
    assert secret is not None
    assert secret.get_secret_value() == "pw-123456"


async def test_no_changes_change_nothing(
    store: SettingsStore,
    session_factory: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    before = store.get(GeneralSettings)

    with caplog.at_level(logging.INFO, logger="filmarr.core.settings.store"):
        after = await store.update(GeneralSettings, {})

    assert after is before
    assert await _raw_settings(session_factory) == {}
    # No "Settings changed" for a form that was saved untouched.
    assert caplog.text == ""


@pytest.mark.parametrize("empty", [None, "", "   "])
async def test_an_empty_value_removes_a_secret(
    store: SettingsStore,
    session_factory: async_sessionmaker[AsyncSession],
    empty: str | None,
) -> None:
    await store.update("oidc", {"client_secret": CLIENT_SECRET})

    section = await store.update("oidc", {"client_secret": empty})

    assert section.public_dump()["client_secret_set"] is False
    assert "oidc.client_secret" not in await _raw_settings(session_factory)


async def test_pasted_whitespace_around_a_token_is_dropped(store: SettingsStore) -> None:
    await store.update("oidc", {"client_secret": f"  {CLIENT_SECRET}\n"})

    secret = store.get(OidcSettings).client_secret
    assert secret is not None
    assert secret.get_secret_value() == CLIENT_SECRET


async def test_unknown_sections_and_fields_are_refused(store: SettingsStore) -> None:
    with pytest.raises(UnknownSettingError):
        await store.update("radarr", {"url": "http://radarr"})
    with pytest.raises(UnknownSettingError, match="clientsecret"):
        await store.update("oidc", {"clientsecret": CLIENT_SECRET})


async def test_invalid_values_are_refused_without_echoing_them(
    store: SettingsStore, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pasted = "sso.test/realms/home?token=should-not-be-echoed"

    with pytest.raises(InvalidSettingError) as caught:
        await store.update("oidc", {"issuer_url": pasted})

    assert list(caught.value.errors) == ["issuer_url"]
    assert "should-not-be-echoed" not in str(caught.value)
    assert caught.value.__cause__ is None
    # Nothing was saved, neither in memory nor in the database.
    assert store.get(OidcSettings).issuer_url == ""
    assert await _raw_settings(session_factory) == {}


async def test_secrets_of_a_lost_key_count_as_not_set(
    store: SettingsStore,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await store.update(
        "oidc", {"issuer_url": "https://sso.test/realms/home", "client_secret": CLIENT_SECRET}
    )
    restarted = SettingsStore(session_factory, SecretCipher.load_or_create(tmp_path / "new.key"))

    with caplog.at_level(logging.WARNING):
        await restarted.load()

    assert restarted.get(OidcSettings).issuer_url == "https://sso.test/realms/home"
    assert restarted.get(OidcSettings).client_secret is None
    assert "oidc.client_secret" in caplog.text


async def test_stored_values_that_no_longer_fit_fall_back_to_the_default(
    session_factory: async_sessionmaker[AsyncSession],
    cipher: SecretCipher,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with session_factory() as session:
        session.add_all(
            [
                Setting(key="general.public_url", value='"filmarr.test"'),
                Setting(key="oidc.provider_name", value='"Anmeldung daheim"'),
                Setting(key="oidc.issuer_url", value="{broken json"),
                Setting(key="oidc.removed_in_this_version", value="1"),
                Setting(key="retired_section.value", value="1"),
                # A secret must never be read from a row that is not marked as one.
                Setting(key="oidc.client_secret", value='"plaintext"', is_secret=False),
            ]
        )
        await session.commit()

    store = SettingsStore(session_factory, cipher)
    with caplog.at_level(logging.WARNING):
        await store.load()

    assert store.get(GeneralSettings).public_url == ""
    assert store.get(OidcSettings).provider_name == "Anmeldung daheim"
    assert store.get(OidcSettings).issuer_url == ""
    assert store.get(OidcSettings).client_secret is None
    assert "general.public_url" in caplog.text


async def test_sections_are_not_available_before_load(
    session_factory: async_sessionmaker[AsyncSession], cipher: SecretCipher
) -> None:
    with pytest.raises(RuntimeError):
        SettingsStore(session_factory, cipher).get(GeneralSettings)


async def test_the_application_loads_the_settings_at_start(
    app: FastAPI, settings: Settings
) -> None:
    store: SettingsStore = app.state.settings_store

    # The start creates the key for the session cookies, everything else keeps its default.
    assert store.get(AuthSettings).session_key is not None
    assert store.get(AuthSettings).model_copy(update={"session_key": None}) == AuthSettings()
    assert store.get(GeneralSettings) == GeneralSettings()
    assert store.get(OidcSettings) == OidcSettings()
    assert settings.secret_key_path.exists()
    assert settings.secret_key_path.parent == settings.config_dir


async def test_preview_merges_like_update_but_stores_nothing(
    store: SettingsStore, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await store.update(
        "oidc", {"issuer_url": "https://sso.test/realms/home", "client_secret": CLIENT_SECRET}
    )
    before = await _raw_settings(session_factory)

    preview = store.preview("oidc", {"issuer_url": "https://other.test/realms/home/"})

    assert isinstance(preview, OidcSettings)
    assert preview.issuer_url == "https://other.test/realms/home"
    assert preview.client_secret is not None
    assert preview.client_secret.get_secret_value() == CLIENT_SECRET
    assert (
        store.preview("oidc", {"client_secret": "  "}).public_dump()["client_secret_set"] is False
    )
    assert store.get(OidcSettings).issuer_url == "https://sso.test/realms/home"
    assert await _raw_settings(session_factory) == before


async def test_preview_refuses_like_update(store: SettingsStore) -> None:
    with pytest.raises(InvalidSettingError):
        store.preview("oidc", {"issuer_url": "sso.test"})
    with pytest.raises(UnknownSettingError):
        store.preview("oidc", {"nope": 1})
    with pytest.raises(UnknownSettingError):
        store.preview("nope", {})
