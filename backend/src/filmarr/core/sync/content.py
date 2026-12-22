"""What a download holds, as far as it tells a film or series from something else.

Radarr and Sonarr import video. A download whose files are audio or books and none of them
video (an audiobook, an e-book) is never a film or a series, whatever category it was put in
and however it is named. The sync uses that to tell the audiobooks of AudioARR from real
imports in a client that is shared (``downloads.py``, ``foreign.py``).

The rule is made to err on the side of showing: a single video file, or no file that is
clearly audio or a book, and the download counts as a possible film.
"""

from collections.abc import Iterable
from pathlib import PurePosixPath

VIDEO = frozenset(
    {
        # files
        "mkv", "mp4", "m4v", "avi", "mov", "wmv", "flv", "webm", "mpg", "mpeg", "ogv", "3gp",
        "divx", "rmvb", "wtv", "ts", "m2ts", "mts", "vob", "evo", "ifo", "bup",
        # discs and images of discs
        "iso", "img", "bdmv", "mpls", "clpi",
    }
)  # fmt: skip
"""Extensions of video, and of the files of a disc. One of them: possibly a film."""

AUDIO = frozenset(
    {"m4b", "m4a", "mp3", "flac", "ogg", "opus", "aac", "wav", "wma", "aax", "aa", "aiff", "ape"}
)
BOOKS = frozenset({"epub", "mobi", "azw", "azw3", "pdf", "cbz", "cbr", "djvu", "fb2"})


def _extension(name: str) -> str:
    return PurePosixPath(name.replace("\\", "/")).suffix.lower().lstrip(".")


def holds_only_audio_or_books(names: Iterable[str]) -> bool:
    """Whether the files include audio or books and no video at all."""
    audio_or_book = False
    for name in names:
        extension = _extension(name)
        if extension in VIDEO:
            return False
        if extension in AUDIO or extension in BOOKS:
            audio_or_book = True
    return audio_or_book
