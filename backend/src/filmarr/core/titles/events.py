"""What happens to a title goes into the history, each step exactly once (FP-11.8).

Events come from the sync only, never straight from a webhook: a webhook only makes the sync
look sooner. A change is noticed once, by comparing with the rows Filmarr holds, so the same
step reported by webhook and sync is written once. Steps read from the history of Radarr and
Sonarr (grabbed, imported, failed) are written once per title and download: a season pack has
one entry per episode there, and its episodes may arrive in different runs.

The first run of a source only learns what is there and writes nothing (``SyncState``), so a
new Filmarr does not report the whole library as news.

The list of events with the fields of ``data`` is in ``docs/datenmodell.md``. ``message`` is
the German sentence, ``data`` holds what another language or Hermes needs.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.events import record
from filmarr.db.models.events import Event
from filmarr.db.models.titles import Title, TitleKind

TITLE_ADDED = "title.added"
TITLE_REMOVED = "title.removed"
REQUEST_CREATED = "request.created"
REQUEST_APPROVED = "request.approved"
REQUEST_DECLINED = "request.declined"
REQUEST_FAILED = "request.failed"
RELEASE_GRABBED = "release.grabbed"
DOWNLOAD_FAILED = "download.failed"
TITLE_IMPORTED = "title.imported"
TITLE_AVAILABLE = "title.available"
SUBTITLES_COMPLETE = "subtitles.complete"

EVENT_TYPES = (
    TITLE_ADDED,
    TITLE_REMOVED,
    REQUEST_CREATED,
    REQUEST_APPROVED,
    REQUEST_DECLINED,
    REQUEST_FAILED,
    RELEASE_GRABBED,
    DOWNLOAD_FAILED,
    TITLE_IMPORTED,
    TITLE_AVAILABLE,
    SUBTITLES_COMPLETE,
)
"""All events of this area, in the order a title usually goes through them."""


def display_name(title: Title) -> str:
    if title.name:
        return title.name
    word = "Film" if title.kind is TitleKind.MOVIE else "Serie"
    number = title.tmdb_id or title.tvdb_id or title.imdb_id or title.id
    return f"{word} {number}"


def title_data(title: Title) -> dict[str, Any]:
    """What every event of a title carries in ``data``."""
    return {
        "kind": title.kind.value,
        "name": display_name(title),
        "year": title.year,
        "tmdb_id": title.tmdb_id,
        "tvdb_id": title.tvdb_id,
        "imdb_id": title.imdb_id,
    }


def episodes_text(seasons: Sequence[int], episodes: int) -> str:
    """``3 Folgen (Staffel 2)``, ``Staffel 1 und 2``."""
    numbers = sorted(set(seasons))
    season_text = ""
    if numbers:
        listed = ", ".join(str(number) for number in numbers[:-1])
        last = str(numbers[-1])
        season_text = f"Staffel {listed} und {last}" if listed else f"Staffel {last}"
    if episodes > 1:
        return f"{episodes} Folgen ({season_text})" if season_text else f"{episodes} Folgen"
    if episodes == 1:
        return f"1 Folge ({season_text})" if season_text else "1 Folge"
    return season_text


def happened_at(reported: datetime | None, now: datetime) -> datetime:
    """The time a service gives for a step, unless it has none or lies in the future."""
    return reported if reported is not None and reported <= now else now


def write(
    session: AsyncSession,
    title: Title,
    event_type: str,
    message: str,
    *,
    occurred_at: datetime,
    data: dict[str, Any] | None = None,
    connection_id: int | None = None,
) -> Event:
    """``occurred_at``: when it happened as far as the service says, else the time of the run
    that noticed it."""
    return record(
        session,
        event_type,
        message,
        data={**title_data(title), **(data or {})},
        connection_id=connection_id,
        title_id=title.id,
        occurred_at=occurred_at,
    )


async def already_written(
    session: AsyncSession, event_type: str, title_id: int, download_id: str
) -> bool:
    """Whether this step of this download of this title is in the history already."""
    found = await session.scalar(
        select(func.count())
        .select_from(Event)
        .where(
            Event.event_type == event_type,
            Event.title_id == title_id,
            func.json_extract(Event.data, "$.download_id") == download_id,
        )
    )
    return bool(found)
