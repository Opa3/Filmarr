"""The webhook of the chat agent (integrations/notify/hermes.py): signed like Hermes' "generic
V2" routes want it."""

import hashlib
import hmac
import logging

import httpx
import pytest

from filmarr.integrations.base import IntegrationResponseError
from filmarr.integrations.notify.hermes import HermesWebhook, sign
from filmarr.logging import redact

SECRET = "route-secret-0123456789abcdef"
URL = "http://hermes:8644/webhooks/filmarr"


def test_the_signature_is_the_hmac_of_timestamp_dot_body() -> None:
    body = b'{"text":"Dune ist da"}'

    expected = hmac.new(SECRET.encode(), b"1796904540." + body, hashlib.sha256).hexdigest()

    assert sign(SECRET, "1796904540", body) == expected


async def test_a_report_goes_out_as_json_with_timestamp_signature_and_id() -> None:
    sent: list[httpx.Request] = []

    def hermes(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(202, json={"status": "accepted"})

    async with HermesWebhook(
        URL, SECRET, transport=httpx.MockTransport(hermes), clock=lambda: 1796904540.7
    ) as webhook:
        await webhook.post({"text": "„Dune“ ist da", "kind": "available"}, delivery_id="e-7")
        await webhook.post({"text": "Test"})

    first, second = sent
    assert first.method == "POST"
    assert str(first.url) == URL
    assert first.content == '{"text":"„Dune“ ist da","kind":"available"}'.encode()
    assert first.headers["Content-Type"] == "application/json"
    assert first.headers["X-Webhook-Timestamp"] == "1796904540"
    assert first.headers["X-Webhook-Signature-V2"] == sign(SECRET, "1796904540", first.content)
    assert first.headers["X-Request-ID"] == "e-7"
    assert "X-Request-ID" not in second.headers


async def test_a_refused_report_raises_and_the_secret_stays_out_of_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    refuse = httpx.MockTransport(lambda request: httpx.Response(404, json={"error": "nope"}))

    with caplog.at_level(logging.DEBUG):
        async with HermesWebhook(URL, SECRET, transport=refuse) as webhook:
            with pytest.raises(IntegrationResponseError) as raised:
                await webhook.post({"text": "x"})

    assert raised.value.status_code == 404
    assert SECRET not in caplog.text
    # Registered as a secret: the log handlers write it as "***".
    assert redact(f"route {SECRET}") == "route ***"
