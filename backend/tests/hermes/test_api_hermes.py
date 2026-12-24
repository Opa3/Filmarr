"""``/api/v1/hermes``: token, Seerr accounts, tools and the reports for the settings page."""

import json

import httpx
import pytest
from fastapi import FastAPI

from filmarr.channels import ChannelSet, channel_set
from filmarr.connections import get_connections
from filmarr.core.hermes.access import check_token
from filmarr.core.settings.sections.hermes import HermesReportSettings
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.notify.hermes import sign
from tests.hermes.support import store_connection
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused


async def test_the_page_learns_where_the_agent_connects_and_which_tools_it_gets(
    client: httpx.AsyncClient,
) -> None:
    status = (await client.get("/api/v1/hermes")).json()

    assert status["mcp_url"] == f"{str(client.base_url).rstrip('/')}/mcp"
    assert status["token_set"] is False
    assert [(tool["name"], tool["read_only"], tool["switch"]) for tool in status["tools"]] == [
        ("search_media", True, None),
        ("request_media", False, None),
        ("cancel_request", False, None),
        ("service_status", True, None),
        ("list_requests", True, None),
        ("get_status", True, None),
        ("queue", True, None),
        ("whats_new", True, None),
        ("whats_coming", True, None),
        ("search_subtitles", False, None),
        ("list_decisions", True, "decisions"),
        ("get_decision", True, "decisions"),
        ("decide_request", False, "decisions"),
        ("find_releases", True, "decisions"),
        ("grab_release", False, "decisions"),
        ("manual_import", False, "decisions"),
        ("retry", False, "decisions"),
        ("remove_download", False, "decisions"),
        ("scan_library", False, "decisions"),
        ("answer_report", False, "decisions"),
        ("resolve_report", False, "decisions"),
        ("put_off_decision", False, "decisions"),
        ("pause_downloads", False, "decisions"),
        ("resume_downloads", False, "decisions"),
        ("delete_title", False, "deletions"),
    ]
    destructive = [tool["name"] for tool in status["tools"] if tool["destructive"]]
    assert destructive == ["grab_release", "remove_download", "delete_title"]


async def test_the_address_for_the_agent_follows_the_address_of_filmarr(
    client: httpx.AsyncClient,
) -> None:
    await client.patch(
        "/api/v1/settings/general", json={"public_url": "https://request.example.test"}
    )

    status = (await client.get("/api/v1/hermes")).json()

    assert status["mcp_url"] == "https://request.example.test/mcp"


async def test_a_token_is_shown_once_and_only_its_hash_is_kept(
    app: FastAPI, signed_in: httpx.AsyncClient
) -> None:
    made = await signed_in.post("/api/v1/hermes/token")
    token = made.json()["token"]
    status = (await signed_in.get("/api/v1/hermes")).json()
    stored = await signed_in.get("/api/v1/settings")

    assert made.status_code == 201
    assert len(token) >= 40
    assert status["token_set"] is True
    assert check_token(app.state.settings_store, token)
    assert token not in stored.text
    assert "hermes_access" not in stored.json()

    deleted = await signed_in.delete("/api/v1/hermes/token")

    assert deleted.status_code == 204
    assert not check_token(app.state.settings_store, token)


async def test_the_settings_of_the_agent_are_edited_like_any_section(
    signed_in: httpx.AsyncClient,
) -> None:
    before = (await signed_in.get("/api/v1/settings/hermes")).json()
    changed = await signed_in.patch(
        "/api/v1/settings/hermes", json={"enabled": True, "seerr_user_id": 7, "language": "en"}
    )
    wrong = await signed_in.patch("/api/v1/settings/hermes", json={"seerr_user_id": 0})

    switches_off = {"decisions": False, "deletions": False, "people": False}
    assert before == {"enabled": False, "seerr_user_id": None, "language": "de", **switches_off}
    assert changed.json() == {
        "enabled": True,
        "seerr_user_id": 7,
        "language": "en",
        **switches_off,
    }
    assert wrong.status_code == 422


async def test_the_accounts_of_seerr_to_choose_from(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    missing = (await client.get("/api/v1/hermes/seerr-accounts")).json()
    fake = FakeSeerr()
    fake.on("GET", "/user", fixture("user_list"))
    context = app.state.context
    await store_connection(context.session_factory, context.cipher, ServiceKind.SEERR)
    get_connections(context).use_transport(ServiceKind.SEERR, fake.transport())

    found = (await client.get("/api/v1/hermes/seerr-accounts")).json()

    assert missing == {"state": "no_connection", "message": "", "accounts": []}
    assert found["state"] == "ok"
    assert [(account["id"], account["display_name"]) for account in found["accounts"]] == [
        (1, "Admin"),
        (7, "mara"),
        (8, "jonas"),
        (9, "Gast"),
    ]
    assert fake.called("GET", "/user")[0].query == {"take": "100", "skip": "0"}
    assert "email" not in found["accounts"][1]


@pytest.mark.parametrize("status", [500, 403])
async def test_when_seerr_does_not_answer_the_page_says_why(
    app: FastAPI, client: httpx.AsyncClient, status: int
) -> None:
    fake = FakeSeerr()
    fake.on("GET", "/user", refused(status, "nope"))
    context = app.state.context
    await store_connection(context.session_factory, context.cipher, ServiceKind.SEERR)
    get_connections(context).use_transport(ServiceKind.SEERR, fake.transport())

    answer = (await client.get("/api/v1/hermes/seerr-accounts")).json()

    assert answer["state"] == "error"
    assert answer["message"]
    assert answer["accounts"] == []


# ---------------------------------------------------------------------------------- reports


def _channels(app: FastAPI) -> ChannelSet:
    channels: ChannelSet = app.state.context.service(channel_set)
    return channels


async def test_the_reports_start_switched_off_and_their_secret_is_never_shown_again(
    app: FastAPI, signed_in: httpx.AsyncClient
) -> None:
    before = (await signed_in.get("/api/v1/settings/hermes_reports")).json()
    made = await signed_in.post("/api/v1/hermes/reports/secret")
    secret = made.json()["secret"]
    after = await signed_in.get("/api/v1/settings/hermes_reports")
    again = (await signed_in.post("/api/v1/hermes/reports/secret")).json()["secret"]
    everything = await signed_in.get("/api/v1/settings")

    assert before == {
        "enabled": False,
        "webhook_url": "",
        "webhook_secret_set": False,
        "all_requests": False,
    }
    assert made.status_code == 201
    assert len(secret) >= 40
    assert after.json()["webhook_secret_set"] is True
    assert secret not in after.text
    assert again != secret
    assert again not in everything.text
    stored = app.state.settings_store.get(HermesReportSettings).webhook_secret
    assert stored is not None and stored.get_secret_value() == again


async def test_a_test_report_goes_out_signed_with_the_values_of_the_form(
    app: FastAPI, signed_in: httpx.AsyncClient
) -> None:
    sent: list[httpx.Request] = []

    def hermes(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(202, json={"status": "accepted"})

    _channels(app).tools.transport = httpx.MockTransport(hermes)
    secret = (await signed_in.post("/api/v1/hermes/reports/secret")).json()["secret"]

    # The form is not saved and the reports are still off: the test goes out all the same.
    answer = await signed_in.post(
        "/api/v1/hermes/reports/test", json={"webhook_url": "http://hermes:8644/webhooks/filmarr"}
    )

    assert answer.json() == {"ok": True, "message": "hermes: test report sent"}
    [request] = sent
    assert str(request.url) == "http://hermes:8644/webhooks/filmarr"
    timestamp = request.headers["X-Webhook-Timestamp"]
    assert request.headers["X-Webhook-Signature-V2"] == sign(secret, timestamp, request.content)
    assert json.loads(request.content) == {
        "source": "filmarr",
        "event_type": "test",
        "kind": "test",
        "text": (
            "Filmarr ist mit Hermes verbunden. So kommen Rückmeldungen zu Filmen und Serien an."
        ),
        "language": "de",
    }
    assert (await signed_in.get("/api/v1/settings/hermes_reports")).json()["webhook_url"] == ""


async def test_a_test_report_says_what_is_missing_or_what_hermes_answered(
    app: FastAPI, signed_in: httpx.AsyncClient
) -> None:
    _channels(app).tools.transport = httpx.MockTransport(
        lambda request: httpx.Response(404, json={"error": "Unknown route"})
    )

    missing = await signed_in.post("/api/v1/hermes/reports/test", json={})
    await signed_in.post("/api/v1/hermes/reports/secret")
    refused = await signed_in.post(
        "/api/v1/hermes/reports/test", json={"webhook_url": "http://hermes:8644/webhooks/x"}
    )
    wrong = await signed_in.post("/api/v1/hermes/reports/test", json={"webhook_url": "hermes"})

    assert missing.json() == {
        "ok": False,
        "message": "hermes: not filled in: webhook_url, webhook_secret",
    }
    assert refused.json()["ok"] is False
    assert "404" in refused.json()["message"]
    assert wrong.status_code == 422
