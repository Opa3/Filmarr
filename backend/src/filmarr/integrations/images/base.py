"""What Filmarr needs to fetch a poster: the bytes behind a public address."""

from dataclasses import dataclass
from typing import Protocol

MAX_IMAGE_BYTES = 10 * 1024 * 1024
"""A poster larger than this is refused."""

IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
"""The kinds of picture Filmarr keeps, with the file extension of each."""


@dataclass(frozen=True)
class FetchedImage:
    content: bytes
    content_type: str
    """One of ``IMAGE_TYPES``."""


class ImageFetcher(Protocol):
    async def fetch(self, url: str) -> FetchedImage:
        """The picture at ``url``. Raises the errors of ``integrations.base``; an address that
        is not on a known image server raises ``ValueError`` without asking anyone."""
        ...

    async def aclose(self) -> None: ...
