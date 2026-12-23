"""What "delete and search again" is about to do (``Option.REPLACE_FILE``): the file that goes
and the release that is blocked.

A search alone changes nothing while a file is there: Radarr and Sonarr reject every release
that is no upgrade. So for a report ("there is no sound") the file is deleted first, then the
release it came from is marked as failed, which puts it on the blocklist, and then the service
searches. The order matters: marking makes the service search on its own (if it is set up to
do so after a failed download), and that search would still find the old file.

Which release a file came from stands in the history of the service: the import names the file
it became and its download, and the grab of that download is the entry to mark.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from filmarr.integrations.managers.base import (
    Episode,
    HistoryEvent,
    HistoryRecord,
    MediaFile,
    Movie,
)


@dataclass(frozen=True)
class CurrentFile:
    """The file a film or an episode has now."""

    id: int
    name: str | None
    quality: str | None
    size_bytes: int
    episodes: tuple[str, ...] = ()
    """Every episode in the file, like ``S01E02``. Empty for a film."""


@dataclass(frozen=True)
class Replacement:
    file: CurrentFile | None
    """``None``: there is no file (any more), only the search is left."""
    release: str | None
    """The release the file came from, if the history of the service still knows it."""
    grab_id: int | None
    """The history entry to mark as failed. ``None``: nothing to block, because the history
    does not know the download, or because it is blocked already (``blocked``)."""
    blocked: bool = False
    episode_ids: tuple[int, ...] = ()
    """Series: what is searched, every episode of the file."""


def of_movie(movie: Movie, history: Sequence[HistoryRecord]) -> Replacement:
    file = movie.file
    return _replacement(file, _current(file), history)


def of_episode(
    episodes: Sequence[Episode], number: int, history: Sequence[HistoryRecord]
) -> Replacement | None:
    """``episodes``: the season, with files. ``None``: Sonarr does not have the episode."""
    wanted = next((e for e in episodes if e.episode_number == number), None)
    if wanted is None:
        return None
    file = wanted.file
    together = [e for e in episodes if file and e.file and e.file.id == file.id] or [wanted]
    ids = tuple(episode.id for episode in together)
    codes = tuple(f"S{e.season_number:02d}E{e.episode_number:02d}" for e in together)
    relevant = [record for record in history if record.episode_id in ids]
    return _replacement(file, _current(file, codes), relevant, ids)


def _current(file: MediaFile | None, episodes: tuple[str, ...] = ()) -> CurrentFile | None:
    if file is None:
        return None
    name = file.relative_path or file.path
    return CurrentFile(
        id=file.id,
        name=name.replace("\\", "/").rsplit("/", 1)[-1] if name else None,
        quality=file.quality.name if file.quality is not None else None,
        size_bytes=file.size_bytes,
        episodes=episodes,
    )


def _replacement(
    file: MediaFile | None,
    current: CurrentFile | None,
    history: Sequence[HistoryRecord],
    episode_ids: tuple[int, ...] = (),
) -> Replacement:
    grab = _grab_of(_import_of(file.id if file else None, history), history)
    if grab is None:
        return Replacement(current, None, None, episode_ids=episode_ids)
    blocked = any(
        record.event is HistoryEvent.FAILED
        and _same(record.download_id, grab.download_id)
        and record.date >= grab.date
        for record in history
    )
    return Replacement(
        current,
        grab.source_title,
        None if blocked else grab.id,
        blocked=blocked,
        episode_ids=episode_ids,
    )


def _import_of(file_id: int | None, history: Collection[HistoryRecord]) -> HistoryRecord | None:
    """The import that brought the file. Without a file: the last import, whose file somebody
    deleted. An import of another file says nothing about this one, so a file that was put
    into the folder by hand has none; an old entry that names no file counts as a last
    resort."""
    imports = sorted(
        (record for record in history if record.event is HistoryEvent.IMPORTED),
        key=lambda record: record.date,
        reverse=True,
    )
    if file_id is None:
        return next(iter(imports), None)
    known = next((record for record in imports if record.file_id == file_id), None)
    return known or next((record for record in imports[:1] if record.file_id is None), None)


def _grab_of(
    imported: HistoryRecord | None, history: Collection[HistoryRecord]
) -> HistoryRecord | None:
    if imported is None or not imported.download_id:
        return None
    grabs = [
        record
        for record in history
        if record.event is HistoryEvent.GRABBED
        and _same(record.download_id, imported.download_id)
        and record.date <= imported.date
    ]
    return max(grabs, key=lambda record: record.date, default=None)


def _same(one: str | None, other: str | None) -> bool:
    return bool(one and other and one.lower() == other.lower())
