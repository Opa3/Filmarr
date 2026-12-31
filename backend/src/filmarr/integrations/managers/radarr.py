"""Radarr adapter: the films of one Radarr instance.

Everything Radarr shares with Sonarr is in ``arr.py``. Here are the films themselves, the
calls that take a film, and the words Radarr uses where Sonarr has others.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, ClassVar

import httpx

from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.managers.arr import (
    COMMON_WEBHOOK_EVENTS,
    COMMON_WEBHOOK_FLAGS,
    ArrAdapter,
    Dialect,
    Json,
    boolean,
    flag,
    import_file_json,
    iso,
    maybe,
    moment,
    number,
    numbers,
    obj,
    parse_import_candidate,
    parse_media_file,
    parse_webhook_event,
    poster_url,
    text,
    word,
)
from filmarr.integrations.managers.base import (
    Command,
    HistoryEvent,
    HistoryRecord,
    ImportCandidate,
    ImportChoice,
    Movie,
    MovieStatus,
    Page,
    Release,
    WebhookEvent,
    WebhookEventKind,
)


def parse_movie(raw: Json) -> Movie:
    """A film of the library or a hit of the lookup (then ``id`` is 0 in the answer)."""
    title = text(raw.get("title"))
    if title is None:
        raise ValueError("movie without title")
    size = number(raw.get("sizeOnDisk"))
    if size is None:
        size = number(obj(raw.get("statistics")).get("sizeOnDisk"))
    return Movie(
        id=number(raw.get("id")) or None,
        tmdb_id=number(raw.get("tmdbId")) or None,
        imdb_id=text(raw.get("imdbId")),
        title=title,
        original_title=text(raw.get("originalTitle")),
        year=number(raw.get("year")) or None,
        monitored=flag(raw.get("monitored")),
        status=word(MovieStatus, raw.get("status")) or MovieStatus.TBA,
        minimum_availability=word(MovieStatus, raw.get("minimumAvailability")),
        is_available=flag(raw.get("isAvailable")),
        in_cinemas=moment(raw.get("inCinemas")),
        digital_release=moment(raw.get("digitalRelease")),
        physical_release=moment(raw.get("physicalRelease")),
        has_file=flag(raw.get("hasFile")),
        file=parse_media_file(raw.get("movieFile")),
        size_on_disk_bytes=size or 0,
        quality_profile_id=number(raw.get("qualityProfileId")) or None,
        path=text(raw.get("path")),
        root_folder_path=text(raw.get("rootFolderPath")),
        added_at=moment(raw.get("added")),
        poster_url=poster_url(raw),
        tags=numbers(raw.get("tags")),
    )


class Radarr(ArrAdapter):
    """Implements ``MovieManager`` for one Radarr instance."""

    kind: ClassVar[ServiceKind] = ServiceKind.RADARR
    dialect: ClassVar[Dialect] = Dialect(
        app_name="Radarr",
        category_prefix="movie",
        unknown_items_parameter="includeUnknownMovieItems",
        history_events={
            HistoryEvent.GRABBED: ("grabbed", 1),
            HistoryEvent.IMPORTED: ("downloadFolderImported", 3),
            HistoryEvent.FAILED: ("downloadFailed", 4),
            HistoryEvent.FILE_DELETED: ("movieFileDeleted", 6),
            HistoryEvent.FOLDER_IMPORTED: ("movieFolderImported", 7),
            HistoryEvent.FILE_RENAMED: ("movieFileRenamed", 8),
            HistoryEvent.IGNORED: ("downloadIgnored", 9),
        },
        missing_search="MissingMoviesSearch",
        cutoff_search="CutoffUnmetMoviesSearch",
        rescan_command="RescanMovie",
        rescan_parameter="movieId",
        file_resource="moviefile",
        webhook_events={
            **COMMON_WEBHOOK_EVENTS,
            "movieadded": WebhookEventKind.TITLE_ADDED,
            "moviedelete": WebhookEventKind.TITLE_DELETED,
            "moviefiledelete": WebhookEventKind.FILE_DELETED,
        },
        webhook_flags={
            **COMMON_WEBHOOK_FLAGS,
            WebhookEventKind.TITLE_ADDED: ("onMovieAdded",),
            WebhookEventKind.TITLE_DELETED: ("onMovieDelete",),
            WebhookEventKind.FILE_DELETED: ("onMovieFileDelete", "onMovieFileDeleteForUpgrade"),
        },
    )

    # -------------------------------------------------------------------------- films

    async def movies(self) -> list[Movie]:
        return await self._many(parse_movie, "/movie", what="movies", slow=True)

    async def movie(self, movie_id: int) -> Movie:
        return await self._one(parse_movie, "GET", f"/movie/{movie_id}", what="movie")

    async def movie_by_tmdb(self, tmdb_id: int) -> Movie | None:
        found = await self._many(parse_movie, "/movie", what="movies", params={"tmdbId": tmdb_id})
        return found[0] if found else None

    async def history_for_movie(
        self, movie_id: int, *, event: HistoryEvent | None = None
    ) -> list[HistoryRecord]:
        return await self._many(
            self._history_record,
            "/history/movie",
            what="history",
            params={"movieId": movie_id, "eventType": self._event_number(event)},
        )

    # ------------------------------------------------------------- wanted and calendar

    async def missing(self, *, page: int = 1, page_size: int = 50) -> Page[Movie]:
        return await self._paged(
            parse_movie,
            "/wanted/missing",
            what="missing movies",
            page=page,
            page_size=page_size,
            params={"monitored": boolean(True)},
        )

    async def cutoff_unmet(self, *, page: int = 1, page_size: int = 50) -> Page[Movie]:
        return await self._paged(
            parse_movie,
            "/wanted/cutoff",
            what="movies below the cutoff",
            page=page,
            page_size=page_size,
            params={"monitored": boolean(True)},
        )

    async def calendar(
        self, start: datetime, end: datetime, *, include_unmonitored: bool = False
    ) -> list[Movie]:
        return await self._many(
            parse_movie,
            "/calendar",
            what="calendar",
            params={
                "start": iso(start),
                "end": iso(end),
                "unmonitored": boolean(include_unmonitored),
            },
        )

    # -------------------------------------------------------------- search and releases

    async def search_movies(self, movie_ids: Sequence[int]) -> Command:
        if not movie_ids:
            raise ValueError("a search needs at least one film")
        return await self._start("MoviesSearch", movieIds=list(movie_ids))

    async def releases(self, movie_id: int) -> list[Release]:
        return await self._releases(movieId=movie_id)

    async def grab(
        self,
        guid: str,
        indexer_id: int,
        *,
        download_client_id: int | None = None,
        movie_id: int | None = None,
    ) -> None:
        await self._grab(guid, indexer_id, download_client_id, movieId=movie_id)

    # ------------------------------------------------------------- adding and changing

    async def lookup(self, term: str) -> list[Movie]:
        return await self._many(
            parse_movie, "/movie/lookup", what="lookup", params={"term": term}, slow=True
        )

    async def add_movie(
        self,
        tmdb_id: int,
        *,
        quality_profile_id: int,
        root_folder_path: str,
        monitored: bool = True,
        minimum_availability: MovieStatus = MovieStatus.RELEASED,
        search: bool = False,
        tags: Sequence[int] = (),
    ) -> Movie:
        # Radarr fetches title, year and the rest itself: the TMDB number is all it needs.
        body = {
            "tmdbId": tmdb_id,
            "qualityProfileId": quality_profile_id,
            "rootFolderPath": root_folder_path,
            "monitored": monitored,
            "minimumAvailability": minimum_availability.value,
            "tags": list(tags),
            "addOptions": {
                "monitor": "movieOnly" if monitored else "none",
                "searchForMovie": search,
            },
        }
        return await self._one(parse_movie, "POST", "/movie", what="movie", json=body, slow=True)

    async def set_monitored(self, movie_ids: Sequence[int], *, monitored: bool) -> None:
        if not movie_ids:
            raise ValueError("changing the monitoring needs at least one film")
        await self._call(
            "PUT", "/movie/editor", json={"movieIds": list(movie_ids), "monitored": monitored}
        )

    async def set_quality_profile(self, movie_ids: Sequence[int], profile_id: int) -> None:
        if not movie_ids:
            raise ValueError("changing the quality profile needs at least one film")
        await self._call(
            "PUT",
            "/movie/editor",
            json={"movieIds": list(movie_ids), "qualityProfileId": profile_id},
        )

    async def delete_movie(
        self, movie_id: int, *, delete_files: bool, add_exclusion: bool = False
    ) -> None:
        # Both switches are sent, so nothing depends on what Radarr assumes.
        await self._call(
            "DELETE",
            f"/movie/{movie_id}",
            params={
                "deleteFiles": boolean(delete_files),
                "addImportExclusion": boolean(add_exclusion),
            },
        )

    async def delete_movie_file(self, file_id: int) -> None:
        await self._call("DELETE", f"/moviefile/{file_id}", slow=True)

    # ------------------------------------------------------------------ manual import

    def _import_candidate(self, raw: Json) -> ImportCandidate:
        return parse_import_candidate(raw, movie=maybe(parse_movie, raw.get("movie")))

    def _import_file(self, choice: ImportChoice) -> dict[str, Any]:
        if choice.movie_id is None:
            raise ValueError(f"{choice.path}: no film chosen for the import")
        return {**import_file_json(choice), "movieId": choice.movie_id}


def parse_webhook(payload: Mapping[str, Any]) -> WebhookEvent:
    """Read the body of a webhook call of Radarr. Raises ``ValueError`` when it is no object."""
    return parse_webhook_event(payload, Radarr.dialect.webhook_events)


def build(config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> Radarr:
    return Radarr(config, transport=transport)
