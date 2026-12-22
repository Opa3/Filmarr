"""Interface for subtitle managers (Bazarr) and the data they exchange.

A subtitle manager knows films and episodes only by the ids Radarr and Sonarr gave them
(``radarr_id``, ``sonarr_series_id``, ``sonarr_episode_id``). Which Radarr and which Sonarr
connection those ids belong to is stored with the connection of the subtitle manager, in the
options named below. Matching ids to titles is the job of the core.

Searches and downloads only start work: the call returns as soon as the service has taken the
order. What came of it shows in ``jobs()``, in the state of the title and in the history.
"""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel

from filmarr.integrations.base import IntegrationResponseError, ServiceAdapter

OPTION_RADARR_CONNECTION = "radarr_connection_id"
"""Option of the connection: id of the Radarr connection whose films this service looks after."""
OPTION_SONARR_CONNECTION = "sonarr_connection_id"
"""Option of the connection: id of the Sonarr connection whose series this service looks after."""


class SubtitleRequestRefusedError(IntegrationResponseError):
    """The service understood the request and says why it does not carry it out.

    ``reason`` is its own sentence, for example "Movie file not found. Path mapping issue?" or
    "All providers are throttled". The service is up, so this is no outage: asking again right
    away gets the same answer.
    """

    def __init__(self, message: str, *, reason: str, status_code: int | None = None) -> None:
        super().__init__(message, status_code=status_code)
        self.reason = reason


# ------------------------------------------------------------------------- languages


class SubtitleLanguage(BaseModel):
    """A language subtitles are wanted or present in, with the two variants a track can have."""

    code: str
    """Two letters as the service writes them ("de", "en"). Bazarr has a few codes of its own,
    for example "pb" for Brazilian Portuguese."""
    name: str | None = None
    """English name ("German")."""
    code3: str | None = None
    forced: bool = False
    """Only the lines for parts spoken in a foreign language."""
    hearing_impaired: bool = False
    """With descriptions of sounds, for the deaf and hard of hearing."""


class AudioLanguage(BaseModel):
    """Language of an audio track."""

    name: str
    code: str | None = None
    """``None`` if the service has no code for the name."""
    code3: str | None = None


class Language(BaseModel):
    """A language the service can look for."""

    code: str
    name: str
    code3: str | None = None
    enabled: bool = False
    """Switched on in the settings of the service, so language profiles can use it."""


class LanguageProfileItem(BaseModel):
    """One language of a profile and the conditions that go with it."""

    id: int
    """Number of the entry inside its profile. The cutoff of the profile points at it."""
    language: SubtitleLanguage
    hearing_impaired_excluded: bool = False
    """Subtitles for the hearing impaired are never taken for this language."""
    audio_exclude: bool = False
    """Not wanted if the audio is already in this language."""
    audio_only_include: bool = False
    """Only wanted if the audio is in this language."""


class LanguageProfile(BaseModel):
    """Which subtitles a film or a series should have."""

    id: int
    name: str
    items: tuple[LanguageProfileItem, ...] = ()
    cutoff_item_id: int | None = None
    """Once the language of this entry is there, the service stops looking for the others."""
    cutoff_any: bool = False
    """Any one language of the profile is enough."""


class ProfileEntry(BaseModel):
    """A language of a profile Filmarr writes."""

    code: str
    """Two letters as Bazarr writes them (``de``, ``en``)."""
    audio_exclude: bool = False
    """Not wanted if the audio is already in this language."""


class LanguageProfileDraft(BaseModel):
    """A language profile as Filmarr wants it: these languages, no cutoff (all of them are
    looked for), no other conditions."""

    name: str
    entries: tuple[ProfileEntry, ...]


class SavedProfile(BaseModel):
    id: int
    created: bool
    changed: bool
    """``False``: Bazarr held exactly this already, nothing was sent."""


# ---------------------------------------------------------------------- state of a title


class Subtitle(BaseModel):
    """One subtitle track a film or an episode has."""

    language: SubtitleLanguage
    embedded: bool
    """Inside the video file. ``False``: a file next to it."""
    path: str | None = None
    """The file as the service sees it. ``None`` for an embedded track."""
    size: int | None = None
    """Bytes of the file."""


class MovieSubtitles(BaseModel):
    """Where one film stands with its subtitles."""

    radarr_id: int
    title: str
    year: int | None = None
    imdb_id: str | None = None
    monitored: bool = True
    profile_id: int | None = None
    """Its language profile. ``None``: the service looks for no subtitles for this film."""
    audio_languages: tuple[AudioLanguage, ...] = ()
    subtitles: tuple[Subtitle, ...] = ()
    missing: tuple[SubtitleLanguage, ...] = ()
    """What the profile asks for and the film does not have."""
    scene_name: str | None = None
    """Name of the release the file came from, if Radarr knows it."""


class SeriesSubtitles(BaseModel):
    """Where one series stands. The subtitles themselves belong to its episodes."""

    sonarr_series_id: int
    title: str
    year: int | None = None
    tvdb_id: int | None = None
    imdb_id: str | None = None
    monitored: bool = True
    profile_id: int | None = None
    """Its language profile. ``None``: the service looks for no subtitles for this series."""
    audio_languages: tuple[AudioLanguage, ...] = ()
    episode_file_count: int = 0
    """Episodes with a file. The service knows no others."""
    episode_missing_count: int = 0
    """Episodes that miss at least one subtitle."""


class EpisodeSubtitles(BaseModel):
    """Where one episode stands with its subtitles."""

    sonarr_series_id: int
    sonarr_episode_id: int
    season: int
    episode: int
    title: str
    monitored: bool = True
    audio_languages: tuple[AudioLanguage, ...] = ()
    subtitles: tuple[Subtitle, ...] = ()
    missing: tuple[SubtitleLanguage, ...] = ()
    """What the profile of the series asks for and the episode does not have."""
    scene_name: str | None = None
    """Name of the release the file came from, if Sonarr knows it."""


# ----------------------------------------------------------------------- what is missing


class Page[T](BaseModel):
    """One page of a longer list. ``page`` starts at 1.

    The same shape as ``Page`` of the Radarr and Sonarr adapters, so the core pages through
    every service the same way.
    """

    items: tuple[T, ...]
    page: int
    page_size: int
    total: int
    """How many entries there are on all pages together."""

    @property
    def has_more(self) -> bool:
        return self.page * self.page_size < self.total


class WantedMovie(BaseModel):
    """A film that misses subtitles."""

    radarr_id: int
    title: str
    missing: tuple[SubtitleLanguage, ...]


class WantedEpisode(BaseModel):
    """An episode that misses subtitles."""

    sonarr_series_id: int
    sonarr_episode_id: int
    series_title: str
    season: int | None = None
    episode: int | None = None
    episode_title: str
    missing: tuple[SubtitleLanguage, ...]


class SubtitleCounters(BaseModel):
    """Numbers for the overview."""

    movies_missing: int
    """Films that miss at least one subtitle."""
    episodes_missing: int
    """Episodes that miss at least one subtitle."""
    movie_subtitles_missing: int
    """Missing subtitles of all films, one for each language. Bazarr shows this number."""
    episode_subtitles_missing: int
    """Missing subtitles of all episodes, one for each language."""
    providers_with_issues: int
    """Providers that are blocked at the moment, see ``SubtitleManager.providers``."""
    health_issues: int
    """See ``SubtitleManager.health``."""
    radarr_live: bool = False
    """The service hears from Radarr at once when a film changes. ``False``: it learns of new
    files only with its periodic sync, or it does not use Radarr at all."""
    sonarr_live: bool = False
    """The same for Sonarr."""


# ---------------------------------------------------------------- providers and health


class ProviderStatus(BaseModel):
    """Whether a subtitle provider delivers."""

    name: str
    """Name of the provider in the service, for example "opensubtitlescom"."""
    ok: bool
    reason: str | None = None
    """Why the provider is blocked, in the word of the service ("TooManyRequests",
    "DownloadLimitExceeded", "AuthenticationError" ...). ``None`` if it delivers."""
    blocked_until: datetime | None = None
    """When the service asks the provider again. An estimate, see the adapter."""


class HealthIssue(BaseModel):
    """Something the service itself reports as wrong."""

    subject: str
    """What it is about: a folder, a language profile ..."""
    message: str


# ------------------------------------------------------------------------------ history


class SubtitleAction(StrEnum):
    """What happened to a subtitle, in the words of Bazarr's history."""

    DELETE = "delete"
    DOWNLOAD = "download"
    """Found and loaded by the service itself."""
    MANUAL = "manual"
    """A hit somebody picked by hand."""
    UPGRADE = "upgrade"
    """Replaced by a better one."""
    UPLOAD = "upload"
    """A file somebody handed to the service."""
    SYNC = "sync"
    """Timing adjusted to the audio."""
    TRANSLATED = "translated"
    EXTRACTED = "extracted"
    UNKNOWN = "unknown"


class SubtitleHistoryEntry(BaseModel):
    """What the history of films and the history of episodes have in common."""

    occurred_at: datetime
    action: SubtitleAction
    description: str = ""
    """The sentence of the service, in English."""
    language: SubtitleLanguage | None = None
    provider: str | None = None
    """Where the subtitle came from. "manual" for an uploaded file."""
    score: float | None = None
    """How well the subtitle fits the file, 0.0 to 1.0."""
    subtitle_path: str | None = None


class MovieHistoryEntry(SubtitleHistoryEntry):
    radarr_id: int
    title: str


class EpisodeHistoryEntry(SubtitleHistoryEntry):
    sonarr_series_id: int
    sonarr_episode_id: int
    series_title: str
    season: int | None = None
    episode: int | None = None
    episode_title: str


# ------------------------------------------------------------------------ manual search


class SubtitleCandidate(BaseModel):
    """One hit of a manual search at the providers."""

    provider: str
    language: SubtitleLanguage
    score: float
    """How well it fits the file, 0.0 to 1.0."""
    release_names: tuple[str, ...] = ()
    """Releases the subtitle was made for, as the provider names them."""
    uploader: str | None = None
    url: str | None = None
    """Page of the subtitle at the provider."""
    matches: tuple[str, ...] = ()
    """What fits the file ("hash", "release_group", "source" ...)."""
    misses: tuple[str, ...] = ()
    """What does not fit."""
    original_format: bool = False
    """The service keeps the format of the provider instead of converting to SRT."""
    handle: str
    """What the service needs to load this hit. Short-lived, see the adapter."""


# --------------------------------------------------------------------------------- jobs


class SubtitleJobState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    FAILED = "failed"
    COMPLETED = "completed"
    UNKNOWN = "unknown"


class SubtitleJob(BaseModel):
    """One entry of the queue in which the service works off searches and downloads."""

    id: int
    name: str
    """What the job does, in the words of the service ("Downloading missing subtitles for
    Dune: Part Two (2024)")."""
    state: SubtitleJobState
    updated_at: datetime | None = None
    """When the state last changed."""
    progress: float | None = None
    """0.0 to 1.0, ``None`` for a job that counts nothing."""
    message: str = ""
    """What the job last said ("No subtitles found", "1 subtitle(s) downloaded")."""


# ---------------------------------------------------------------------------- interface


class SubtitleManager(ServiceAdapter, Protocol):
    """What Filmarr asks of a subtitle manager.

    Lists that can grow come in pages (``page`` from 1, ``page_size``). A film, a series or an
    episode
    the service does not know is ``None`` when asked for, and an order for it is refused
    (``SubtitleRequestRefusedError``).
    """

    @property
    def radarr_connection_id(self) -> int | None:
        """Connection whose ids ``radarr_id`` means, ``None`` if nobody has set it."""
        ...

    @property
    def sonarr_connection_id(self) -> int | None:
        """Connection whose ids ``sonarr_series_id`` and ``sonarr_episode_id`` mean."""
        ...

    async def health(self) -> tuple[HealthIssue, ...]:
        """What the service itself reports as wrong. Empty if all is well."""
        ...

    async def counters(self) -> SubtitleCounters: ...

    async def providers(self) -> tuple[ProviderStatus, ...]:
        """The providers that are switched on, and whether each of them delivers."""
        ...

    async def reset_providers(self) -> None:
        """Lift the blocks of all providers, so the service asks them again at once."""
        ...

    async def wanted_movies(self, *, page: int = 1, page_size: int = 50) -> Page[WantedMovie]: ...

    async def wanted_episodes(
        self, *, page: int = 1, page_size: int = 50
    ) -> Page[WantedEpisode]: ...

    async def movie(self, radarr_id: int) -> MovieSubtitles | None: ...

    async def series(self, sonarr_series_id: int) -> SeriesSubtitles | None: ...

    async def episodes(self, sonarr_series_id: int) -> tuple[EpisodeSubtitles, ...]:
        """All episodes of a series that have a file, first season first."""
        ...

    async def episode(self, sonarr_episode_id: int) -> EpisodeSubtitles | None: ...

    async def movie_history(
        self, *, radarr_id: int | None = None, page: int = 1, page_size: int = 50
    ) -> Page[MovieHistoryEntry]:
        """Newest first. With ``radarr_id`` only the history of that film."""
        ...

    async def episode_history(
        self, *, sonarr_episode_id: int | None = None, page: int = 1, page_size: int = 50
    ) -> Page[EpisodeHistoryEntry]:
        """Newest first. With ``sonarr_episode_id`` only the history of that episode."""
        ...

    async def search_movie(
        self, radarr_id: int, *, language: SubtitleLanguage | None = None
    ) -> None:
        """Let the service look for the missing subtitles of a film and load the best hits.

        With ``language`` only that one, whether the profile asks for it or not.
        """
        ...

    async def search_series(self, sonarr_series_id: int) -> None:
        """The same for every episode of a series."""
        ...

    async def search_episode(
        self, sonarr_episode_id: int, *, language: SubtitleLanguage | None = None
    ) -> None:
        """The same for one episode."""
        ...

    async def find_movie_subtitles(self, radarr_id: int) -> tuple[SubtitleCandidate, ...]:
        """Ask the providers what they have for a film, best hit first. Takes a while."""
        ...

    async def find_episode_subtitles(self, sonarr_episode_id: int) -> tuple[SubtitleCandidate, ...]:
        """Ask the providers what they have for an episode, best hit first. Takes a while."""
        ...

    async def download_movie_subtitle(self, radarr_id: int, candidate: SubtitleCandidate) -> None:
        """Load a hit of ``find_movie_subtitles`` for that film."""
        ...

    async def download_episode_subtitle(
        self, sonarr_episode_id: int, candidate: SubtitleCandidate
    ) -> None:
        """Load a hit of ``find_episode_subtitles`` for that episode."""
        ...

    async def jobs(self) -> tuple[SubtitleJob, ...]:
        """The queue of the service: what waits, what runs, and the last jobs that ended."""
        ...

    async def languages(self, *, only_enabled: bool = True) -> tuple[Language, ...]: ...

    async def language_profiles(self) -> tuple[LanguageProfile, ...]: ...

    async def save_language_profile(self, draft: LanguageProfileDraft) -> SavedProfile:
        """Create the profile of this name or change it to match ``draft``, and switch on the
        languages it needs. Other profiles and languages stay as they are. Sends nothing when
        Bazarr holds exactly this already."""
        ...

    async def set_default_language_profile(self, profile_id: int) -> bool:
        """Give new films and new series this profile. ``True``: that changed something."""
        ...

    async def movie_profiles(self) -> dict[int, int | None]:
        """The language profile of every film, by Radarr's number (``None``: no profile)."""
        ...

    async def series_profiles(self) -> dict[int, int | None]:
        """The language profile of every series, by Sonarr's number."""
        ...

    async def assign_movie_profile(self, radarr_ids: Sequence[int], profile_id: int) -> None: ...

    async def assign_series_profile(
        self, sonarr_series_ids: Sequence[int], profile_id: int
    ) -> None: ...
