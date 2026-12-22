"""HTTP helpers every adapter uses, so timeouts and error handling are the same everywhere."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from filmarr import __version__
from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationRateLimitError,
    IntegrationResponseError,
    IntegrationUnavailableError,
)
from filmarr.logging import redact

DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
USER_AGENT = f"Filmarr/{__version__}"
REFUSAL_LENGTH = 300
"""How much of a service's own words ``refusal_message`` may put into an error."""


def build_client(
    base_url: str,
    *,
    headers: Mapping[str, str] | None = None,
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Create the HTTP client for one adapter instance.

    ``transport`` exists for tests: pass an ``httpx.MockTransport`` to simulate the remote API.
    """
    return httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        headers={"User-Agent": USER_AGENT, **(headers or {})},
        timeout=timeout,
        transport=transport,
        follow_redirects=False,
    )


async def request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    system: str,
    rate_limit_message: Callable[[httpx.Response, timedelta | None], str] | None = None,
    refusal_message: Callable[[httpx.Response], str | None] | None = None,
    **kwargs: Any,
) -> httpx.Response:
    """Send a request and translate failures into ``IntegrationError`` subclasses.

    Only an answer with 2xx comes back. A redirect (3xx) is an error too: redirects are not
    followed, and the address usually leads to a login page or a proxy in front of the
    service, not to its API. Taken for an answer, a ``POST`` nobody reads the answer of would
    look like a success.

    Error messages name the system and the status only, never the URL, because URLs can carry
    API keys. ``rate_limit_message`` words the error of an HTTP 429 instead, from the answer and
    the ``Retry-After`` wait, for adapters whose system says why it refuses.
    ``refusal_message`` reads the service's own words from the other answers with 4xx (not 401,
    403 or 429), for example "This movie has already been added". They go into the error as
    ``<system>: <words> (HTTP <status>)``, cut and with every known secret masked; without
    words the message stays the plain one.
    """
    try:
        response = await client.request(method, url, **kwargs)
    except httpx.TimeoutException as exc:
        raise IntegrationUnavailableError(f"{system}: request timed out") from exc
    except httpx.TransportError as exc:
        raise IntegrationUnavailableError(f"{system}: not reachable") from exc

    status = response.status_code
    if status in (401, 403):
        raise IntegrationAuthError(f"{system}: access denied (HTTP {status})", status_code=status)
    if status == 429:
        retry_after = retry_after_header(response.headers.get("retry-after"))
        if rate_limit_message is not None:
            message = rate_limit_message(response, retry_after)
        else:
            wait = f", retry in {_minutes(retry_after)} min" if retry_after else ""
            message = f"{system}: too many requests or temporarily blocked (HTTP 429{wait})"
        raise IntegrationRateLimitError(message, status_code=status, retry_after=retry_after)
    if status >= 500:
        raise IntegrationUnavailableError(
            f"{system}: server error (HTTP {status})", status_code=status
        )
    if status >= 400:
        words = refusal_message(response) if refusal_message is not None else None
        if words:
            message = f"{system}: {_cut(redact(' '.join(words.split())))} (HTTP {status})"
        else:
            message = f"{system}: unexpected HTTP {status}"
        raise IntegrationResponseError(message, status_code=status)
    if status >= 300:
        raise IntegrationResponseError(
            f"{system}: the address redirects (HTTP {status}), check the address and the URL base",
            status_code=status,
        )
    return response


async def request_json(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    system: str,
    **kwargs: Any,
) -> Any:
    response = await request(client, method, url, system=system, **kwargs)
    try:
        return response.json()
    except ValueError as exc:
        raise IntegrationResponseError(f"{system}: response is not valid JSON") from exc


def retry_after_header(value: str | None, *, now: datetime | None = None) -> timedelta | None:
    """Read a Retry-After header: seconds or an HTTP date. ``None`` if missing or unreadable."""
    if not value or not value.strip():
        return None
    value = value.strip()
    if value.isdigit():
        return timedelta(seconds=int(value))
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(when - (now or datetime.now(UTC)), timedelta(0))


def _cut(text: str) -> str:
    if len(text) <= REFUSAL_LENGTH:
        return text
    return text[: REFUSAL_LENGTH - 1].rstrip() + "…"


def _minutes(delay: timedelta) -> int:
    return max(1, -(-int(delay.total_seconds()) // 60))
