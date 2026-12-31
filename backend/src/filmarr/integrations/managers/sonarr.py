"""Sonarr adapter: the series of one Sonarr instance.

Everything Sonarr shares with Radarr is in ``arr.py``. Here are series, seasons and episodes,
the calls that take them, and the words Sonarr uses where Radarr has others.

Sonarr lists a download once per episode, in the queue and in the history. The episode comes
with each entry, the series does not: the caller knows it from ``all_series``.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, ClassVar

import httpx

from filmarr.integrations.base import ConnectionConfig, IntegrationResponseError, ServiceKind
from filmarr.integrations.managers.arr import (
    COMMON_WEBHOOK_EVENTS,
    COMMON_WEBHOOK_FLAGS,
    ArrAdapter,
    Dialect,
    Json,
    boolean,
    day,
    entry_id,
    flag,
    import_file_json,
    iso,
    maybe,
    moment,
    number,
    numbers,
    obj,
    objs,
    parse_history_record,
    parse_import_candidate,
    parse_media_file,
    parse_queue_item,
    parse_webhook_event,
    poster_url,
    text,
    word,
)
from filmarr.integrations.managers.base import (
    Command,
    Episode,
    EpisodeFile,
    HistoryEvent,
    HistoryRecord,
    ImportCandidate,
    ImportChoice,
    Page,
    QueueItem,
    Release,
    Season,
    Series,
    SeriesMonitor,
    SeriesStatus,
    SeriesType,
    WebhookEvent,
    WebhookEventKind,
)


def parse_season(raw: Json) -> Season:
    season_number = number(raw.get("seasonNumber"))
    if season_number is None:
        raise ValueError("season without number")
    statistics = obj(raw.get("statistics"))
    return Season(
        season_number=season_number,
        monitored=flag(raw.get("monitored")),
        episode_file_count=number(statistics.get("episodeFileCount")) or 0,
        episode_count=number(statistics.get("episodeCount")) or 0,
        total_episode_count=number(statistics.get("totalEpisodeCount")) or 0,
        size_on_disk_bytes=number(statistics.get("sizeOnDisk")) or 0,
        next_airing=moment(statistics.get("nextAiring")),
        previous_airing=moment(statistics.get("previousAiring")),
    )


def parse_series(raw: Json) -> Series:
    """A series of the library or a hit of the lookup (then ``id`` is 0 in the answer)."""
    title = text(raw.get("title"))
    if title is None:
        raise ValueError("series without title")
    statistics = obj(raw.get("statistics"))
    return Series(
        id=number(raw.get("id")) or None,
        tvdb_id=number(raw.get("tvdbId")) or None,
        tmdb_id=number(raw.get("tmdbId")) or None,
        imdb_id=text(raw.get("imdbId")),
        title=title,
        title_slug=text(raw.get("titleSlug")),
        year=number(raw.get("year")) or None,
        status=word(SeriesStatus, raw.get("status")) or SeriesStatus.CONTINUING,
        series_type=word(SeriesType, raw.get("seriesType")) or SeriesType.STANDARD,
        monitored=flag(raw.get("monitored")),
        seasons=tuple(
            season
            for item in objs(raw.get("seasons"))
            if (season := maybe(parse_season, item)) is not None
        ),
        episode_file_count=number(statistics.get("episodeFileCount")) or 0,
        episode_count=number(statistics.get("episodeCount")) or 0,
        total_episode_count=number(statistics.get("totalEpisodeCount")) or 0,
        size_on_disk_bytes=number(statistics.get("sizeOnDisk")) or 0,
        next_airing=moment(raw.get("nextAiring")),
        previous_airing=moment(raw.get("previousAiring")),
        quality_profile_id=number(raw.get("qualityProfileId")) or None,
        path=text(raw.get("path")),
        root_folder_path=text(raw.get("rootFolderPath")),
        added_at=moment(raw.get("added")),
        poster_url=poster_url(raw),
        tags=numbers(raw.get("tags")),
    )


def parse_episode(raw: Json) -> Episode:
    series_id = number(raw.get("seriesId"))
    season_number = number(raw.get("seasonNumber"))
    episode_number = number(raw.get("episodeNumber"))
    if series_id is None or season_number is None or episode_number is None:
        raise ValueError("episode without series, season or number")
    return Episode(
        id=entry_id(raw),
        series_id=series_id,
        tvdb_id=number(raw.get("tvdbId")) or None,
        season_number=season_number,
        episode_number=episode_number,
        absolute_episode_number=number(raw.get("absoluteEpisodeNumber")),
        title=text(raw.get("title")),
        air_date=day(raw.get("airDate")),
        air_date_utc=moment(raw.get("airDateUtc")),
        has_file=flag(raw.get("hasFile")),
        monitored=flag(raw.get("monitored")),
        file=parse_media_file(raw.get("episodeFile")),
        series=maybe(parse_series, raw.get("series")),
    )


def parse_episode_file(raw: Json) -> EpisodeFile:
    """An entry of ``/episodefile``: the file with its series and season."""
    file = parse_media_file(raw)
    series_id = number(raw.get("seriesId"))
    season_number = number(raw.get("seasonNumber"))
    if file is None or series_id is None or season_number is None:
        raise ValueError("episode file without id, series or season")
    return EpisodeFile(**dict(file), series_id=series_id, season_number=season_number)


class Sonarr(ArrAdapter):
    """Implements ``SeriesManager`` for one Sonarr instance."""

    kind: ClassVar[ServiceKind] = ServiceKind.SONARR
    dialect: ClassVar[Dialect] = Dialect(
        app_name="Sonarr",
        category_prefix="tv",
        unknown_items_parameter="includeUnknownSeriesItems",
        history_events={
            HistoryEvent.GRABBED: ("grabbed", 1),
            HistoryEvent.FOLDER_IMPORTED: ("seriesFolderImported", 2),
            HistoryEvent.IMPORTED: ("downloadFolderImported", 3),
            HistoryEvent.FAILED: ("downloadFailed", 4),
            HistoryEvent.FILE_DELETED: ("episodeFileDeleted", 5),
            HistoryEvent.FILE_RENAMED: ("episodeFileRenamed", 6),
            HistoryEvent.IGNORED: ("downloadIgnored", 7),
        },
        missing_search="MissingEpisodeSearch",
        cutoff_search="CutoffUnmetEpisodeSearch",
        rescan_command="RescanSeries",
        rescan_parameter="seriesId",
        file_resource="episodefile",
        webhook_events={
            **COMMON_WEBHOOK_EVENTS,
            "seriesadd": WebhookEventKind.TITLE_ADDED,
            "seriesdelete": WebhookEventKind.TITLE_DELETED,
            "episodefiledelete": WebhookEventKind.FILE_DELETED,
        },
        webhook_flags={
            **COMMON_WEBHOOK_FLAGS,
            WebhookEventKind.IMPORT_COMPLETE: ("onImportComplete",),
            WebhookEventKind.TITLE_ADDED: ("onSeriesAdd",),
            WebhookEventKind.TITLE_DELETED: ("onSeriesDelete",),
            WebhookEventKind.FILE_DELETED: (
                "onEpisodeFileDelete",
                "onEpisodeFileDeleteForUpgrade",
            ),
        },
        search_options={"monitored": True},
        entry_parameters={"includeEpisode": "true"},
    )

    # ------------------------------------------------------------- series and episodes

    async def all_series(self) -> list[Series]:
        return await self._many(parse_series, "/series", what="series", slow=True)

    async def series(self, series_id: int) -> Series:
        return await self._one(parse_series, "GET", f"/series/{series_id}", what="series")

    async def series_by_tvdb(self, tvdb_id: int) -> Series | None:
        found = await self._many(parse_series, "/series", what="series", params={"tvdbId": tvdb_id})
        return found[0] if found else None

    async def episode_files(self, series_id: int) -> list[EpisodeFile]:
        return await self._many(
            parse_episode_file,
            "/episodefile",
            what="episode files",
            params={"seriesId": series_id},
        )

    async def episodes(
        self, series_id: int, *, season_number: int | None = None, include_files: bool = False
    ) -> list[Episode]:
        return await self._many(
            parse_episode,
            "/episode",
            what="episodes",
            params={
                "seriesId": series_id,
                "seasonNumber": season_number,
                "includeEpisodeFile": boolean(include_files),
            },
            slow=True,
        )

    async def history_for_series(
        self,
        series_id: int,
        *,
        season_number: int | None = None,
        event: HistoryEvent | None = None,
    ) -> list[HistoryRecord]:
        return await self._many(
            self._history_record,
            "/history/series",
            what="history",
            params={
                "seriesId": series_id,
                "seasonNumber": season_number,
                "eventType": self._event_number(event),
                **self.dialect.entry_parameters,
            },
        )

    # ------------------------------------------------------------- wanted and calendar

    async def missing(self, *, page: int = 1, page_size: int = 50) -> Page[Episode]:
        return await self._paged(
            parse_episode,
            "/wanted/missing",
            what="missing episodes",
            page=page,
            page_size=page_size,
            params={"monitored": boolean(True), "includeSeries": boolean(True)},
        )

    async def cutoff_unmet(self, *, page: int = 1, page_size: int = 50) -> Page[Episode]:
        return await self._paged(
            parse_episode,
            "/wanted/cutoff",
            what="episodes below the cutoff",
            page=page,
            page_size=page_size,
            params={
                "monitored": boolean(True),
                "includeSeries": boolean(True),
                "includeEpisodeFile": boolean(True),
            },
        )

    async def calendar(
        self, start: datetime, end: datetime, *, include_unmonitored: bool = False
    ) -> list[Episode]:
        return await self._many(
            parse_episode,
            "/calendar",
            what="calendar",
            params={
                "start": iso(start),
                "end": iso(end),
                "unmonitored": boolean(include_unmonitored),
                "includeSeries": boolean(True),
            },
        )

    # -------------------------------------------------------------- search and releases

    async def search_series(self, series_id: int) -> Command:
        return await self._start("SeriesSearch", seriesId=series_id)

    async def search_season(self, series_id: int, season_number: int) -> Command:
        return await self._start("SeasonSearch", seriesId=series_id, seasonNumber=season_number)

    async def search_episodes(self, episode_ids: Sequence[int]) -> Command:
        if not episode_ids:
            raise ValueError("a search needs at least one episode")
        return await self._start("EpisodeSearch", episodeIds=list(episode_ids))

    async def releases(
        self,
        *,
        episode_id: int | None = None,
        series_id: int | None = None,
        season_number: int | None = None,
    ) -> list[Release]:
        if episode_id is not None:
            return await self._releases(episodeId=episode_id)
        if series_id is None or season_number is None:
            raise ValueError("releases need an episode, or a series together with a season")
        return await self._releases(seriesId=series_id, seasonNumber=season_number)

    async def grab(
        self,
        guid: str,
        indexer_id: int,
        *,
        download_client_id: int | None = None,
        series_id: int | None = None,
        episode_id: int | None = None,
    ) -> None:
        await self._grab(
            guid, indexer_id, download_client_id, seriesId=series_id, episodeId=episode_id
        )

    # ------------------------------------------------------------- adding and changing

    async def lookup(self, term: str) -> list[Series]:
        return await self._many(
            parse_series, "/series/lookup", what="lookup", params={"term": term}, slow=True
        )

    async def add_series(
        self,
        tvdb_id: int,
        *,
        quality_profile_id: int,
        root_folder_path: str,
        monitored: bool = True,
        monitor: SeriesMonitor = SeriesMonitor.ALL,
        series_type: SeriesType = SeriesType.STANDARD,
        season_folder: bool = True,
        search: bool = False,
        tags: Sequence[int] = (),
    ) -> Series:
        # Sonarr fetches everything about the series itself, but refuses one without a title.
        found = await self.lookup(f"tvdb:{tvdb_id}")
        hit = next((series for series in found if series.tvdb_id == tvdb_id), None)
        if hit is None:
            raise IntegrationResponseError(
                f"{self.name}: no series with the TVDB number {tvdb_id} found", status_code=404
            )
        body = {
            "tvdbId": tvdb_id,
            "title": hit.title,
            "qualityProfileId": quality_profile_id,
            "rootFolderPath": root_folder_path,
            "monitored": monitored,
            "seasonFolder": season_folder,
            "seriesType": series_type.value,
            "tags": list(tags),
            # The seasons are left out: Sonarr takes them from the metadata and sets their
            # monitoring from ``monitor``.
            "addOptions": {
                "monitor": monitor.value,
                "searchForMissingEpisodes": search,
                "searchForCutoffUnmetEpisodes": False,
            },
        }
        return await self._one(parse_series, "POST", "/series", what="series", json=body, slow=True)

    async def set_monitored(self, series_ids: Sequence[int], *, monitored: bool) -> None:
        if not series_ids:
            raise ValueError("changing the monitoring needs at least one series")
        await self._call(
            "PUT", "/series/editor", json={"seriesIds": list(series_ids), "monitored": monitored}
        )

    async def set_episodes_monitored(self, episode_ids: Sequence[int], *, monitored: bool) -> None:
        if not episode_ids:
            raise ValueError("changing the monitoring needs at least one episode")
        await self._call(
            "PUT",
            "/episode/monitor",
            json={"episodeIds": list(episode_ids), "monitored": monitored},
        )

    async def set_quality_profile(self, series_ids: Sequence[int], profile_id: int) -> None:
        if not series_ids:
            raise ValueError("changing the quality profile needs at least one series")
        await self._call(
            "PUT",
            "/series/editor",
            json={"seriesIds": list(series_ids), "qualityProfileId": profile_id},
        )

    async def set_season_monitored(
        self, series_id: int, season_number: int, *, monitored: bool
    ) -> None:
        # Like Sonarr's own interface: the series goes back whole with one season changed,
        # and Sonarr then changes the episodes of that season. (``seasonpass`` would not.)
        series = await self._json("GET", f"/series/{series_id}")
        if not isinstance(series, dict):
            raise self._unexpected("series")
        seasons = objs(series.get("seasons"))
        if not any(number(season.get("seasonNumber")) == season_number for season in seasons):
            raise IntegrationResponseError(
                f"{self.name}: the series has no season {season_number}", status_code=404
            )
        series["seasons"] = [
            {**season, "monitored": monitored}
            if number(season.get("seasonNumber")) == season_number
            else season
            for season in seasons
        ]
        await self._call("PUT", f"/series/{series_id}", json=series)

    async def delete_series(
        self, series_id: int, *, delete_files: bool, add_exclusion: bool = False
    ) -> None:
        # Both switches are sent, so nothing depends on what Sonarr assumes.
        await self._call(
            "DELETE",
            f"/series/{series_id}",
            params={
                "deleteFiles": boolean(delete_files),
                "addImportListExclusion": boolean(add_exclusion),
            },
        )

    async def delete_episode_files(self, file_ids: Sequence[int]) -> None:
        if not file_ids:
            raise ValueError("deleting files needs at least one file")
        await self._call(
            "DELETE", "/episodefile/bulk", json={"episodeFileIds": list(file_ids)}, slow=True
        )

    # ------------------------------------------------------- what carries an episode

    def _queue_item(self, raw: Json) -> QueueItem:
        return parse_queue_item(raw, episode=maybe(parse_episode, raw.get("episode")))

    def _history_record(self, raw: Json) -> HistoryRecord:
        return parse_history_record(
            raw, self._events_by_word, episode=maybe(parse_episode, raw.get("episode"))
        )

    def _import_candidate(self, raw: Json) -> ImportCandidate:
        return parse_import_candidate(
            raw,
            series=maybe(parse_series, raw.get("series")),
            episodes=tuple(
                episode
                for item in objs(raw.get("episodes"))
                if (episode := maybe(parse_episode, item)) is not None
            ),
        )

    def _import_file(self, choice: ImportChoice) -> dict[str, Any]:
        if choice.series_id is None or not choice.episode_ids:
            raise ValueError(f"{choice.path}: no series or no episodes chosen for the import")
        body = {
            **import_file_json(choice),
            "seriesId": choice.series_id,
            "episodeIds": list(choice.episode_ids),
        }
        if choice.release_type is not None:
            body["releaseType"] = choice.release_type
        return body


def parse_webhook(payload: Mapping[str, Any]) -> WebhookEvent:
    """Read the body of a webhook call of Sonarr. Raises ``ValueError`` when it is no object."""
    return parse_webhook_event(payload, Sonarr.dialect.webhook_events)


def build(config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> Sonarr:
    return Sonarr(config, transport=transport)
