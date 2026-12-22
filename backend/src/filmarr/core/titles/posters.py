"""Posters, fetched once and kept under ``/config/posters`` (FP-11.10).

The browser only ever asks Filmarr (``GET /api/v1/titles/{id}/poster``): Filmarr fetches the
picture from the image server the service named, the first time it is needed, and keeps it. A
poster from TMDB comes in the size asked for (TMDB scales it); others come as they are.
Without a poster, or while its server does not answer, the page gets a placeholder.
"""

import asyncio
import hashlib
import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

from filmarr.db.base import utcnow
from filmarr.integrations.images.base import IMAGE_TYPES, ImageFetcher

logger = logging.getLogger(__name__)

RETRY_AFTER = timedelta(hours=1)
"""A poster that could not be fetched is not asked for again before this."""


class PosterSize(StrEnum):
    SMALL = "small"
    """Lists (185 pixels wide)."""
    MEDIUM = "medium"
    """Cards (342 pixels wide)."""
    LARGE = "large"
    """The page of a title (780 pixels wide)."""


TMDB_WIDTHS = {PosterSize.SMALL: "w185", PosterSize.MEDIUM: "w342", PosterSize.LARGE: "w780"}
_TMDB = re.compile(r"^(https://image\.tmdb\.org/t/p/)[^/]+(/.+)$")


def sized_url(url: str, size: PosterSize) -> str:
    """The address of the poster in this size, where the server can scale it (TMDB)."""
    found = _TMDB.match(url)
    if found is None:
        return url
    return f"{found.group(1)}{TMDB_WIDTHS[size]}{found.group(2)}"


class PosterCache:
    """The posters on disk. One per application."""

    def __init__(
        self,
        directory: Path,
        fetcher: ImageFetcher,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.directory = directory
        self._fetcher = fetcher
        self._clock = clock
        self._locks: dict[str, asyncio.Lock] = {}
        self._failed: dict[str, datetime] = {}

    def _stem(self, url: str) -> str:
        return hashlib.sha256(url.encode()).hexdigest()[:32]

    def _stored(self, stem: str) -> Path | None:
        for extension in IMAGE_TYPES.values():
            path = self.directory / f"{stem}.{extension}"
            if path.is_file():
                return path
        return None

    async def get(self, poster_url: str | None, size: PosterSize) -> Path | None:
        """The file of the poster, fetched now if needed. ``None``: there is none."""
        if not poster_url:
            return None
        url = sized_url(poster_url, size)
        stem = self._stem(url)
        found = self._stored(stem)
        if found is not None:
            return found
        retry = self._failed.get(stem)
        if retry is not None and retry > self._clock():
            return None
        lock = self._locks.setdefault(stem, asyncio.Lock())
        async with lock:
            found = self._stored(stem)  # fetched while this one waited
            if found is not None:
                return found
            try:
                image = await self._fetcher.fetch(url)
            except Exception as error:  # any failure means "the placeholder, for now"
                logger.info("Poster not fetched (%s)", type(error).__name__)
                self._failed[stem] = self._clock() + RETRY_AFTER
                return None
            path = self.directory / f"{stem}.{IMAGE_TYPES[image.content_type]}"
            await asyncio.to_thread(_write, path, image.content)
            self._failed.pop(stem, None)
            return path


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.part")
    temporary.write_bytes(content)
    temporary.replace(path)


def placeholder(name: str, year: int | None = None) -> str:
    """An SVG in the shape of a poster with the name on it."""
    lines = _wrap(name or "?", 16)[:4]
    if year:
        lines.append(str(year))
    start = 225 - (len(lines) - 1) * 14
    text = "".join(
        f'<text x="150" y="{start + index * 28}">{_escape(line)}</text>'
        for index, line in enumerate(lines)
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 450" width="300" height="450">'
        '<rect width="300" height="450" fill="#2a2d33"/>'
        '<g fill="#c9ccd1" font-family="sans-serif" font-size="22" text-anchor="middle">'
        f"{text}</g></svg>"
    )


def _wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines or ["?"]


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )
