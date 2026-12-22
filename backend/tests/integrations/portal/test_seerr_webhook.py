"""Seerr: the webhook that tells Filmarr what happened, and how Filmarr sets it up."""

import json
import logging
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from filmarr.integrations.base import IntegrationResponseError
from filmarr.integrations.portal.base import (
    IssueStatus,
    IssueType,
    MediaStatus,
    PortalRefusedError,
    RefusalReason,
    TitleKind,
    WebhookEventType,
)
from filmarr.integrations.portal.seerr import WEBHOOK_EVENTS, Seerr
from filmarr.logging import redact
from tests.integrations.portal.fake_seerr import (
    VARIABLES_UNTIL_3_1,
    FakeSeerr,
    FakeWebhookSettings,
    config,
    fill_template,
    fixture,
)

HERE = "https://filmarr.example.test/api/v1/hooks/seerr"
TOKEN = SecretStr("Bearer filmarr-hook-token-0123456789")
WEBHOOK = "/settings/notifications/webhook"

REQUEST_PENDING = {
    "notification_type": "MEDIA_PENDING",
    "event": "New Series Request",
    "subject": "Severance (2022)",
    "message": "Angestellte lassen Arbeit und Privatleben im Kopf trennen.",
    "image": "https://image.tmdb.org/t/p/w600_and_h900_bestv2/severance00000000000000000.jpg",
    "media_type": "tv",
    "media_tmdbid": "95396",
    "media_tvdbid": "371980",
    "media_imdbid": "tt11280740",
    "media_status": "PENDING",
    "media_status4k": "UNKNOWN",
    "media_jellyfinMediaId": "D4E5F607-1829-3A4B-5C6D-7E8F9A0B1C2D",
    "request_id": "43",
    "requestedBy_username": "jonas",
    "requestedBy_email": "jonas@example.test",
    "requestedBy_avatar": "/avatarproxy/b2c3d4e5",
}
"""What Seerr fills in for a new request for two seasons of a series."""


def portal() -> Seerr:
    return Seerr(config())


def template() -> Any:
    return json.loads(portal().webhook_template())


def webhook_seerr(
    *, version: str = "3.5.2", stringifies: bool = True, initial: Any = None
) -> tuple[FakeSeerr, FakeWebhookSettings]:
    seerr = FakeSeerr(version=version)
    settings = FakeWebhookSettings(
        seerr,
        stringifies=stringifies,
        initial=initial if initial is not None else fixture("webhook_settings"),
    )
    return seerr, settings


def configured(url: str, *, enabled: bool = True, auth: str = "") -> Any:
    settings = fixture("webhook_settings")
    settings["enabled"] = enabled
    settings["types"] = 4094
    settings["options"]["webhookUrl"] = url
    settings["options"]["authHeader"] = auth
    return settings


# ------------------------------------------------------------------------------ template


def test_the_template_is_json_and_marks_itself_as_filmarrs() -> None:
    filled = template()

    assert filled["filmarr"] == 1
    assert set(filled) == {
        "filmarr",
        "notification_type",
        "subject",
        "message",
        "{{media}}",
        "{{request}}",
        "{{issue}}",
        "{{comment}}",
        "{{extra}}",
    }
    # Names only: no addresses of mail or avatars of people go to Filmarr.
    assert "email" not in portal().webhook_template()
    assert "avatar" not in portal().webhook_template()


def test_the_events_filmarr_reads() -> None:
    """Seerr's bits: everything but the test message and the automatic requests."""
    assert WEBHOOK_EVENTS == 2 + 4 + 8 + 16 + 64 + 128 + 256 + 512 + 1024 + 2048


# ------------------------------------------------------------------------------ reading


def test_a_new_request_for_seasons_of_a_series() -> None:
    sent = fill_template(
        template(),
        REQUEST_PENDING,
        sections={"media", "request"},
        extra=[{"name": "Requested Seasons", "value": "1, 2"}],
    )

    event = portal().parse_webhook(sent)

    assert event.type is WebhookEventType.MEDIA_PENDING
    assert (event.subject, event.kind) == ("Severance (2022)", TitleKind.SERIES)
    assert event.message == "Angestellte lassen Arbeit und Privatleben im Kopf trennen."
    assert (event.tmdb_id, event.tvdb_id, event.imdb_id) == (95396, 371980, "tt11280740")
    assert (event.media_status, event.media_status_4k) == (
        MediaStatus.PENDING,
        MediaStatus.UNKNOWN,
    )
    assert event.jellyfin_media_id == "d4e5f60718293a4b5c6d7e8f9a0b1c2d"
    assert (event.request_id, event.requested_by, event.seasons) == (43, "jonas", (1, 2))
    assert (event.issue_id, event.issue_type, event.comment) == (None, None, None)


def test_a_film_that_has_arrived() -> None:
    sent = fill_template(
        template(),
        {
            "notification_type": "MEDIA_AVAILABLE",
            "subject": "Dune (2021)",
            "media_type": "movie",
            "media_tmdbid": "438631",
            "media_imdbid": "tt1160419",
            "media_status": "AVAILABLE",
            "media_status4k": "PARTIALLY_AVAILABLE",
            "request_id": "38",
            "requestedBy_username": "mara",
        },
        sections={"media", "request"},
    )

    event = portal().parse_webhook(sent)

    assert event.type is WebhookEventType.MEDIA_AVAILABLE
    assert (event.kind, event.tmdb_id, event.tvdb_id) == (TitleKind.MOVIE, 438631, None)
    assert event.media_status is MediaStatus.AVAILABLE
    assert event.media_status_4k is MediaStatus.PARTIALLY_AVAILABLE
    assert event.media_status.in_library
    assert event.seasons == ()
    assert event.jellyfin_media_id is None


def test_jellyseerr_2_sends_less() -> None:
    """Variables an older Seerr does not know arrive as they are written in the template."""
    sent = fill_template(
        template(),
        {**REQUEST_PENDING, "media_status": "BLACKLISTED"},
        sections={"media", "request"},
        known=VARIABLES_UNTIL_3_1,
    )
    assert sent["media"]["imdbId"] == "{{media_imdbid}}"

    event = portal().parse_webhook(sent)

    assert (event.imdb_id, event.jellyfin_media_id) == (None, None)
    assert (event.tmdb_id, event.request_id) == (95396, 43)
    assert event.media_status is MediaStatus.BLOCKLISTED


def test_a_problem_with_one_episode_and_a_comment() -> None:
    sent = fill_template(
        template(),
        {
            "notification_type": "ISSUE_COMMENT",
            "subject": "Severance (2022)",
            "message": "Die deutschen Untertitel fehlen ab Folge 4.",
            "media_type": "tv",
            "media_tmdbid": "95396",
            "media_tvdbid": "371980",
            "media_status": "PARTIALLY_AVAILABLE",
            "media_status4k": "UNKNOWN",
            "issue_id": "5",
            "issue_type": "SUBTITLES",
            "issue_status": "OPEN",
            "reportedBy_username": "mara",
            "comment_message": "Ich sehe es mir an.",
            "commentedBy_username": "Admin",
        },
        sections={"media", "issue", "comment"},
        extra=[
            {"name": "Affected Season", "value": "2"},
            {"name": "Affected Episode", "value": "4"},
        ],
    )

    event = portal().parse_webhook(sent)

    assert event.type is WebhookEventType.ISSUE_COMMENT
    assert (event.issue_id, event.issue_type, event.issue_status) == (
        5,
        IssueType.SUBTITLES,
        IssueStatus.OPEN,
    )
    assert (event.issue_season, event.issue_episode) == (2, 4)
    assert (event.reported_by, event.comment, event.commented_by) == (
        "mara",
        "Ich sehe es mir an.",
        "Admin",
    )
    assert (event.request_id, event.requested_by) == (None, None)


def test_the_test_message_of_seerr_carries_no_title() -> None:
    sent = fill_template(
        template(),
        {
            "notification_type": "TEST_NOTIFICATION",
            "subject": "Test Notification",
            "message": "Check check, 1, 2, 3. Are we coming in clear?",
        },
        sections=set(),
    )
    assert sent["media"] is None

    event = portal().parse_webhook(sent)

    assert event.type is WebhookEventType.TEST_NOTIFICATION
    assert (event.kind, event.tmdb_id, event.request_id) == (None, None, None)
    assert event.subject == "Test Notification"


def test_an_event_filmarr_does_not_know(caplog: pytest.LogCaptureFixture) -> None:
    sent = fill_template(template(), {"notification_type": "MEDIA_REMOVED"}, sections={"media"})

    with caplog.at_level(logging.WARNING, logger="filmarr.integrations.portal.seerr"):
        event = portal().parse_webhook(sent)

    assert event.type is WebhookEventType.UNKNOWN
    assert "sent an event Filmarr does not know: media_removed" in caplog.text


@pytest.mark.parametrize(
    "payload",
    [
        None,
        ["filmarr", 1],
        "filmarr",
        {"notification_type": "MEDIA_PENDING", "subject": "Dune (2021)"},
        {"filmarr": "1", "notification_type": "MEDIA_PENDING"},
        {"filmarr": True, "notification_type": "MEDIA_PENDING"},
        {"filmarr": 2, "notification_type": "MEDIA_PENDING"},
    ],
)
def test_a_message_not_made_with_filmarrs_template_is_refused(payload: object) -> None:
    with pytest.raises(IntegrationResponseError) as error:
        portal().parse_webhook(payload)

    assert str(error.value) == "Seerr: the message was not made with Filmarr's webhook template"


def test_values_that_are_no_numbers_are_left_out() -> None:
    sent = fill_template(
        template(),
        {
            **REQUEST_PENDING,
            "media_tmdbid": "abc",
            "request_id": "-3",
            "media_status": "SOMETHING_NEW",
        },
        sections={"media", "request"},
        extra=[{"name": "Requested Seasons", "value": "1, x, 3"}, {"name": "", "value": "7"}],
    )

    event = portal().parse_webhook(sent)

    assert (event.tmdb_id, event.request_id, event.media_status) == (None, None, None)
    assert event.seasons == (1, 3)


# ------------------------------------------------------------------------- setting it up


async def test_setting_up_the_webhook_in_seerr_3() -> None:
    seerr, settings = webhook_seerr()

    async with seerr.portal() as filmarr:
        state = await filmarr.install_webhook(HERE, authorization=TOKEN)

    assert state.installed
    assert seerr.asked == [f"GET {WEBHOOK}", "GET /status", f"POST {WEBHOOK}", f"GET {WEBHOOK}"]
    (sent,) = settings.posts
    assert sent["enabled"] is True
    assert sent["types"] == WEBHOOK_EVENTS
    assert sent["embedPoster"] is True  # what Seerr had stays as it was
    assert sent["options"]["webhookUrl"] == HERE
    assert sent["options"]["authHeader"] == TOKEN.get_secret_value()
    assert sent["options"]["customHeaders"] == []
    assert sent["options"]["supportVariables"] is False
    # Seerr 3.3 and newer encode the template themselves.
    assert json.loads(sent["options"]["jsonPayload"]) == template()
    assert settings.will_send() == template()
    assert (settings.enabled, settings.types) == (True, WEBHOOK_EVENTS)


async def test_setting_up_the_webhook_in_jellyseerr_2() -> None:
    seerr, settings = webhook_seerr(
        version="2.7.3", stringifies=False, initial=fixture("webhook_settings_jellyseerr")
    )

    async with seerr.portal() as filmarr:
        state = await filmarr.install_webhook(HERE)

    assert state.installed
    assert len(settings.posts) == 1
    # Older versions want the text of the template encoded once more by the client.
    assert json.loads(json.loads(settings.posts[0]["options"]["jsonPayload"])) == template()
    assert settings.posts[0]["options"]["authHeader"] == ""
    assert "customHeaders" not in settings.posts[0]["options"]
    assert settings.will_send() == template()


@pytest.mark.parametrize(
    ("version", "stringifies"),
    [("3.5.2", False), ("3.2.0", True), ("develop-0a1b2c3", False)],
)
async def test_when_the_version_says_too_little_seerr_is_read_back(
    version: str, stringifies: bool
) -> None:
    """A build without a number, or one that behaves like another version: the first form
    leaves something Seerr cannot send, so the other one is written."""
    seerr, settings = webhook_seerr(version=version, stringifies=stringifies)

    async with seerr.portal() as filmarr:
        state = await filmarr.install_webhook(HERE)

    assert state.installed
    assert len(settings.posts) == 2
    assert settings.will_send() == template()


async def test_seerr_that_keeps_the_template_in_neither_form() -> None:
    seerr, _ = webhook_seerr()
    seerr.on(
        "POST",
        WEBHOOK,
        lambda request: httpx.Response(200, json={}),  # takes it and keeps nothing
    )

    async with seerr.portal() as filmarr:
        with pytest.raises(IntegrationResponseError) as error:
            await filmarr.install_webhook(HERE)

    assert str(error.value) == "Seerr: did not keep the webhook template the way it was sent"
    assert len(seerr.called("POST", WEBHOOK)) == 2


async def test_a_webhook_used_for_something_else_is_not_taken_over() -> None:
    elsewhere = "https://hooks.example.test/notify/abc?token=hook-secret-0123456789"
    seerr, settings = webhook_seerr(initial=configured(elsewhere))

    async with seerr.portal() as filmarr:
        with pytest.raises(PortalRefusedError) as error:
            await filmarr.install_webhook(HERE)

    assert error.value.reason is RefusalReason.WEBHOOK_IN_USE
    assert str(error.value) == (
        "Seerr: the webhook is already used for something else (it calls hooks.example.test)"
    )
    assert settings.posts == []


async def test_a_switched_off_webhook_for_something_else_is_not_taken_over_either() -> None:
    seerr, settings = webhook_seerr(
        initial=configured("https://hooks.example.test/notify", enabled=False)
    )

    async with seerr.portal() as filmarr:
        with pytest.raises(PortalRefusedError):
            await filmarr.install_webhook(HERE)

    assert settings.posts == []


async def test_taking_the_webhook_over_when_asked_to() -> None:
    seerr, settings = webhook_seerr(
        initial=configured("https://hooks.example.test/notify", auth="Basic aG9vazpob29r")
    )

    async with seerr.portal() as filmarr:
        state = await filmarr.install_webhook(HERE, authorization=TOKEN, replace=True)

    assert state.installed
    assert settings.options["webhookUrl"] == HERE
    assert settings.options["authHeader"] == TOKEN.get_secret_value()


async def test_setting_it_up_again_needs_no_permission() -> None:
    seerr, settings = webhook_seerr(initial=configured(f"{HERE}/", auth="Bearer old-token-0123"))

    async with seerr.portal() as filmarr:
        state = await filmarr.install_webhook(HERE, authorization=TOKEN)

    assert state.installed
    assert len(settings.posts) == 1


async def test_what_filmarr_sees_of_the_webhook() -> None:
    seerr, _ = webhook_seerr()

    async with seerr.portal() as filmarr:
        fresh = await filmarr.get_webhook(HERE)
        await filmarr.install_webhook(HERE, authorization=TOKEN)
        right = await filmarr.get_webhook(HERE, authorization=TOKEN)
        other_token = await filmarr.get_webhook(HERE, authorization=SecretStr("Bearer other"))
        no_token = await filmarr.get_webhook(HERE)
        other_address = await filmarr.get_webhook("https://filmarr.example.test/other")

    # A fresh Seerr: switched off, no address, Seerr's own template, no events.
    assert fresh.model_dump() == {
        "enabled": False,
        "points_here": False,
        "other_target": None,
        "template_current": False,
        "events_complete": False,
        "authorization_current": True,
    }
    assert not fresh.installed
    assert right.installed
    assert (other_token.authorization_current, other_token.installed) == (False, False)
    assert (no_token.authorization_current, no_token.installed) == (False, False)
    assert (other_address.points_here, other_address.other_target) == (
        False,
        "filmarr.example.test",
    )
    # Reading changes nothing.
    assert len(seerr.called("POST", WEBHOOK)) == 1


async def test_events_switched_off_in_seerr_are_noticed() -> None:
    seerr, settings = webhook_seerr()

    async with seerr.portal() as filmarr:
        await filmarr.install_webhook(HERE)
        settings.top["types"] = WEBHOOK_EVENTS & ~8  # somebody unticked "available"
        state = await filmarr.get_webhook(HERE)

    assert (state.events_complete, state.installed) == (False, False)


async def test_removing_the_webhook() -> None:
    seerr, settings = webhook_seerr()

    async with seerr.portal() as filmarr:
        await filmarr.install_webhook(HERE, authorization=TOKEN)
        removed = await filmarr.remove_webhook(HERE)
        again = await filmarr.remove_webhook(HERE)
        state = await filmarr.get_webhook(HERE)

    assert (removed, again) == (True, False)
    assert settings.enabled is False
    assert settings.options["webhookUrl"] == ""
    assert settings.options["authHeader"] == ""
    assert len(settings.posts) == 2
    assert not state.installed


async def test_a_webhook_for_something_else_is_left_alone_when_removing() -> None:
    seerr, settings = webhook_seerr(initial=configured("https://hooks.example.test/notify"))

    async with seerr.portal() as filmarr:
        assert await filmarr.remove_webhook(HERE) is False

    assert settings.posts == []
    assert settings.options["webhookUrl"] == "https://hooks.example.test/notify"


async def test_what_seerr_sends_after_the_setup_is_understood() -> None:
    """From the setup to a message: Seerr fills what it stored, Filmarr reads it."""
    seerr, settings = webhook_seerr(version="3.1.0", stringifies=False)

    async with seerr.portal() as filmarr:
        await filmarr.install_webhook(HERE)
        sent = fill_template(
            settings.will_send(),
            REQUEST_PENDING,
            sections={"media", "request"},
            extra=[{"name": "Requested Seasons", "value": "2"}],
            known=VARIABLES_UNTIL_3_1,
        )
        event = filmarr.parse_webhook(sent)

    assert (event.type, event.tmdb_id, event.seasons) == (
        WebhookEventType.MEDIA_PENDING,
        95396,
        (2,),
    )


async def test_tokens_of_the_webhook_never_reach_a_log_line() -> None:
    foreign = "Basic Zm9yZWlnbi10b2tlbi0wMTIzNDU2Nzg5"
    seerr, _ = webhook_seerr(initial=configured(HERE, auth=foreign))

    async with seerr.portal() as filmarr:
        await filmarr.get_webhook(HERE)
        await filmarr.install_webhook(HERE, authorization=TOKEN)

    assert redact(f"{foreign} {TOKEN.get_secret_value()}") == "*** ***"
