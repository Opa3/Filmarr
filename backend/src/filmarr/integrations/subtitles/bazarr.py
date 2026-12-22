"""Bazarr: where subtitles are missing, whether the providers deliver, searches and downloads.

Bazarr has no maintained API documentation. This adapter follows its source (``bazarr/api/``)
and was checked against Bazarr 1.6.2. What that version does differently from what one might
expect, and what the adapter does about it:

- Searches and downloads are queued. The call returns at once and says nothing about the
  result, not even for a film Bazarr does not know. So the adapter looks the title up first,
  and the outcome shows in ``jobs()``, in the state of the title and in the history.
- Refusals come as a sentence in the body, often with HTTP 500 ("Movie file not found. Path
  mapping issue?"). They are raised as ``SubtitleRequestRefusedError`` with that sentence
  instead of looking like an outage.
- An API path Bazarr does not know answers with its web page and HTTP 200. A route an older
  Bazarr lacks therefore shows as "response is not valid JSON".
- Times in the history are local times of the Bazarr host without a zone. The zone comes from
  ``system/status``.
- For a blocked provider the API only says "in 12 hours". ``blocked_until`` adds that to now.
- With an id filter the history still reports the size of the whole history. The history of
  one film or one episode is therefore read completely and paged here.
"""

import json
import logging
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta, tzinfo
from types import TracebackType
from typing import Annotated, Any, ClassVar, Self
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.http import build_client, request, request_json
from filmarr.integrations.subtitles.base import (
    OPTION_RADARR_CONNECTION,
    OPTION_SONARR_CONNECTION,
    AudioLanguage,
    EpisodeHistoryEntry,
    EpisodeSubtitles,
    HealthIssue,
    Language,
    LanguageProfile,
    LanguageProfileDraft,
    LanguageProfileItem,
    MovieHistoryEntry,
    MovieSubtitles,
    Page,
    ProviderStatus,
    SavedProfile,
    SeriesSubtitles,
    Subtitle,
    SubtitleAction,
    SubtitleCandidate,
    SubtitleCounters,
    SubtitleJob,
    SubtitleJobState,
    SubtitleLanguage,
    SubtitleRequestRefusedError,
    WantedEpisode,
    WantedMovie,
)
from filmarr.logging import redact

logger = logging.getLogger(__name__)

SEARCH_TIMEOUT = httpx.Timeout(180.0, connect=10.0)
"""For the manual search, in which Bazarr asks every provider before it answers, and for
orders, which a Bazarr older than 1.6 works off before it answers."""

_HISTORY_TIME = "%m/%d/%y %H:%M:%S"
"""``strftime('%x %X')`` in the C locale, which Bazarr never leaves."""

_CUTOFF_ANY = 65535
"""Cutoff of a language profile that any of its languages satisfies."""

_REFUSAL_LENGTH = 200

_ACTIONS = {
    0: SubtitleAction.DELETE,
    1: SubtitleAction.DOWNLOAD,
    2: SubtitleAction.MANUAL,
    3: SubtitleAction.UPGRADE,
    4: SubtitleAction.UPLOAD,
    5: SubtitleAction.SYNC,
    6: SubtitleAction.TRANSLATED,
    7: SubtitleAction.EXTRACTED,
}

_WAIT = re.compile(r"in (\d+) (second|minute|hour|day|week|month|year)s?")
_WAIT_UNITS = {
    "second": timedelta(seconds=1),
    "minute": timedelta(minutes=1),
    "hour": timedelta(hours=1),
    "day": timedelta(days=1),
    "week": timedelta(weeks=1),
    "month": timedelta(days=30),
    "year": timedelta(days=365),
}
_WAIT_WORDS = {
    "in a minute": timedelta(minutes=1),
    "in an hour": timedelta(hours=1),
    "tomorrow": timedelta(days=1),
    "day after": timedelta(days=2),
    "next week": timedelta(weeks=1),
    "next month": timedelta(days=31),
    "next year": timedelta(days=365),
}
_EPISODE_NUMBER = re.compile(r"(\d+)x(\d+)")


# ----------------------------------------------------------------- what Bazarr sends


def _as_list(value: Any) -> Any:
    """Bazarr sends a list, nothing, or for a missing value one object with empty fields."""
    if value is None:
        return []
    if isinstance(value, Mapping):
        return [value]
    return value


def _flag(value: Any) -> bool:
    """Bazarr writes many switches as the strings "True" and "False"."""
    return value is True or str(value).strip().lower() in {"true", "1"}


def _year(value: Any) -> int | None:
    try:
        return int(value) or None
    except (TypeError, ValueError):
        return None


class _Wire(BaseModel):
    """Part of an answer. Fields this adapter does not use are left out."""

    model_config = ConfigDict(extra="ignore")


class _LanguageRef(_Wire):
    code2: str | None = None
    name: str | None = None
    code3: str | None = None
    forced: bool | None = None
    hi: bool | None = None

    def language(self) -> SubtitleLanguage | None:
        if not self.code2:
            return None
        return SubtitleLanguage(
            code=self.code2,
            name=self.name or None,
            code3=self.code3 or None,
            forced=bool(self.forced),
            hearing_impaired=bool(self.hi),
        )


class _SubtitleRef(_LanguageRef):
    path: str | None = None
    file_size: int | None = None

    def subtitle(self) -> Subtitle | None:
        language = self.language()
        if language is None:
            return None
        if not self.path:
            return Subtitle(language=language, embedded=True)
        return Subtitle(language=language, embedded=False, path=self.path, size=self.file_size)


class _AudioRef(_Wire):
    name: str | None = None
    code2: str | None = None
    code3: str | None = None


_Flag = Annotated[bool, BeforeValidator(_flag)]
_Year = Annotated[int | None, BeforeValidator(_year)]
_Audio = Annotated[tuple[_AudioRef, ...], BeforeValidator(_as_list)]
_Subtitles = Annotated[tuple[_SubtitleRef, ...], BeforeValidator(_as_list)]
_Languages = Annotated[tuple[_LanguageRef, ...], BeforeValidator(_as_list)]


def _audio(tracks: tuple[_AudioRef, ...]) -> tuple[AudioLanguage, ...]:
    return tuple(
        AudioLanguage(name=track.name, code=track.code2 or None, code3=track.code3 or None)
        for track in tracks
        if track.name
    )


def _subtitles(tracks: tuple[_SubtitleRef, ...]) -> tuple[Subtitle, ...]:
    return tuple(subtitle for track in tracks if (subtitle := track.subtitle()) is not None)


def _languages(entries: tuple[_LanguageRef, ...]) -> tuple[SubtitleLanguage, ...]:
    return tuple(language for entry in entries if (language := entry.language()) is not None)


class _Listing[T](_Wire):
    data: list[T]
    total: int | None = None

    @property
    def size(self) -> int:
        return len(self.data) if self.total is None else self.total


class _Status(_Wire):
    bazarr_version: str
    timezone: str | None = None


class _StatusAnswer(_Wire):
    data: _Status


class _Health(_Wire):
    subject: str | None = Field(default=None, alias="object")
    issue: str | None = None


class _Badges(_Wire):
    movies: int
    episodes: int
    providers: int = 0
    status: int = 0
    radarr_signalr: str | None = None
    sonarr_signalr: str | None = None


class _Provider(_Wire):
    name: str
    status: str | None = None
    retry: str | None = None


class _Movie(_Wire):
    radarr_id: int = Field(alias="radarrId")
    title: str = ""
    year: _Year = None
    imdb_id: str | None = Field(default=None, alias="imdbId")
    monitored: bool | None = None
    profile_id: int | None = Field(default=None, alias="profileId")
    scene_name: str | None = Field(default=None, alias="sceneName")
    audio_language: _Audio = ()
    subtitles: _Subtitles = ()
    missing_subtitles: _Languages = ()

    def state(self) -> MovieSubtitles:
        return MovieSubtitles(
            radarr_id=self.radarr_id,
            title=self.title,
            year=self.year,
            imdb_id=self.imdb_id or None,
            monitored=self.monitored is not False,
            profile_id=self.profile_id,
            audio_languages=_audio(self.audio_language),
            subtitles=_subtitles(self.subtitles),
            missing=_languages(self.missing_subtitles),
            scene_name=self.scene_name or None,
        )

    def wanted(self) -> WantedMovie:
        return WantedMovie(
            radarr_id=self.radarr_id,
            title=self.title,
            missing=_languages(self.missing_subtitles),
        )


class _Series(_Wire):
    sonarr_series_id: int = Field(alias="sonarrSeriesId")
    title: str = ""
    year: _Year = None
    tvdb_id: int | None = Field(default=None, alias="tvdbId")
    imdb_id: str | None = Field(default=None, alias="imdbId")
    monitored: bool | None = None
    profile_id: int | None = Field(default=None, alias="profileId")
    audio_language: _Audio = ()
    episode_file_count: int | None = Field(default=None, alias="episodeFileCount")
    episode_missing_count: int | None = Field(default=None, alias="episodeMissingCount")

    def state(self) -> SeriesSubtitles:
        return SeriesSubtitles(
            sonarr_series_id=self.sonarr_series_id,
            title=self.title,
            year=self.year,
            tvdb_id=self.tvdb_id or None,
            imdb_id=self.imdb_id or None,
            monitored=self.monitored is not False,
            profile_id=self.profile_id,
            audio_languages=_audio(self.audio_language),
            episode_file_count=self.episode_file_count or 0,
            episode_missing_count=self.episode_missing_count or 0,
        )


class _Episode(_Wire):
    sonarr_series_id: int = Field(alias="sonarrSeriesId")
    sonarr_episode_id: int = Field(alias="sonarrEpisodeId")
    season: int
    episode: int
    title: str = ""
    monitored: bool | None = None
    scene_name: str | None = Field(default=None, alias="sceneName")
    audio_language: _Audio = ()
    subtitles: _Subtitles = ()
    missing_subtitles: _Languages = ()

    def state(self) -> EpisodeSubtitles:
        return EpisodeSubtitles(
            sonarr_series_id=self.sonarr_series_id,
            sonarr_episode_id=self.sonarr_episode_id,
            season=self.season,
            episode=self.episode,
            title=self.title,
            monitored=self.monitored is not False,
            audio_languages=_audio(self.audio_language),
            subtitles=_subtitles(self.subtitles),
            missing=_languages(self.missing_subtitles),
            scene_name=self.scene_name or None,
        )


class _WantedEpisode(_Wire):
    sonarr_series_id: int = Field(alias="sonarrSeriesId")
    sonarr_episode_id: int = Field(alias="sonarrEpisodeId")
    series_title: str = Field(default="", alias="seriesTitle")
    episode_number: str | None = None
    episode_title: str = Field(default="", alias="episodeTitle")
    missing_subtitles: _Languages = ()

    def wanted(self) -> WantedEpisode:
        season, episode = _season_and_episode(self.episode_number)
        return WantedEpisode(
            sonarr_series_id=self.sonarr_series_id,
            sonarr_episode_id=self.sonarr_episode_id,
            series_title=self.series_title,
            season=season,
            episode=episode,
            episode_title=self.episode_title,
            missing=_languages(self.missing_subtitles),
        )


class _HistoryItem(_Wire):
    action: int | None = None
    description: str | None = None
    language: _LanguageRef | None = None
    provider: str | None = None
    score: str | float | None = None
    subtitles_path: str | None = None
    parsed_timestamp: str


class _MovieHistoryItem(_HistoryItem):
    radarr_id: int = Field(alias="radarrId")
    title: str = ""


class _EpisodeHistoryItem(_HistoryItem):
    sonarr_series_id: int = Field(alias="sonarrSeriesId")
    sonarr_episode_id: int = Field(alias="sonarrEpisodeId")
    series_title: str = Field(default="", alias="seriesTitle")
    episode_number: str | None = None
    episode_title: str = Field(default="", alias="episodeTitle")


class _Candidate(_Wire):
    provider: str
    subtitle: str
    language: str
    forced: _Flag = False
    hearing_impaired: _Flag = False
    original_format: _Flag = False
    score: float | None = None
    release_info: tuple[str, ...] = ()
    uploader: str | None = None
    url: str | None = None
    matches: tuple[str, ...] = ()
    dont_matches: tuple[str, ...] = ()

    def candidate(self) -> SubtitleCandidate:
        return SubtitleCandidate(
            provider=self.provider,
            language=SubtitleLanguage(
                code=self.language, forced=self.forced, hearing_impaired=self.hearing_impaired
            ),
            score=_share(self.score) or 0.0,
            release_names=tuple(name.strip() for name in self.release_info if name.strip()),
            uploader=self.uploader or None,
            # Providers that read the video file itself put its path here.
            url=self.url if self.url and self.url.startswith(("http://", "https://")) else None,
            matches=self.matches,
            misses=self.dont_matches,
            original_format=self.original_format,
            handle=self.subtitle,
        )


class _Job(_Wire):
    job_id: int
    job_name: str | None = None
    status: str | None = None
    last_run_time: str | None = None
    is_progress: bool | None = None
    progress_value: int | None = None
    progress_max: int | None = None
    progress_message: str | None = None

    def job(self) -> SubtitleJob:
        progress = None
        if self.is_progress and self.progress_max:
            progress = min(max((self.progress_value or 0) / self.progress_max, 0.0), 1.0)
        try:
            state = SubtitleJobState(self.status or "")
        except ValueError:
            state = SubtitleJobState.UNKNOWN
        return SubtitleJob(
            id=self.job_id,
            name=self.job_name or "",
            state=state,
            updated_at=_instant(self.last_run_time),
            progress=progress,
            message=self.progress_message or "",
        )


class _Language(_Wire):
    code2: str
    name: str
    code3: str | None = None
    enabled: bool | None = None


class _ProfileItem(_Wire):
    id: int
    language: str
    hi: str | bool | None = None
    forced: _Flag = False
    audio_exclude: _Flag = False
    audio_only_include: _Flag = False


class _Profile(_Wire):
    profile_id: int = Field(alias="profileId")
    name: str = ""
    cutoff: int | None = None
    items: tuple[_ProfileItem, ...] = ()

    def profile(self) -> LanguageProfile:
        return LanguageProfile(
            id=self.profile_id,
            name=self.name,
            items=tuple(
                LanguageProfileItem(
                    id=item.id,
                    language=SubtitleLanguage(
                        code=item.language, forced=item.forced, hearing_impaired=_flag(item.hi)
                    ),
                    hearing_impaired_excluded=str(item.hi).strip().lower() == "excluded",
                    audio_exclude=item.audio_exclude,
                    audio_only_include=item.audio_only_include,
                )
                for item in self.items
            ),
            cutoff_item_id=self.cutoff if self.cutoff and self.cutoff != _CUTOFF_ANY else None,
            cutoff_any=self.cutoff == _CUTOFF_ANY,
        )


# -------------------------------------------------------------------------- small readers


def _share(value: Any) -> float | None:
    """ "91.67%" or 91.67 as a share of 1."""
    try:
        share = float(str(value).strip().rstrip("%")) / 100
    except ValueError:
        return None
    return min(max(share, 0.0), 1.0)


def _season_and_episode(number: str | None) -> tuple[int | None, int | None]:
    """ "2x1" is season 2, episode 1."""
    match = _EPISODE_NUMBER.fullmatch((number or "").strip())
    if match is None:
        return None, None
    return int(match[1]), int(match[2])


def _instant(value: str | None) -> datetime | None:
    """A time with its zone, as the job queue writes it."""
    try:
        moment = datetime.fromisoformat(value or "")
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)


def _wait(words: str | None) -> timedelta | None:
    """How long Bazarr's "in 12 hours" is. ``None`` for wording this adapter does not know."""
    words = (words or "").strip().lower()
    if words in _WAIT_WORDS:
        return _WAIT_WORDS[words]
    match = _WAIT.fullmatch(words)
    if match is None:
        return None
    return int(match[1]) * _WAIT_UNITS[match[2]]


def _zone(name: str | None) -> tzinfo | None:
    try:
        return ZoneInfo(name or "")
    except (KeyError, ValueError, OSError):
        # Unknown here, or Bazarr could not tell ("Undefined").
        return None


def _connection_id(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


def _refusal(response: httpx.Response) -> str | None:
    """The sentence Bazarr puts into an error answer, if this is one of its own."""
    try:
        payload = response.json()
    except ValueError:
        return None
    if isinstance(payload, Mapping) and response.status_code < 500:
        # A request Bazarr could not read: {"message": "Input payload validation failed", ...}.
        # Above 500 the same form is a crash and stays an outage.
        payload = payload.get("message")
    if not isinstance(payload, str):
        return None
    return " ".join(redact(payload).split())[:_REFUSAL_LENGTH] or None


def _paging(page: int, page_size: int) -> tuple[int, int]:
    """Page and size as Bazarr would have them, at least 1 each, like the *arr adapters."""
    return max(page, 1), max(page_size, 1)


def _window(page: int, page_size: int) -> dict[str, int]:
    """Bazarr counts entries, not pages: ``start`` from 0 and ``length``."""
    return {"start": (page - 1) * page_size, "length": page_size}


def _switch(value: bool) -> str:
    return "True" if value else "False"


def _language_form(language: SubtitleLanguage) -> dict[str, str]:
    return {
        "language": language.code,
        "forced": _switch(language.forced),
        "hi": _switch(language.hearing_impaired),
    }


def _candidate_form(candidate: SubtitleCandidate) -> dict[str, str]:
    return {
        "hi": _switch(candidate.language.hearing_impaired),
        "forced": _switch(candidate.language.forced),
        "original_format": _switch(candidate.original_format),
        "provider": candidate.provider,
        "subtitle": candidate.handle,
    }


def _draft_items(draft: LanguageProfileDraft) -> list[dict[str, str | int]]:
    return [
        {
            "id": number,
            "language": entry.code,
            "audio_exclude": _switch(entry.audio_exclude),
            # Bazarr reads every one of these keys with a plain subscript when it looks for
            # missing subtitles and only fills in a missing one at its next start, so a profile
            # without ``audio_only_include`` makes the scan fail with a KeyError (HTTP 500).
            "audio_only_include": "False",
            "hi": "False",
            "forced": "False",
        }
        for number, entry in enumerate(draft.entries, start=1)
    ]


def _profile_signature(
    items: object, cutoff: object
) -> tuple[tuple[tuple[str, str, str, str, str], ...], bool]:
    """What makes two profiles equal for Filmarr: the languages with their conditions, in
    order, and that there is no cutoff."""
    entries: list[tuple[str, str, str, str, str]] = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            entries.append(
                (
                    str(item.get("language")),
                    str(item.get("audio_exclude")).lower(),
                    str(item.get("audio_only_include")).lower(),
                    str(item.get("hi")).lower(),
                    str(item.get("forced")).lower(),
                )
            )
    return tuple(entries), cutoff in (None, "", "None")


_DEFAULT_KEYS = {
    "movie": ("settings-general-movie_default_enabled", "settings-general-movie_default_profile"),
    "serie": ("settings-general-serie_default_enabled", "settings-general-serie_default_profile"),
}


# ------------------------------------------------------------------------------ adapter


class Bazarr:
    """Implements ``SubtitleManager`` for one Bazarr."""

    kind: ClassVar[ServiceKind] = ServiceKind.BAZARR

    def __init__(
        self,
        config: ConnectionConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config
        self._name = config.name
        headers = {"X-API-KEY": config.api_key.get_secret_value()} if config.api_key else {}
        self._client = build_client(config.base_url, headers=headers, transport=transport)
        self._client.event_hooks["response"].append(self._raise_refusal)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._zone: tzinfo | None = None

    @property
    def radarr_connection_id(self) -> int | None:
        return _connection_id(self.config.options.get(OPTION_RADARR_CONNECTION))

    @property
    def sonarr_connection_id(self) -> int | None:
        return _connection_id(self.config.options.get(OPTION_SONARR_CONNECTION))

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    # ------------------------------------------------------------- status and health

    async def status(self) -> ServiceStatus:
        try:
            status = await self._status()
        except IntegrationError as exc:
            return ServiceStatus.failed(exc)
        return ServiceStatus(ok=True, version=status.bazarr_version)

    async def health(self) -> tuple[HealthIssue, ...]:
        answer = self._read(_Listing[_Health], await self._get("system/health"), "system/health")
        return tuple(
            HealthIssue(subject=entry.subject or "", message=entry.issue or "")
            for entry in answer.data
            if entry.subject or entry.issue
        )

    async def counters(self) -> SubtitleCounters:
        badges = self._read(_Badges, await self._get("badges"), "badges")
        # The badges count subtitles. How many films and episodes they belong to is the size
        # of the two lists of what is missing.
        movies = await self.wanted_movies(page_size=1)
        episodes = await self.wanted_episodes(page_size=1)
        return SubtitleCounters(
            movies_missing=movies.total,
            episodes_missing=episodes.total,
            movie_subtitles_missing=badges.movies,
            episode_subtitles_missing=badges.episodes,
            providers_with_issues=badges.providers,
            health_issues=badges.status,
            radarr_live=badges.radarr_signalr not in (None, "DOWN"),
            sonarr_live=badges.sonarr_signalr not in (None, "DOWN"),
        )

    async def providers(self) -> tuple[ProviderStatus, ...]:
        answer = self._read(_Listing[_Provider], await self._get("providers"), "providers")
        now = self._clock()
        result = []
        for provider in answer.data:
            ok = provider.status in (None, "", "Good")
            wait = None if ok else _wait(provider.retry)
            result.append(
                ProviderStatus(
                    name=provider.name,
                    ok=ok,
                    reason=None if ok else provider.status,
                    blocked_until=None if wait is None else now + wait,
                )
            )
        return tuple(result)

    async def reset_providers(self) -> None:
        await self._order("POST", "providers", {"action": "reset"})

    # --------------------------------------------------------------- what is missing

    async def wanted_movies(self, *, page: int = 1, page_size: int = 50) -> Page[WantedMovie]:
        page, page_size = _paging(page, page_size)
        answer = self._read(
            _Listing[_Movie],
            await self._get("movies/wanted", _window(page, page_size)),
            "movies/wanted",
        )
        return Page[WantedMovie](
            items=tuple(movie.wanted() for movie in answer.data),
            page=page,
            page_size=page_size,
            total=answer.size,
        )

    async def wanted_episodes(self, *, page: int = 1, page_size: int = 50) -> Page[WantedEpisode]:
        page, page_size = _paging(page, page_size)
        answer = self._read(
            _Listing[_WantedEpisode],
            await self._get("episodes/wanted", _window(page, page_size)),
            "episodes/wanted",
        )
        return Page[WantedEpisode](
            items=tuple(episode.wanted() for episode in answer.data),
            page=page,
            page_size=page_size,
            total=answer.size,
        )

    # -------------------------------------------------------------- state of a title

    async def movie(self, radarr_id: int) -> MovieSubtitles | None:
        answer = self._read(
            _Listing[_Movie], await self._get("movies", {"radarrid[]": radarr_id}), "movies"
        )
        return next((movie.state() for movie in answer.data if movie.radarr_id == radarr_id), None)

    async def series(self, sonarr_series_id: int) -> SeriesSubtitles | None:
        answer = self._read(
            _Listing[_Series], await self._get("series", {"seriesid[]": sonarr_series_id}), "series"
        )
        return next(
            (
                series.state()
                for series in answer.data
                if series.sonarr_series_id == sonarr_series_id
            ),
            None,
        )

    async def episodes(self, sonarr_series_id: int) -> tuple[EpisodeSubtitles, ...]:
        answer = self._read(
            _Listing[_Episode],
            await self._get("episodes", {"seriesid[]": sonarr_series_id}),
            "episodes",
        )
        return tuple(
            episode.state()
            for episode in sorted(answer.data, key=lambda entry: (entry.season, entry.episode))
        )

    async def episode(self, sonarr_episode_id: int) -> EpisodeSubtitles | None:
        answer = self._read(
            _Listing[_Episode],
            await self._get("episodes", {"episodeid[]": sonarr_episode_id}),
            "episodes",
        )
        return next(
            (
                episode.state()
                for episode in answer.data
                if episode.sonarr_episode_id == sonarr_episode_id
            ),
            None,
        )

    # ---------------------------------------------------------------------- history

    async def movie_history(
        self, *, radarr_id: int | None = None, page: int = 1, page_size: int = 50
    ) -> Page[MovieHistoryEntry]:
        page, page_size = _paging(page, page_size)
        params = _window(page, page_size) if radarr_id is None else {"radarrid": radarr_id}
        answer = self._read(
            _Listing[_MovieHistoryItem],
            await self._get("movies/history", params),
            "movies/history",
        )
        zone = await self._host_zone()
        entries = tuple(
            MovieHistoryEntry(
                radarr_id=item.radarr_id, title=item.title, **self._history_fields(item, zone)
            )
            for item in answer.data
        )
        if radarr_id is None:
            return Page[MovieHistoryEntry](
                items=entries, page=page, page_size=page_size, total=answer.size
            )
        start = (page - 1) * page_size
        return Page[MovieHistoryEntry](
            items=entries[start : start + page_size],
            page=page,
            page_size=page_size,
            total=len(entries),
        )

    async def episode_history(
        self, *, sonarr_episode_id: int | None = None, page: int = 1, page_size: int = 50
    ) -> Page[EpisodeHistoryEntry]:
        page, page_size = _paging(page, page_size)
        params = (
            _window(page, page_size)
            if sonarr_episode_id is None
            else {"episodeid": sonarr_episode_id}
        )
        answer = self._read(
            _Listing[_EpisodeHistoryItem],
            await self._get("episodes/history", params),
            "episodes/history",
        )
        zone = await self._host_zone()
        entries = []
        for item in answer.data:
            season, episode = _season_and_episode(item.episode_number)
            entries.append(
                EpisodeHistoryEntry(
                    sonarr_series_id=item.sonarr_series_id,
                    sonarr_episode_id=item.sonarr_episode_id,
                    series_title=item.series_title,
                    season=season,
                    episode=episode,
                    episode_title=item.episode_title,
                    **self._history_fields(item, zone),
                )
            )
        if sonarr_episode_id is None:
            return Page[EpisodeHistoryEntry](
                items=tuple(entries), page=page, page_size=page_size, total=answer.size
            )
        start = (page - 1) * page_size
        return Page[EpisodeHistoryEntry](
            items=tuple(entries[start : start + page_size]),
            page=page,
            page_size=page_size,
            total=len(entries),
        )

    # --------------------------------------------------------------------- searches

    async def search_movie(
        self, radarr_id: int, *, language: SubtitleLanguage | None = None
    ) -> None:
        if await self.movie(radarr_id) is None:
            raise self._not_found("Movie")
        if language is None:
            await self._order(
                "PATCH", "movies", {"radarrid": radarr_id, "action": "search-missing"}
            )
        else:
            await self._order(
                "PATCH", "movies/subtitles", {"radarrid": radarr_id, **_language_form(language)}
            )

    async def search_series(self, sonarr_series_id: int) -> None:
        if await self.series(sonarr_series_id) is None:
            raise self._not_found("Series")
        await self._order(
            "PATCH", "series", {"seriesid": sonarr_series_id, "action": "search-missing"}
        )

    async def search_episode(
        self, sonarr_episode_id: int, *, language: SubtitleLanguage | None = None
    ) -> None:
        episode = await self.episode(sonarr_episode_id)
        if episode is None:
            raise self._not_found("Episode")
        # Bazarr has no call for "everything this episode misses", only one for each language.
        for wanted in episode.missing if language is None else (language,):
            await self._order(
                "PATCH",
                "episodes/subtitles",
                {
                    "seriesid": episode.sonarr_series_id,
                    "episodeid": sonarr_episode_id,
                    **_language_form(wanted),
                },
            )

    # ------------------------------------------------------------------ manual search

    async def find_movie_subtitles(self, radarr_id: int) -> tuple[SubtitleCandidate, ...]:
        answer = self._read(
            _Listing[_Candidate],
            await self._get("providers/movies", {"radarrid": radarr_id}, slow=True),
            "providers/movies",
        )
        return tuple(hit.candidate() for hit in answer.data)

    async def find_episode_subtitles(self, sonarr_episode_id: int) -> tuple[SubtitleCandidate, ...]:
        answer = self._read(
            _Listing[_Candidate],
            await self._get("providers/episodes", {"episodeid": sonarr_episode_id}, slow=True),
            "providers/episodes",
        )
        return tuple(hit.candidate() for hit in answer.data)

    async def download_movie_subtitle(self, radarr_id: int, candidate: SubtitleCandidate) -> None:
        if await self.movie(radarr_id) is None:
            raise self._not_found("Movie")
        await self._order(
            "POST", "providers/movies", {"radarrid": radarr_id, **_candidate_form(candidate)}
        )

    async def download_episode_subtitle(
        self, sonarr_episode_id: int, candidate: SubtitleCandidate
    ) -> None:
        episode = await self.episode(sonarr_episode_id)
        if episode is None:
            raise self._not_found("Episode")
        await self._order(
            "POST",
            "providers/episodes",
            {
                "seriesid": episode.sonarr_series_id,
                "episodeid": sonarr_episode_id,
                **_candidate_form(candidate),
            },
        )

    # ------------------------------------------------------- jobs, languages, profiles

    async def jobs(self) -> tuple[SubtitleJob, ...]:
        answer = self._read(_Listing[_Job], await self._get("system/jobs"), "system/jobs")
        return tuple(entry.job() for entry in answer.data)

    async def languages(self, *, only_enabled: bool = True) -> tuple[Language, ...]:
        answer = self._read(
            _Listing[_Language], {"data": await self._get("system/languages")}, "system/languages"
        )
        return tuple(
            Language(
                code=entry.code2,
                name=entry.name,
                code3=entry.code3 or None,
                enabled=bool(entry.enabled),
            )
            for entry in answer.data
            if entry.enabled or not only_enabled
        )

    async def language_profiles(self) -> tuple[LanguageProfile, ...]:
        answer = self._read(
            _Listing[_Profile],
            {"data": await self._get("system/languages/profiles")},
            "system/languages/profiles",
        )
        return tuple(entry.profile() for entry in answer.data)

    async def save_language_profile(self, draft: LanguageProfileDraft) -> SavedProfile:
        # Bazarr takes all profiles at once and deletes the ones that are not in the list, so
        # the others go back exactly as they came.
        raw = await self._get("system/languages/profiles")
        if not isinstance(raw, list):
            raise IntegrationResponseError(f"{self._name}: unexpected answer to language profiles")
        profiles = [dict(entry) for entry in raw if isinstance(entry, dict)]
        known = {language.code: language for language in await self.languages(only_enabled=False)}
        unknown = sorted({entry.code for entry in draft.entries} - set(known))
        if unknown:
            raise IntegrationResponseError(
                f"{self._name}: does not know the language {', '.join(unknown)}"
            )
        switch_on = sorted({entry.code for entry in draft.entries if not known[entry.code].enabled})

        items = _draft_items(draft)
        existing = next((entry for entry in profiles if entry.get("name") == draft.name), None)
        if existing is None:
            numbers = [
                entry["profileId"] for entry in profiles if isinstance(entry.get("profileId"), int)
            ]
            profile_id = max(numbers, default=0) + 1
            profiles.append(
                {
                    "profileId": profile_id,
                    "name": draft.name,
                    "cutoff": None,
                    "items": items,
                    "mustContain": [],
                    "mustNotContain": [],
                    "originalFormat": False,
                    "tag": None,
                }
            )
            created = True
            changed = True
        else:
            profile_id = int(existing["profileId"])
            created = False
            changed = _profile_signature(existing.get("items"), existing.get("cutoff")) != (
                _profile_signature(items, None)
            )
            existing["items"] = items
            existing["cutoff"] = None
        if not changed and not switch_on:
            return SavedProfile(id=profile_id, created=False, changed=False)

        form: dict[str, Any] = {"languages-profiles": json.dumps(profiles)}
        if switch_on:
            form["languages-enabled"] = sorted(
                {code for code, language in known.items() if language.enabled} | set(switch_on)
            )
        await self._send("POST", "system/settings", form)
        return SavedProfile(id=profile_id, created=created, changed=True)

    async def set_default_language_profile(self, profile_id: int) -> bool:
        settings = await self._get("system/settings")
        general = settings.get("general") if isinstance(settings, dict) else None
        if not isinstance(general, dict):
            raise IntegrationResponseError(f"{self._name}: unexpected answer to settings")
        form: dict[str, Any] = {}
        for kind, (enabled_key, profile_key) in _DEFAULT_KEYS.items():
            if not _flag(general.get(f"{kind}_default_enabled")) or str(
                general.get(f"{kind}_default_profile")
            ) != str(profile_id):
                form[enabled_key] = "true"
                form[profile_key] = str(profile_id)
        if not form:
            return False
        await self._send("POST", "system/settings", form)
        return True

    async def movie_profiles(self) -> dict[int, int | None]:
        answer = self._read(
            _Listing[_Movie],
            await self._get("movies", {"start": 0, "length": -1}, slow=True),
            "movies",
        )
        return {movie.radarr_id: movie.profile_id for movie in answer.data}

    async def series_profiles(self) -> dict[int, int | None]:
        answer = self._read(
            _Listing[_Series],
            await self._get("series", {"start": 0, "length": -1}, slow=True),
            "series",
        )
        return {series.sonarr_series_id: series.profile_id for series in answer.data}

    async def assign_movie_profile(self, radarr_ids: Sequence[int], profile_id: int) -> None:
        if not radarr_ids:
            raise ValueError("assigning a profile needs at least one film")
        await self._send(
            "POST",
            "movies",
            {"radarrid": list(radarr_ids), "profileid": [str(profile_id)] * len(radarr_ids)},
        )

    async def assign_series_profile(
        self, sonarr_series_ids: Sequence[int], profile_id: int
    ) -> None:
        if not sonarr_series_ids:
            raise ValueError("assigning a profile needs at least one series")
        await self._send(
            "POST",
            "series",
            {
                "seriesid": list(sonarr_series_ids),
                "profileid": [str(profile_id)] * len(sonarr_series_ids),
            },
        )

    # ---------------------------------------------------------------------- internals

    async def _get(
        self, path: str, params: Mapping[str, str | int] | None = None, *, slow: bool = False
    ) -> Any:
        extra: dict[str, Any] = {"timeout": SEARCH_TIMEOUT} if slow else {}
        return await request_json(
            self._client, "GET", f"/api/{path}", system=self._name, params=params, **extra
        )

    async def _order(self, method: str, path: str, form: Mapping[str, str | int]) -> None:
        """Send something Bazarr is to do. It reads the arguments from a form."""
        await request(
            self._client,
            method,
            f"/api/{path}",
            system=self._name,
            data=dict(form),
            timeout=SEARCH_TIMEOUT,
        )

    async def _send(self, method: str, path: str, form: Mapping[str, Any]) -> None:
        """Like ``_order`` for a form in which a name can come more than once."""
        await request(
            self._client,
            method,
            f"/api/{path}",
            system=self._name,
            data=dict(form),
            timeout=SEARCH_TIMEOUT,
        )

    def _read[T: BaseModel](self, model: type[T], payload: Any, what: str) -> T:
        try:
            return model.model_validate(payload)
        except ValidationError as exc:
            problems = exc.errors(include_url=False, include_context=False, include_input=False)
            logger.warning(
                "%s: unexpected answer to %s: %s",
                self._name,
                what,
                "; ".join(
                    f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
                    for problem in problems[:5]
                ),
            )
            raise IntegrationResponseError(f"{self._name}: unexpected answer to {what}") from None

    async def _raise_refusal(self, response: httpx.Response) -> None:
        """Turn Bazarr's "no, because ..." into an error that says so.

        Runs on every answer before ``integrations.http`` judges it by its status. Without it
        "Movie file not found. Path mapping issue?" (HTTP 500) would read "server error".
        """
        status = response.status_code
        if status < 400 or status in (401, 403, 429):
            return
        await response.aread()
        reason = _refusal(response)
        if reason is not None:
            raise SubtitleRequestRefusedError(
                f"{self._name}: {reason} (HTTP {status})", reason=reason, status_code=status
            )

    def _not_found(self, what: str) -> SubtitleRequestRefusedError:
        """What Bazarr itself answers where it checks: "Movie not found"."""
        reason = f"{what} not found"
        return SubtitleRequestRefusedError(
            f"{self._name}: {reason}", reason=reason, status_code=404
        )

    async def _status(self) -> _Status:
        answer = self._read(_StatusAnswer, await self._get("system/status"), "system/status")
        if self._zone is None:
            zone = _zone(answer.data.timezone)
            if zone is None:
                logger.warning(
                    "%s: time zone %r is not known here, times of its history are read as UTC",
                    self._name,
                    answer.data.timezone,
                )
            self._zone = zone or UTC
        return answer.data

    async def _host_zone(self) -> tzinfo:
        if self._zone is None:
            await self._status()
        return self._zone or UTC

    def _history_fields(self, item: _HistoryItem, zone: tzinfo) -> dict[str, Any]:
        try:
            local = datetime.strptime(item.parsed_timestamp, _HISTORY_TIME)
        except ValueError:
            raise IntegrationResponseError(
                f"{self._name}: unexpected time in the history"
            ) from None
        return {
            "occurred_at": local.replace(tzinfo=zone).astimezone(UTC),
            "action": _ACTIONS.get(
                item.action if item.action is not None else -1, SubtitleAction.UNKNOWN
            ),
            "description": item.description or "",
            "language": item.language.language() if item.language else None,
            "provider": item.provider or None,
            "score": _share(item.score),
            "subtitle_path": item.subtitles_path or None,
        }


def build(config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> Bazarr:
    return Bazarr(config, transport=transport)
