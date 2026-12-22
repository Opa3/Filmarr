"""Posters: fetched once from a known image server, kept on disk, a placeholder otherwise."""

from pathlib import Path

import httpx
import pytest

from filmarr.core.titles.posters import PosterCache, PosterSize, placeholder, sized_url
from filmarr.integrations.base import IntegrationResponseError, IntegrationUnavailableError
from filmarr.integrations.images.base import MAX_IMAGE_BYTES
from filmarr.integrations.images.web import WebImages, is_allowed
from tests.sync.support import Clock

TMDB = "https://image.tmdb.org/t/p/original/abc123.jpg"
JPEG = b"\xff\xd8\xff\xe0 a picture"


class Server:
    """An image server that counts what it is asked for."""

    def __init__(self, *, status: int = 200, content_type: str = "image/jpeg") -> None:
        self.status = status
        self.content_type = content_type
        self.content = JPEG
        self.asked: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        return httpx.Response(
            self.status, content=self.content, headers={"Content-Type": self.content_type}
        )

    def images(self) -> WebImages:
        return WebImages(transport=httpx.MockTransport(self.handler))


# --------------------------------------------------------------------- the addresses


def test_tmdb_scales_the_poster_to_the_size_asked_for() -> None:
    assert sized_url(TMDB, PosterSize.SMALL) == "https://image.tmdb.org/t/p/w185/abc123.jpg"
    assert sized_url(TMDB, PosterSize.LARGE) == "https://image.tmdb.org/t/p/w780/abc123.jpg"
    other = "https://artworks.thetvdb.com/banners/posters/1.jpg"
    assert sized_url(other, PosterSize.SMALL) == other


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        (TMDB, True),
        ("https://artworks.thetvdb.com/banners/posters/1.jpg", True),
        ("https://assets.fanart.tv/fanart/movies/1/poster.jpg", True),
        ("http://image.tmdb.org/t/p/original/abc123.jpg", False),
        ("https://radarr.example.org/MediaCover/1/poster.jpg", False),
        ("https://image.tmdb.org.evil.example/t/p/original/abc123.jpg", False),
        ("file:///etc/passwd", False),
    ],
)
def test_only_known_image_servers_over_https(url: str, allowed: bool) -> None:
    assert is_allowed(url) is allowed


# ------------------------------------------------------------------------ fetching


async def test_a_picture_is_fetched() -> None:
    server = Server()
    images = server.images()
    image = await images.fetch(TMDB)
    await images.aclose()
    assert (image.content, image.content_type) == (JPEG, "image/jpeg")


async def test_an_address_of_another_server_is_not_fetched() -> None:
    server = Server()
    images = server.images()
    with pytest.raises(ValueError, match="image server"):
        await images.fetch("https://radarr.example.org/MediaCover/1/poster.jpg")
    await images.aclose()
    assert server.asked == []


@pytest.mark.parametrize(
    ("server", "message"),
    [
        (Server(status=404), "HTTP 404"),
        (Server(content_type="text/html"), "not a picture"),
    ],
)
async def test_what_is_no_picture_is_refused(server: Server, message: str) -> None:
    images = server.images()
    with pytest.raises(IntegrationResponseError, match=message):
        await images.fetch(TMDB)
    await images.aclose()


async def test_a_picture_that_is_too_large_is_refused() -> None:
    server = Server()
    server.content = b"x" * (MAX_IMAGE_BYTES + 1)
    images = server.images()
    with pytest.raises(IntegrationResponseError, match="too large"):
        await images.fetch(TMDB)
    await images.aclose()


async def test_an_unreachable_server_is_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    images = WebImages(transport=httpx.MockTransport(refuse))
    with pytest.raises(IntegrationUnavailableError):
        await images.fetch(TMDB)
    await images.aclose()


# -------------------------------------------------------------------------- the store


async def test_a_poster_is_fetched_once_and_kept(tmp_path: Path) -> None:
    server = Server()
    cache = PosterCache(tmp_path / "posters", server.images())

    first = await cache.get(TMDB, PosterSize.MEDIUM)
    second = await cache.get(TMDB, PosterSize.MEDIUM)

    assert first is not None and first == second
    assert first.suffix == ".jpg" and first.read_bytes() == JPEG
    assert server.asked == ["https://image.tmdb.org/t/p/w342/abc123.jpg"]
    assert not list((tmp_path / "posters").glob("*.part"))

    # Another size is another picture.
    await cache.get(TMDB, PosterSize.SMALL)
    assert len(server.asked) == 2


async def test_without_a_poster_there_is_nothing_to_fetch(tmp_path: Path) -> None:
    server = Server()
    cache = PosterCache(tmp_path, server.images())
    assert await cache.get(None, PosterSize.SMALL) is None
    assert server.asked == []


async def test_a_failed_poster_is_asked_for_again_an_hour_later(tmp_path: Path) -> None:
    server = Server(status=503)
    clock = Clock()
    cache = PosterCache(tmp_path, server.images(), clock=clock)

    assert await cache.get(TMDB, PosterSize.SMALL) is None
    assert await cache.get(TMDB, PosterSize.SMALL) is None
    assert len(server.asked) == 1

    server.status = 200
    clock.advance(minutes=59)
    assert await cache.get(TMDB, PosterSize.SMALL) is None
    clock.advance(minutes=2)
    assert await cache.get(TMDB, PosterSize.SMALL) is not None
    assert len(server.asked) == 2


def test_the_placeholder_carries_the_name_safely() -> None:
    svg = placeholder('Tom & Jerry <script>alert("x")</script>', 1940)
    assert svg.startswith("<svg ") and svg.endswith("</svg>")
    assert "<script>" not in svg
    assert "Tom &amp; Jerry" in svg and "&lt;script&gt;" in svg
    assert ">1940<" in svg
    assert ">?<" in placeholder("")
