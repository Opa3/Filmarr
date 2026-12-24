"""Login via Keycloak over HTTP, against the simulated realm, and who gets in as an admin."""

import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.core.auth import AuthService
from filmarr.core.auth.service import FRESH_LOGIN_SECONDS
from filmarr.core.settings.sections.auth import OidcSettings
from filmarr.db.models.users import User
from filmarr.integrations.identity import OidcProvider
from tests.auth.keycloak import CLIENT_ID, CLIENT_SECRET, ISSUER, FakeKeycloak

CALLBACK = "http://test/api/v1/auth/oidc/callback"
ADMINS = {"source": "group", "value": "filmarr-admins", "role": "admin"}


@pytest.fixture
def client(client: httpx.AsyncClient, signed_in: httpx.AsyncClient) -> httpx.AsyncClient:
    """The sign-in settings take a signed-in admin; the API key (made by the plain ``client``)
    does not open them."""
    return signed_in


@pytest.fixture
def keycloak(app: FastAPI) -> FakeKeycloak:
    fake = FakeKeycloak()
    auth: AuthService = app.state.auth

    def factory(oidc: OidcSettings) -> OidcProvider:
        return OidcProvider(
            oidc.issuer_url,
            oidc.client_id,
            oidc.client_secret.get_secret_value() if oidc.client_secret else None,
            name=oidc.provider_name,
            username_claim=oidc.username_claim,
            transport=fake.transport,
        )

    auth.provider_factory = factory
    return fake


@pytest.fixture
async def configured(client: httpx.AsyncClient, keycloak: FakeKeycloak) -> AsyncIterator[None]:
    """Keycloak is set up and switched on. Nobody is mapped to a role yet."""
    response = await client.patch(
        "/api/v1/auth/oidc",
        json={
            "enabled": True,
            "issuer_url": f"{ISSUER}/",
            "client_id": CLIENT_ID,
            "client_secret": f"  {CLIENT_SECRET}  ",
        },
    )
    assert response.status_code == 200, response.text
    yield


@pytest.fixture
async def mapped(client: httpx.AsyncClient, configured: None) -> AsyncIterator[None]:
    """Members of the group ``filmarr-admins`` are admins."""
    response = await client.put("/api/v1/auth/roles", json={"mappings": [ADMINS]})
    assert response.status_code == 200, response.text
    yield


async def keycloak_login(
    browser: httpx.AsyncClient, keycloak: FakeKeycloak, next_path: str = "/system"
) -> httpx.Response:
    start = await browser.get("/api/v1/auth/oidc/login", params={"next": next_path})
    assert start.status_code == 303, start.text
    code, state = keycloak.authorize(start.headers["location"])
    return await browser.get("/api/v1/auth/oidc/callback", params={"code": code, "state": state})


def csrf(browser: httpx.AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": browser.cookies["filmarr_csrf"]}


# ------------------------------------------------------------------------------ settings


@pytest.mark.usefixtures("configured")
async def test_settings_show_redirect_uri_but_never_the_secret(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/auth/settings")

    assert response.json() == {
        "admin_username": "admin",
        "api_key_set": True,
        "oidc": {
            "enabled": True,
            "issuer_url": ISSUER,
            "client_id": CLIENT_ID,
            "client_secret_set": True,
            "provider_name": "Keycloak",
            "username_claim": "preferred_username",
            "auto_redirect": False,
            "logout_at_provider": False,
            "redirect_uri": CALLBACK,
            "post_logout_redirect_uri": "http://test/login",
        },
        "mappings": [],
    }
    assert CLIENT_SECRET not in response.text


async def test_the_address_of_filmarr_decides_the_redirect_uri(client: httpx.AsyncClient) -> None:
    await client.patch("/api/v1/settings/general", json={"public_url": "https://filmarr.test/"})

    oidc = (await client.get("/api/v1/auth/settings")).json()["oidc"]

    assert oidc["redirect_uri"] == "https://filmarr.test/api/v1/auth/oidc/callback"
    assert oidc["post_logout_redirect_uri"] == "https://filmarr.test/login"


async def test_invalid_oidc_settings_are_refused(client: httpx.AsyncClient) -> None:
    response = await client.patch("/api/v1/auth/oidc", json={"issuer_url": "keycloak.local"})

    assert response.status_code == 422
    assert "issuer_url" in response.json()["detail"]


async def test_removing_the_client_secret(client: httpx.AsyncClient) -> None:
    await client.patch("/api/v1/auth/oidc", json={"client_secret": "something-secret"})
    assert (await client.get("/api/v1/auth/settings")).json()["oidc"]["client_secret_set"] is True

    await client.patch("/api/v1/auth/oidc", json={"provider_name": "Anmeldung daheim"})
    assert (await client.get("/api/v1/auth/settings")).json()["oidc"]["client_secret_set"] is True

    await client.patch("/api/v1/auth/oidc", json={"client_secret": ""})

    assert (await client.get("/api/v1/auth/settings")).json()["oidc"]["client_secret_set"] is False


async def test_the_login_settings_are_not_part_of_the_general_settings_api(
    client: httpx.AsyncClient,
) -> None:
    # Password hash, signing key and client secret have their own, narrower routes.
    shown = set((await client.get("/api/v1/settings")).json())
    assert "general" in shown
    assert not shown & {"auth", "oidc", "roles"}
    for section in ("auth", "oidc", "roles"):
        assert (await client.get(f"/api/v1/settings/{section}")).status_code == 404
        changed = await client.patch(f"/api/v1/settings/{section}", json={})
        assert changed.status_code == 404


# --------------------------------------------------------------------------------- login


@pytest.mark.usefixtures("mapped")
async def test_login_via_keycloak(
    anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak, app: FastAPI
) -> None:
    keycloak.claims |= {"name": "Mara Muster", "picture": "https://cdn.test/mara.png"}
    status = (await anonymous_client.get("/api/v1/auth/status")).json()
    assert status["oidc"] == {"enabled": True, "provider_name": "Keycloak", "auto_redirect": False}

    start = await anonymous_client.get("/api/v1/auth/oidc/login", params={"next": "/system"})
    assert start.status_code == 303
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert query["redirect_uri"] == [CALLBACK]
    flow_cookie = next(
        c for c in start.headers.get_list("set-cookie") if c.startswith("filmarr_oidc=")
    )
    assert "Path=/api/v1/auth/oidc" in flow_cookie and "HttpOnly" in flow_cookie

    code, state = keycloak.authorize(start.headers["location"])
    done = await anonymous_client.get(
        "/api/v1/auth/oidc/callback", params={"code": code, "state": state}
    )

    assert done.status_code == 303
    assert done.headers["location"] == "/system"
    me = await anonymous_client.get("/api/v1/auth/me")
    assert me.json() == {"name": "mara", "method": "oidc", "role": "admin"}
    async with app.state.session_factory() as session:
        user = (await session.scalars(select(User).where(User.login == "mara"))).one()
    assert (user.email, user.display_name, user.picture_url, user.role, user.method) == (
        "mara@example.test",
        "Mara Muster",
        "https://cdn.test/mara.png",
        "admin",
        "oidc",
    )


@pytest.mark.usefixtures("configured")
async def test_without_a_mapping_nobody_gets_in_via_keycloak(
    anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak, app: FastAPI
) -> None:
    refused = await keycloak_login(anonymous_client, keycloak)

    # The login page shows "Kein Zugriff" for this.
    assert refused.status_code == 303
    assert refused.headers["location"] == "/login?error=oidc_forbidden"
    assert "filmarr_session" not in anonymous_client.cookies
    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 401
    assert (await anonymous_client.get("/api/v1/auth/status")).json()["authenticated"] is False
    async with app.state.session_factory() as session:
        assert (await session.scalars(select(User))).all() == []


@pytest.mark.usefixtures("configured")
async def test_only_mapped_accounts_are_admins(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    await client.put(
        "/api/v1/auth/roles",
        json={"mappings": [{"source": "group", "value": "/somebody-else"}]},
    )
    refused = await keycloak_login(anonymous_client, keycloak)
    assert refused.headers["location"] == "/login?error=oidc_forbidden"

    saved = await client.put(
        "/api/v1/auth/roles",
        json={"mappings": [{"source": "group", "value": " /filmarr-admins "}]},
    )
    assert saved.json() == [ADMINS]
    allowed = await keycloak_login(anonymous_client, keycloak)
    assert allowed.headers["location"] == "/system"


@pytest.mark.usefixtures("configured")
async def test_a_keycloak_role_makes_an_admin_too(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    keycloak.claims |= {"groups": [], "realm_access": {"roles": ["Admin-Filmarr"]}}
    await client.put(
        "/api/v1/auth/roles", json={"mappings": [{"source": "role", "value": "Admin-Filmarr"}]}
    )

    done = await keycloak_login(anonymous_client, keycloak)

    assert done.headers["location"] == "/system"
    assert (await anonymous_client.get("/api/v1/auth/me")).json()["role"] == "admin"


@pytest.mark.usefixtures("configured")
async def test_a_reader_looks_but_changes_nothing(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    await client.put(
        "/api/v1/auth/roles",
        json={"mappings": [{"source": "group", "value": "/filmarr-admins", "role": "reader"}]},
    )

    await keycloak_login(anonymous_client, keycloak)
    csrf = {"X-CSRF-Token": anonymous_client.cookies["filmarr_csrf"]}

    assert (await anonymous_client.get("/api/v1/auth/me")).json()["role"] == "reader"
    assert (await anonymous_client.get("/api/v1/titles")).status_code == 200
    assert (await anonymous_client.get("/api/v1/requests")).status_code == 200
    seen = await anonymous_client.post(
        "/api/v1/account/seen", json={"hints": ["tour"]}, headers=csrf
    )
    assert seen.status_code == 200
    for method, path in (
        ("GET", "/api/v1/settings"),
        ("GET", "/api/v1/connections"),
        ("GET", "/api/v1/playback"),
        ("GET", "/api/v1/system/logs"),
        ("POST", "/api/v1/titles/sync"),
        ("POST", "/api/v1/requests/1/approve"),
    ):
        refused = await anonymous_client.request(method, path, headers=csrf)
        assert (refused.status_code, refused.json()) == (403, {"detail": "admins only"}), path


@pytest.mark.usefixtures("mapped")
async def test_a_removed_mapping_ends_open_sessions(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    await keycloak_login(anonymous_client, keycloak)
    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 200

    await client.put("/api/v1/auth/roles", json={"mappings": []})

    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 401
    assert (await anonymous_client.get("/api/v1/auth/status")).json()["authenticated"] is False


@pytest.mark.usefixtures("mapped")
async def test_switching_keycloak_off_ends_its_sessions(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    await keycloak_login(anonymous_client, keycloak)

    await client.patch("/api/v1/auth/oidc", json={"enabled": False})

    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.usefixtures("mapped")
async def test_nobody_removes_their_own_access(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    await keycloak_login(anonymous_client, keycloak)

    locked_out = await anonymous_client.put(
        "/api/v1/auth/roles",
        json={"mappings": [{"source": "group", "value": "somebody-else"}]},
        headers=csrf(anonymous_client),
    )

    assert locked_out.status_code == 409
    assert locked_out.json()["detail"]["code"] == "lockout"
    assert (await client.get("/api/v1/auth/settings")).json()["mappings"] == [ADMINS]
    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 200

    # Adding a mapping, or one that still covers the account, is fine.
    kept = await anonymous_client.put(
        "/api/v1/auth/roles",
        json={"mappings": [{"source": "group", "value": "family"}, ADMINS]},
        headers=csrf(anonymous_client),
    )
    assert kept.status_code == 200
    # The local admin and the API key do not depend on the mappings and may clear them.
    assert (await client.put("/api/v1/auth/roles", json={"mappings": []})).status_code == 200


async def test_mappings_are_checked(client: httpx.AsyncClient) -> None:
    twice = await client.put(
        "/api/v1/auth/roles",
        json={"mappings": [{"value": "admins"}, {"source": "group", "value": "/admins"}]},
    )
    nameless = await client.put("/api/v1/auth/roles", json={"mappings": [{"value": " / "}]})
    unknown_role = await client.put(
        "/api/v1/auth/roles", json={"mappings": [{"value": "admins", "role": "owner"}]}
    )

    assert twice.status_code == 422
    assert nameless.status_code == 422
    assert unknown_role.status_code == 422
    assert (await client.get("/api/v1/auth/settings")).json()["mappings"] == []


@pytest.mark.usefixtures("mapped")
@pytest.mark.parametrize(
    "next_path", ["//evil.test/x", "https://evil.test", "/\\evil.test", "/api/v1/auth/me"]
)
async def test_next_path_cannot_leave_the_site(
    anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak, next_path: str
) -> None:
    done = await keycloak_login(anonymous_client, keycloak, next_path)

    assert done.headers["location"] == "/"


@pytest.mark.usefixtures("mapped")
async def test_callback_without_the_flow_cookie_is_refused(
    anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    start = await anonymous_client.get("/api/v1/auth/oidc/login")
    code, state = keycloak.authorize(start.headers["location"])
    anonymous_client.cookies.clear()

    done = await anonymous_client.get(
        "/api/v1/auth/oidc/callback", params={"code": code, "state": state}
    )

    assert done.headers["location"] == "/login?error=oidc_state"


@pytest.mark.usefixtures("mapped")
async def test_callback_with_another_state_is_refused(
    anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    start = await anonymous_client.get("/api/v1/auth/oidc/login")
    code, _ = keycloak.authorize(start.headers["location"])

    done = await anonymous_client.get(
        "/api/v1/auth/oidc/callback", params={"code": code, "state": "forged"}
    )

    assert done.headers["location"] == "/login?error=oidc_state"


@pytest.mark.usefixtures("mapped")
async def test_cancel_at_keycloak(anonymous_client: httpx.AsyncClient) -> None:
    done = await anonymous_client.get(
        "/api/v1/auth/oidc/callback", params={"error": "access_denied", "state": "x"}
    )

    assert done.headers["location"] == "/login?error=oidc_denied"


@pytest.mark.usefixtures("mapped")
async def test_bad_token_ends_on_the_login_page(
    anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    keycloak.sign_with_other_key = True

    done = await keycloak_login(anonymous_client, keycloak)

    assert done.headers["location"] == "/login?error=oidc_token"
    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 401


async def test_disabled_oidc_sends_back_to_the_login_page(
    anonymous_client: httpx.AsyncClient,
) -> None:
    done = await anonymous_client.get("/api/v1/auth/oidc/login")

    assert done.status_code == 303
    assert done.headers["location"] == "/login?error=oidc_disabled"


@pytest.mark.usefixtures("mapped")
async def test_an_unreachable_keycloak_sends_back_to_the_login_page(
    anonymous_client: httpx.AsyncClient, app: FastAPI
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    auth: AuthService = app.state.auth
    auth.provider_factory = lambda oidc: OidcProvider(
        oidc.issuer_url, oidc.client_id, transport=httpx.MockTransport(refuse)
    )

    done = await anonymous_client.get("/api/v1/auth/oidc/login")

    assert done.headers["location"] == "/login?error=oidc_unavailable"


@pytest.mark.usefixtures("mapped")
async def test_keycloak_user_may_set_the_local_password_without_the_old_one(
    anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak, app: FastAPI
) -> None:
    auth: AuthService = app.state.auth
    await auth.setup(
        code=auth._setup_code or "", username="admin", password="Altes Passwort 1", client="t"
    )
    await keycloak_login(anonymous_client, keycloak)

    response = await anonymous_client.post(
        "/api/v1/auth/password",
        json={"new_password": "Neues Passwort 2"},
        headers=csrf(anonymous_client),
    )

    assert response.status_code == 204
    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 200


@pytest.mark.usefixtures("mapped")
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/v1/auth/password", {"new_password": "Neues Passwort 2"}),
        ("POST", "/api/v1/auth/api-key", None),
        ("PATCH", "/api/v1/auth/oidc", {"issuer_url": "https://other.example.com"}),
        ("PUT", "/api/v1/auth/roles", {"mappings": [ADMINS]}),
        ("POST", "/api/v1/hermes/token", None),
        ("POST", "/api/v1/system/backups/any/restore", None),
    ],
)
async def test_what_outlives_a_session_takes_a_fresh_keycloak_login(
    anonymous_client: httpx.AsyncClient,
    keycloak: FakeKeycloak,
    app: FastAPI,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    """Keycloak may have locked the account since the login, the session goes on for days."""
    auth: AuthService = app.state.auth
    await keycloak_login(anonymous_client, keycloak)
    later = time.time() + FRESH_LOGIN_SECONDS + 1
    auth._clock = lambda: later

    refused = await anonymous_client.request(
        method, path, json=body, headers=csrf(anonymous_client)
    )
    read = await anonymous_client.get("/api/v1/auth/settings")
    ended = await anonymous_client.post(
        "/api/v1/auth/sessions/revoke", headers=csrf(anonymous_client)
    )
    renewed = await anonymous_client.request(
        method, path, json=body, headers=csrf(anonymous_client)
    )

    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "sign_in_again"
    assert (read.status_code, ended.status_code) == (200, 204)
    assert renewed.status_code == 403, "a new cookie makes the login no younger"


# -------------------------------------------------------------------------------- logout


@pytest.mark.usefixtures("mapped")
async def test_logout_can_end_the_keycloak_session_too(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient, keycloak: FakeKeycloak
) -> None:
    await keycloak_login(anonymous_client, keycloak)
    plain = await anonymous_client.post("/api/v1/auth/logout", headers=csrf(anonymous_client))
    assert plain.json() == {"provider_logout_url": None}

    await client.patch("/api/v1/auth/oidc", json={"logout_at_provider": True})
    await keycloak_login(anonymous_client, keycloak)
    at_keycloak = await anonymous_client.post("/api/v1/auth/logout", headers=csrf(anonymous_client))

    assert at_keycloak.json() == {
        "provider_logout_url": (
            f"{ISSUER}/protocol/openid-connect/logout?client_id={CLIENT_ID}"
            "&post_logout_redirect_uri=http%3A%2F%2Ftest%2Flogin"
        )
    }
    assert (await anonymous_client.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.usefixtures("configured")
async def test_the_login_page_learns_about_the_automatic_redirect(
    client: httpx.AsyncClient, anonymous_client: httpx.AsyncClient
) -> None:
    await client.patch(
        "/api/v1/auth/oidc", json={"auto_redirect": True, "provider_name": "Anmeldung daheim"}
    )

    status = (await anonymous_client.get("/api/v1/auth/status")).json()

    assert status["oidc"] == {
        "enabled": True,
        "provider_name": "Anmeldung daheim",
        "auto_redirect": True,
    }


# ------------------------------------------------------------------------ connection test


@pytest.mark.usefixtures("configured")
async def test_connection_test(client: httpx.AsyncClient) -> None:
    result = (await client.post("/api/v1/auth/oidc/test")).json()

    assert result == {
        "ok": True,
        "version": None,
        "instance_name": None,
        "message": f"Keycloak: {ISSUER}",
        "auth_failed": False,
    }


async def test_connection_test_names_missing_fields(client: httpx.AsyncClient) -> None:
    result = (await client.post("/api/v1/auth/oidc/test")).json()

    assert result == {
        "ok": False,
        "version": None,
        "instance_name": None,
        "message": "Keycloak: issuer_url, client_id missing",
        "auth_failed": False,
    }


@pytest.mark.usefixtures("keycloak")
async def test_connection_test_takes_the_values_of_an_unsaved_form(
    client: httpx.AsyncClient,
) -> None:
    result = await client.post(
        "/api/v1/auth/oidc/test", json={"issuer_url": ISSUER, "client_id": CLIENT_ID}
    )

    assert result.json()["ok"] is True
    # Nothing was saved by testing.
    assert (await client.get("/api/v1/auth/settings")).json()["oidc"]["issuer_url"] == ""


@pytest.mark.usefixtures("keycloak")
async def test_connection_test_reports_a_wrong_address(client: httpx.AsyncClient) -> None:
    result = await client.post(
        "/api/v1/auth/oidc/test",
        json={"issuer_url": "https://kc.test/realms/other", "client_id": CLIENT_ID},
    )
    invalid = await client.post("/api/v1/auth/oidc/test", json={"issuer_url": "kc.test"})

    assert result.json()["ok"] is False
    assert invalid.status_code == 422
