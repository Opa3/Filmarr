"""``/api/v1/people``: the people, the accounts to choose from, the suggestions."""

from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import FastAPI

from filmarr.connections import get_connections
from filmarr.db.models.playback import MediaAccount
from filmarr.db.models.users import User
from filmarr.integrations.base import ServiceKind
from tests.hermes.support import store_connection
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused

PEOPLE = "/api/v1/people"
MARA_JF = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
JONAS_JF = "b2c3d4e5f60718293a4b5c6d7e8f9001"
NOW = datetime(2026, 12, 10, 20, 0, tzinfo=UTC)


async def _household(app: FastAPI, *, seerr: FakeSeerr | None = None) -> None:
    """Seerr with Admin, mara, jonas and Gast; Jellyfin accounts of mara and jonas; the logins
    admin (local) and mara (Keycloak, same e-mail as in Seerr)."""
    context = app.state.context
    jellyfin = await store_connection(context.session_factory, context.cipher, ServiceKind.JELLYFIN)
    async with context.session_factory() as session:
        session.add_all(
            [
                MediaAccount(connection_id=jellyfin.id, user_id=MARA_JF, name="Mara"),
                MediaAccount(connection_id=jellyfin.id, user_id=JONAS_JF, name="Jonas"),
                User(login="admin", method="local", role="admin", last_login_at=NOW),
                User(
                    login="mara",
                    method="oidc",
                    role="admin",
                    email="mara@example.test",
                    display_name="Mara Berg",
                    last_login_at=NOW,
                ),
            ]
        )
        await session.commit()
    if seerr is not None:
        await store_connection(context.session_factory, context.cipher, ServiceKind.SEERR)
        get_connections(context).use_transport(ServiceKind.SEERR, seerr.transport())


def _seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/user", fixture("user_list"))
    return fake


def _keys(accounts: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(account["kind"], account["key"]) for account in accounts]


async def test_the_page_suggests_who_belongs_together(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _household(app, seerr=_seerr())

    page = (await client.get(PEOPLE)).json()

    assert page["people"] == []
    assert page["seerr"] == {"state": "ok", "message": ""}
    assert _keys(page["accounts"]) == [
        ("seerr", "1"),
        ("seerr", "7"),
        ("seerr", "8"),
        ("seerr", "9"),
        ("jellyfin", JONAS_JF),
        ("jellyfin", MARA_JF),
        ("login", "admin"),
        ("login", "mara"),
    ]
    jonas, mara = page["suggestions"]
    assert (mara["name"], mara["person_id"]) == ("mara", None)
    assert _keys(mara["accounts"]) == [("seerr", "7"), ("jellyfin", MARA_JF), ("login", "mara")]
    assert mara["reasons"] == ["seerr_jellyfin", "email", "name"]
    assert _keys(jonas["accounts"]) == [("seerr", "8"), ("jellyfin", JONAS_JF)]
    assert "email" not in str(page["accounts"]), "no e-mail address leaves Filmarr"
    assert "example.test" not in str(page)


async def test_a_suggestion_becomes_a_person_and_shows_where_the_accounts_went(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _household(app, seerr=_seerr())

    created = await client.post(
        PEOPLE,
        json={
            "name": " Mara Berg ",
            "accounts": [
                {"kind": "seerr", "key": "7"},
                {"kind": "jellyfin", "key": MARA_JF.upper()},
                {"kind": "login", "key": "mara"},
                {"kind": "chat", "key": "@Mara:Example.org"},
            ],
        },
    )
    page = (await client.get(PEOPLE)).json()

    assert created.status_code == 201, created.text
    person = created.json()
    assert person["name"] == "Mara Berg"
    assert [(item["kind"], item["key"], item["label"]) for item in person["accounts"]] == [
        ("chat", "@mara:example.org", "@mara:example.org"),
        ("jellyfin", MARA_JF, "Mara"),
        ("login", "mara", "Mara Berg"),
        ("seerr", "7", "mara"),
    ]
    assert [item["name"] for item in page["suggestions"]] == ["jonas"]
    owned = {(item["kind"], item["key"]): item["person_id"] for item in page["accounts"]}
    assert owned[("seerr", "7")] == person["id"]
    assert owned[("chat", "@mara:example.org")] == person["id"]
    assert owned[("seerr", "8")] is None


async def test_an_account_belongs_to_one_person_only(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _household(app)
    first = (
        await client.post(
            PEOPLE, json={"name": "Mara", "accounts": [{"kind": "login", "key": "mara"}]}
        )
    ).json()

    second = await client.post(
        PEOPLE, json={"name": "Jonas", "accounts": [{"kind": "login", "key": "mara"}]}
    )
    wrong = await client.post(
        PEOPLE, json={"name": "Jonas", "accounts": [{"kind": "jellyfin", "key": "jonas"}]}
    )

    assert second.status_code == 409
    assert second.json()["detail"] == {
        "code": "account_taken",
        "kind": "login",
        "key": "mara",
        "person": "Mara",
        "person_id": first["id"],
    }
    assert wrong.status_code == 422
    assert wrong.json()["detail"]["code"] == "invalid_account"
    assert len((await client.get(PEOPLE)).json()["people"]) == 1


async def test_change_and_forget_a_person(app: FastAPI, client: httpx.AsyncClient) -> None:
    await _household(app)
    person = (
        await client.post(
            PEOPLE,
            json={"name": "Mara", "accounts": [{"kind": "jellyfin", "key": MARA_JF}]},
        )
    ).json()
    url = f"{PEOPLE}/{person['id']}"

    renamed = (await client.patch(url, json={"name": "Mara B."})).json()
    moved = (
        await client.patch(url, json={"accounts": [{"kind": "jellyfin", "key": JONAS_JF}]})
    ).json()
    removed = await client.delete(url)
    again = await client.delete(url)

    assert renamed["name"] == "Mara B."
    assert _keys(renamed["accounts"]) == [("jellyfin", MARA_JF)]
    assert (moved["name"], _keys(moved["accounts"])) == ("Mara B.", [("jellyfin", JONAS_JF)])
    assert removed.status_code == 204
    assert again.status_code == 404
    assert (await client.patch(url, json={"name": "x"})).status_code == 404
    page = (await client.get(PEOPLE)).json()
    assert page["people"] == []
    assert all(item["person_id"] is None for item in page["accounts"])


async def test_what_a_person_may_do_through_hermes(app: FastAPI, client: httpx.AsyncClient) -> None:
    await _household(app)

    created = (await client.post(PEOPLE, json={"name": "Mara"})).json()
    url = f"{PEOPLE}/{created['id']}"
    requesting = (await client.patch(url, json={"hermes": "request"})).json()
    renamed = (await client.patch(url, json={"name": "Mara B."})).json()
    wrong = await client.patch(url, json={"hermes": "owner"})
    before = (await client.get(PEOPLE)).json()["hermes_people"]
    await app.state.settings_store.update("hermes", {"people": True})
    after = (await client.get(PEOPLE)).json()

    assert created["hermes"] == "none"  # nobody may, until an admin says so
    assert requesting["hermes"] == "request"
    assert renamed["hermes"] == "request"  # only what is sent changes
    assert wrong.status_code == 422
    assert (before, after["hermes_people"]) == (False, True)
    assert after["people"][0]["hermes"] == "request"


async def test_without_seerr_the_rest_still_works(app: FastAPI, client: httpx.AsyncClient) -> None:
    await _household(app)
    missing = (await client.get(PEOPLE)).json()
    await client.post(PEOPLE, json={"name": "Mara", "accounts": [{"kind": "seerr", "key": "7"}]})
    broken = FakeSeerr()
    broken.on("GET", "/user", refused(500, "boom"))
    context = app.state.context
    await store_connection(context.session_factory, context.cipher, ServiceKind.SEERR)
    get_connections(context).use_transport(ServiceKind.SEERR, broken.transport())

    failing = (await client.get(PEOPLE)).json()

    assert missing["seerr"]["state"] == "no_connection"
    assert [item["name"] for item in missing["suggestions"]] == ["Mara"], "by name"
    assert failing["seerr"]["state"] == "error"
    (mara,) = failing["people"]
    (account,) = mara["accounts"]
    assert (account["kind"], account["key"], account["gone"]) == ("seerr", "7", False)
