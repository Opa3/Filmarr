"""Seerr: the people in it, and the Radarr and Sonarr servers it sends requests to."""

from datetime import UTC, datetime

import pytest
from pydantic import SecretStr

from filmarr.integrations.base import IntegrationResponseError, ServiceKind
from filmarr.integrations.portal.base import api_key_fingerprint
from filmarr.logging import redact
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused

SERVER_KEYS = (
    "radarr-api-key-0123456789",
    "radarr4k-api-key-0123456789",
    "sonarr-api-key-0123456789",
)


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/user", fixture("user_list"), params={"take", "skip", "sort", "q"})
    fake.on("GET", "/user/7", fixture("user"))
    fake.on("GET", "/user/99", refused(404, "User not found."))
    fake.on("GET", "/settings/radarr", fixture("settings_radarr"))
    fake.on("GET", "/settings/sonarr", fixture("settings_sonarr"))
    return fake


# ------------------------------------------------------------------------------- persons


async def test_the_people_of_seerr(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        page = await portal.list_users()

    assert (page.total, page.page, page.pages, page.page_size) == (4, 1, 1, 50)
    assert [(user.id, user.display_name) for user in page.items] == [
        (1, "Admin"),
        (7, "mara"),
        (8, "jonas"),
        (9, "Gast"),
    ]
    assert seerr.asked == ["GET /user?take=50&skip=0"]


async def test_what_a_person_may_do(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        admin, mara, jonas, guest = (await portal.list_users()).items

    rights = [
        (user.is_admin, user.can_request, user.auto_approve) for user in (admin, mara, jonas, guest)
    ]
    assert rights == [
        (True, True, True),  # the admin right includes all others
        (False, True, False),
        (False, True, True),
        (False, False, False),
    ]
    assert [user.request_count for user in (admin, mara, jonas, guest)] == [3, 12, 4, 0]


async def test_the_jellyfin_account_of_a_person(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        _, mara, jonas, guest = (await portal.list_users()).items

    assert mara.jellyfin_username == "mara"
    assert mara.jellyfin_user_id == "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    assert mara.email == "mara@example.test"
    assert mara.created_at == datetime(2026, 3, 7, 10, 15, tzinfo=UTC)
    # Always 32 hex digits in lower case, however the id was written.
    assert jonas.jellyfin_user_id == "b2c3d4e5f60718293a4b5c6d7e8f9001"
    # A local account of Seerr has none.
    assert (guest.jellyfin_username, guest.jellyfin_user_id) == (None, None)


async def test_pages_of_people(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        await portal.list_users(take=10, skip=20)

    assert seerr.asked == ["GET /user?take=10&skip=20"]


async def test_one_person(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        mara = await portal.get_user(7)
        nobody = await portal.get_user(99)

    assert mara is not None
    assert (mara.id, mara.display_name, mara.can_request) == (7, "mara", True)
    assert nobody is None


async def test_a_person_without_any_name_still_has_one(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/user/7", {"id": 7, "permissions": 0})

    async with seerr.portal() as portal:
        user = await portal.get_user(7)

    assert user is not None
    assert user.display_name == "#7"
    assert user.request_count is None


# ------------------------------------------------------------------------------- servers


async def test_the_servers_seerr_sends_requests_to(seerr: FakeSeerr) -> None:
    async with seerr.portal() as portal:
        radarr, radarr_4k, sonarr = await portal.list_servers()

    assert (radarr.kind, radarr.id, radarr.name) == (ServiceKind.RADARR, 0, "Radarr")
    assert (radarr.is_4k, radarr.is_default) == (False, True)
    assert radarr.base_url == "http://radarr.example.test:7878"
    assert (radarr.default_profile_id, radarr.default_root_folder) == (4, "/data/media/movies")

    assert (radarr_4k.kind, radarr_4k.id, radarr_4k.is_4k) == (ServiceKind.RADARR, 1, True)
    assert radarr_4k.base_url == "https://arr.example.test:443/radarr4k"

    # Ids are counted per kind: this is Sonarr 0 next to Radarr 0.
    assert (sonarr.kind, sonarr.id, sonarr.name) == (ServiceKind.SONARR, 0, "Sonarr")
    assert sonarr.base_url == "http://sonarr.example.test:8989"
    assert seerr.asked == ["GET /settings/radarr", "GET /settings/sonarr"]


async def test_a_server_is_recognised_by_its_key_without_passing_the_key_on(
    seerr: FakeSeerr,
) -> None:
    async with seerr.portal() as portal:
        servers = await portal.list_servers()

    assert [server.api_key_fingerprint for server in servers] == [
        api_key_fingerprint(key) for key in SERVER_KEYS
    ]
    # The connection of Filmarr holds the key as a secret; both ways give the same value.
    assert servers[0].api_key_fingerprint == api_key_fingerprint(SecretStr(f" {SERVER_KEYS[0]} "))
    assert len({server.api_key_fingerprint for server in servers}) == 3
    for server in servers:
        shown = f"{server!r} {server.model_dump_json()}"
        assert all(key not in shown for key in SERVER_KEYS)
    # Seerr sent the keys of other services: none of them can reach a log line now.
    assert redact(" ".join(SERVER_KEYS)) == "*** *** ***"


async def test_a_server_without_a_key_has_no_fingerprint(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/settings/radarr", [{"id": 0, "hostname": "radarr.example.test"}])
    seerr.on("GET", "/settings/sonarr", [])

    async with seerr.portal() as portal:
        (server,) = await portal.list_servers()

    assert server.api_key_fingerprint is None
    assert (server.name, server.base_url) == ("radarr 0", "http://radarr.example.test")


async def test_settings_that_are_not_a_list_are_a_broken_answer(seerr: FakeSeerr) -> None:
    seerr.on("GET", "/settings/radarr", {"message": "something else"})

    async with seerr.portal() as portal:
        with pytest.raises(IntegrationResponseError, match="not what Seerr usually sends"):
            await portal.list_servers()
