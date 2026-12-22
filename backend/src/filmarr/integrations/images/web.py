"""Posters from TMDB, TheTVDB and fanart.tv, the image servers Radarr, Sonarr and Seerr link to.

Only these servers and only HTTPS: the address comes from a service, and Filmarr does not
fetch whatever a service names. No redirects, at most ``MAX_IMAGE_BYTES``.
"""

from urllib.parse import urlsplit

import httpx

from filmarr.integrations.base import IntegrationResponseError, IntegrationUnavailableError
from filmarr.integrations.http import build_client

from .base import IMAGE_TYPES, MAX_IMAGE_BYTES, FetchedImage

IMAGE_HOSTS = frozenset(
    {
        "image.tmdb.org",
        "artworks.thetvdb.com",
        "thetvdb.com",
        "www.thetvdb.com",
        "assets.fanart.tv",
    }
)

SYSTEM = "image server"


def is_allowed(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "") in IMAGE_HOSTS


class WebImages:
    """Fetches posters. One per application, closed with ``aclose``."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = build_client("", transport=transport)

    async def fetch(self, url: str) -> FetchedImage:
        if not is_allowed(url):
            raise ValueError("not an address of a known image server")
        try:
            async with self._client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise IntegrationResponseError(
                        f"{SYSTEM}: HTTP {response.status_code}", status_code=response.status_code
                    )
                content_type = response.headers.get("content-type", "").split(";")[0].strip()
                if content_type not in IMAGE_TYPES:
                    raise IntegrationResponseError(f"{SYSTEM}: not a picture ({content_type})")
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_IMAGE_BYTES:
                        raise IntegrationResponseError(f"{SYSTEM}: the picture is too large")
                    chunks.append(chunk)
        except httpx.TimeoutException as error:
            raise IntegrationUnavailableError(f"{SYSTEM}: request timed out") from error
        except httpx.HTTPError as error:
            raise IntegrationUnavailableError(f"{SYSTEM}: {type(error).__name__}") from error
        return FetchedImage(b"".join(chunks), content_type)

    async def aclose(self) -> None:
        await self._client.aclose()
