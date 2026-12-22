"""Interface and data types of the request portal (Seerr).

The portal is where people ask for films and series. Filmarr reads its requests, makes and
decides requests itself, searches through it and reads the problems people report there.

A title is the pair ``(kind, tmdb_id)``, as Seerr keeps it. States carry Seerr's own words.
Raw answers never leave the adapter: whatever the core needs has a field here.
"""

import hashlib
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Protocol, Self

from pydantic import BaseModel, SecretStr, model_validator

from filmarr.integrations.base import IntegrationError, ServiceAdapter, ServiceKind

# --------------------------------------------------------------------------------- states


class TitleKind(StrEnum):
    MOVIE = "movie"
    SERIES = "series"


class RequestStatus(StrEnum):
    """Where a request stands."""

    PENDING = "pending"
    """Waits for somebody to decide."""
    APPROVED = "approved"
    """Approved and handed to Radarr or Sonarr, not there yet."""
    DECLINED = "declined"
    FAILED = "failed"
    """Approved, but handing it to Radarr or Sonarr did not work. Worth a retry."""
    COMPLETED = "completed"
    """Everything that was asked for is there. Jellyseerr before 2.6 never says so."""
    UNKNOWN = "unknown"
    """A state this version of Filmarr does not know."""


class MediaStatus(StrEnum):
    """Where a title (or one season of it) stands in one quality."""

    UNKNOWN = "unknown"
    """Seerr knows the title, nothing was asked for and nothing is there."""
    PENDING = "pending"
    """Asked for, waits for a decision."""
    PROCESSING = "processing"
    """Approved and on its way."""
    PARTIALLY_AVAILABLE = "partially_available"
    AVAILABLE = "available"
    BLOCKLISTED = "blocklisted"
    """Nobody may ask for it (called "blacklisted" before Seerr 3)."""
    DELETED = "deleted"
    """Was there once and is gone again."""

    @property
    def in_library(self) -> bool:
        """At least a part of it is there."""
        return self in (MediaStatus.PARTIALLY_AVAILABLE, MediaStatus.AVAILABLE)

    @property
    def requested(self) -> bool:
        """Asked for and not there yet."""
        return self in (MediaStatus.PENDING, MediaStatus.PROCESSING)


class RequestFilter(StrEnum):
    """What ``list_requests`` can narrow down to. Seerr has no filter for declined requests."""

    ALL = "all"
    PENDING = "pending"
    APPROVED = "approved"
    """Approved, whether the title has arrived or not."""
    PROCESSING = "processing"
    """Approved and the title is not there yet."""
    AVAILABLE = "available"
    """Completed and the title is there."""
    UNAVAILABLE = "unavailable"
    """Pending or approved, and the title is not there yet."""
    FAILED = "failed"
    COMPLETED = "completed"
    """Not before Jellyseerr 2.6."""
    DELETED = "deleted"
    """Completed, but the title is gone again. Not before Jellyseerr 2.6."""


class RequestSort(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"


class IssueType(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLES = "subtitles"
    OTHER = "other"


class IssueStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class IssueFilter(StrEnum):
    ALL = "all"
    OPEN = "open"
    RESOLVED = "resolved"


class WebhookEventType(StrEnum):
    """What Seerr reports through the webhook, in its own words."""

    MEDIA_PENDING = "media_pending"
    """A new request waits for a decision."""
    MEDIA_APPROVED = "media_approved"
    MEDIA_AUTO_APPROVED = "media_auto_approved"
    """A new request that needed no decision."""
    MEDIA_AUTO_REQUESTED = "media_auto_requested"
    MEDIA_DECLINED = "media_declined"
    MEDIA_AVAILABLE = "media_available"
    MEDIA_FAILED = "media_failed"
    ISSUE_CREATED = "issue_created"
    ISSUE_COMMENT = "issue_comment"
    ISSUE_RESOLVED = "issue_resolved"
    ISSUE_REOPENED = "issue_reopened"
    TEST_NOTIFICATION = "test_notification"
    """Somebody pressed "Test" in Seerr. Carries no title."""
    UNKNOWN = "unknown"
    """An event this version of Filmarr does not know."""


class RefusalReason(StrEnum):
    """Why Seerr (or the adapter on its behalf) said no. See ``PortalRefusedError``."""

    NO_PERMISSION = "no_permission"
    QUOTA_EXCEEDED = "quota_exceeded"
    BLOCKLISTED = "blocklisted"
    ALREADY_REQUESTED = "already_requested"
    NOTHING_TO_REQUEST = "nothing_to_request"
    """Every season that was asked for is already requested or there."""
    WRONG_STATE = "wrong_state"
    """Only waiting requests can be decided, only failed ones retried."""
    UNKNOWN_SERVER = "unknown_server"
    """The Radarr or Sonarr that was wished for does not exist in Seerr, or not for this
    quality."""
    WEBHOOK_IN_USE = "webhook_in_use"
    """Seerr's one webhook already points somewhere else."""
    OTHER = "other"


# --------------------------------------------------------------------------------- errors


class PortalRefusedError(IntegrationError):
    """Seerr understood the wish and said no. Trying again does not help.

    ``reason`` is for the code, ``detail`` is Seerr's own sentence (English) where it gave one.
    """

    def __init__(
        self,
        message: str,
        *,
        reason: RefusalReason,
        detail: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code)
        self.reason = reason
        self.detail = detail


class PortalNotFoundError(IntegrationError):
    """The request, person or problem that was to be changed does not exist (any more)."""


# --------------------------------------------------------------------------------- titles


class QualityState(BaseModel):
    """How far a title is in one quality, and where Seerr sent it."""

    status: MediaStatus = MediaStatus.UNKNOWN
    server_id: int | None = None
    """The Radarr or Sonarr the title went to, as ``PortalServer.id``. ``None`` until Seerr
    has handed it over."""
    server_item_id: int | None = None
    """Id of the film or series inside that Radarr or Sonarr."""
    jellyfin_media_id: str | None = None
    """Id of the title in Jellyfin once Seerr has found it there: 32 hex digits, lower case,
    no dashes."""


class MediaSeason(BaseModel):
    season_number: int
    status: MediaStatus = MediaStatus.UNKNOWN
    status_4k: MediaStatus = MediaStatus.UNKNOWN


class PortalMedia(BaseModel):
    """What Seerr keeps about one title. It only exists once somebody asked for the title or
    Seerr found it in the library."""

    id: int
    kind: TitleKind
    tmdb_id: int
    tvdb_id: int | None = None
    imdb_id: str | None = None
    standard: QualityState = QualityState()
    four_k: QualityState = QualityState()
    seasons: tuple[MediaSeason, ...] = ()
    """Series only, and only the seasons Seerr has heard of. Empty in ``list_requests``:
    Seerr leaves the seasons of the title out there, ``get_request`` has them."""
    added_at: datetime | None = None
    """When the title arrived in the library, if Seerr noticed."""
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def state(self, *, is_4k: bool = False) -> QualityState:
        return self.four_k if is_4k else self.standard


# -------------------------------------------------------------------------------- persons


class PortalUser(BaseModel):
    """A person in Seerr."""

    id: int
    display_name: str
    email: str | None = None
    jellyfin_username: str | None = None
    jellyfin_user_id: str | None = None
    """Id of the Jellyfin account: 32 hex digits, lower case, no dashes."""
    is_admin: bool = False
    can_request: bool = False
    """May ask for films, for series or for both (standard quality)."""
    auto_approve: bool = False
    """Requests of this person need no decision: for films, for series or for both (standard
    quality). Seerr decides per request, so the state of a new request is the truth."""
    request_count: int | None = None
    """``None`` where Seerr does not say."""
    created_at: datetime | None = None


# ------------------------------------------------------------------------------- requests


class RequestedSeason(BaseModel):
    season_number: int
    status: RequestStatus


class MediaRequest(BaseModel):
    """One request for a film, or for seasons of a series, in one quality."""

    id: int
    kind: TitleKind
    status: RequestStatus
    is_4k: bool = False
    media: PortalMedia
    seasons: tuple[RequestedSeason, ...] = ()
    """The seasons that were asked for. Empty for films."""
    requested_by: PortalUser | None = None
    decided_by: PortalUser | None = None
    """Who approved, declined or last changed it. ``None`` while nobody has. Seerr keeps no
    time for the decision: ``updated_at`` is the closest there is."""
    created_at: datetime
    updated_at: datetime
    server_id: int | None = None
    """The Radarr or Sonarr that was wished for (``PortalServer.id``). ``None`` means Seerr's
    default server. Where the title really went is ``state.server_id``."""
    profile_id: int | None = None
    """Wished quality profile, an id of that Radarr or Sonarr."""
    profile_name: str | None = None
    """Only in ``list_requests``, and only while Seerr reaches the Radarr or Sonarr."""
    root_folder: str | None = None
    language_profile_id: int | None = None
    tags: tuple[int, ...] = ()
    is_auto_request: bool = False
    """Made by Seerr itself from somebody's watchlist."""

    @property
    def tmdb_id(self) -> int:
        return self.media.tmdb_id

    @property
    def tvdb_id(self) -> int | None:
        return self.media.tvdb_id

    @property
    def state(self) -> QualityState:
        """Where the title stands in the quality of this request."""
        return self.media.state(is_4k=self.is_4k)


class NewRequest(BaseModel):
    """What ``create_request`` needs."""

    kind: TitleKind
    tmdb_id: int
    seasons: tuple[int, ...] | None = None
    """Series only: the numbers of the seasons, ``None`` for all of them. Seerr leaves out
    seasons that are already requested or there."""
    is_4k: bool = False
    user_id: int | None = None
    """The person in whose name it is asked. ``None`` is the owner of the API key."""
    approve: bool = False
    """``False``: Seerr treats the request as if the person had made it. Their rights, their
    quota and their automatic approval count. ``True``: the owner of the API key asks for the
    person, so the request is approved at once (the quota of the person still counts).
    Without ``user_id`` the owner asks for themselves, which is approved at once as well."""
    server_id: int | None = None
    """Wish for a Radarr or Sonarr other than Seerr's default: ``PortalServer.id``."""
    profile_id: int | None = None
    root_folder: str | None = None
    language_profile_id: int | None = None
    """Sonarr 3 only."""
    tags: tuple[int, ...] | None = None

    @model_validator(mode="after")
    def _seasons_belong_to_series(self) -> Self:
        if self.seasons is not None:
            if self.kind is TitleKind.MOVIE:
                raise ValueError("a film has no seasons")
            if not self.seasons:
                raise ValueError("no seasons given, use None for all of them")
        return self

    @property
    def has_wishes(self) -> bool:
        """Whether a server, profile, folder or tags are wished for."""
        return any(
            value is not None
            for value in (
                self.server_id,
                self.profile_id,
                self.root_folder,
                self.language_profile_id,
                self.tags,
            )
        )


class RequestCounts(BaseModel):
    """How many requests there are. The states overlap, see ``RequestFilter``."""

    total: int
    movies: int
    series: int
    pending: int
    approved: int
    declined: int
    failed: int
    processing: int
    available: int
    completed: int


class Page[T](BaseModel):
    """One page of a longer list."""

    items: tuple[T, ...]
    total: int
    """Entries on all pages together."""
    page: int
    """Counted from 1."""
    pages: int
    page_size: int

    @property
    def has_more(self) -> bool:
        """Whether a later page has entries."""
        return self.page < self.pages


# ----------------------------------------------------------------------- search and details


class SearchResult(BaseModel):
    kind: TitleKind
    tmdb_id: int
    title: str
    original_title: str | None = None
    year: int | None = None
    release_date: date | None = None
    """First showing of a film, first episode of a series."""
    overview: str = ""
    poster_url: str | None = None
    original_language: str | None = None
    media: PortalMedia | None = None
    """``None``: nobody has asked for it and it is not there."""

    def status(self, *, is_4k: bool = False) -> MediaStatus:
        """Whether it is already there or asked for: see ``MediaStatus.in_library`` and
        ``MediaStatus.requested``."""
        return self.media.state(is_4k=is_4k).status if self.media else MediaStatus.UNKNOWN


class TitleDetails(BaseModel):
    """What films and series have in common."""

    tmdb_id: int
    tvdb_id: int | None = None
    imdb_id: str | None = None
    title: str
    original_title: str | None = None
    year: int | None = None
    release_date: date | None = None
    """First showing of a film, first episode of a series."""
    overview: str = ""
    poster_url: str | None = None
    original_language: str | None = None
    genres: tuple[str, ...] = ()
    runtime: timedelta | None = None
    """Of the film, or of a usual episode."""
    release_status: str | None = None
    """TMDB's word: "Released", "Post Production", "Returning Series", "Ended", ..."""
    media: PortalMedia | None = None
    """``None``: nobody has asked for it and it is not there."""
    requests: tuple[MediaRequest, ...] = ()
    """Every request for the title that Seerr still has, whatever its state."""

    def status(self, *, is_4k: bool = False) -> MediaStatus:
        return self.media.state(is_4k=is_4k).status if self.media else MediaStatus.UNKNOWN


class MovieDetails(TitleDetails):
    @property
    def kind(self) -> TitleKind:
        return TitleKind.MOVIE


class SeriesSeason(BaseModel):
    season_number: int
    """0 are the specials."""
    name: str | None = None
    episode_count: int = 0
    air_date: date | None = None
    poster_url: str | None = None
    status: MediaStatus = MediaStatus.UNKNOWN
    status_4k: MediaStatus = MediaStatus.UNKNOWN


class SeriesDetails(TitleDetails):
    last_air_date: date | None = None
    season_count: int = 0
    episode_count: int = 0
    seasons: tuple[SeriesSeason, ...] = ()

    @property
    def kind(self) -> TitleKind:
        return TitleKind.SERIES


# -------------------------------------------------------------------------------- servers


class PortalServer(BaseModel):
    """A Radarr or Sonarr as Seerr has it in its settings.

    Requests and titles name it by ``id``. To find the matching connection of Filmarr compare
    ``api_key_fingerprint`` (the address can differ, both may reach the service another way).
    """

    id: int
    """Unique per kind only: Radarr 0 and Sonarr 0 are two servers."""
    kind: ServiceKind
    name: str
    is_4k: bool = False
    is_default: bool = False
    base_url: str
    """How Seerr reaches it."""
    api_key_fingerprint: str | None = None
    """``api_key_fingerprint`` of the key Seerr uses. The key itself stays in the adapter."""
    default_profile_id: int | None = None
    default_root_folder: str | None = None


def api_key_fingerprint(api_key: str | SecretStr) -> str:
    """A value that is the same for the same API key and does not give the key away."""
    value = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
    return hashlib.sha256(value.strip().encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------- problems


class IssueComment(BaseModel):
    id: int
    message: str
    author: PortalUser | None = None
    created_at: datetime | None = None


class Issue(BaseModel):
    """A problem somebody reported for a title."""

    id: int
    type: IssueType
    status: IssueStatus
    media: PortalMedia
    season: int | None = None
    """``None``: the whole title."""
    episode: int | None = None
    """``None``: the whole season."""
    reported_by: PortalUser | None = None
    changed_by: PortalUser | None = None
    """Who last resolved or reopened it."""
    comments: tuple[IssueComment, ...] = ()
    """The first comment is the report itself. Complete only from ``get_issue``: in
    ``list_issues`` Jellyseerr 2 sends none and Seerr 3 sends them without authors."""
    created_at: datetime
    updated_at: datetime


# -------------------------------------------------------------------------------- webhook


class WebhookEvent(BaseModel):
    """One message of Seerr's webhook, read with Filmarr's template.

    It says that something happened and to which title. Seerr sends names, not ids of people,
    and sends less the older it is: read the request or the problem again for the full picture.
    """

    type: WebhookEventType
    subject: str | None = None
    """Title and year as Seerr words it, "Dune (2021)"."""
    message: str | None = None
    kind: TitleKind | None = None
    tmdb_id: int | None = None
    tvdb_id: int | None = None
    imdb_id: str | None = None
    """Seerr 3.2 and newer."""
    media_status: MediaStatus | None = None
    media_status_4k: MediaStatus | None = None
    jellyfin_media_id: str | None = None
    """Seerr 3.2 and newer. 32 hex digits, lower case, no dashes."""
    request_id: int | None = None
    requested_by: str | None = None
    """Display name."""
    seasons: tuple[int, ...] = ()
    """The seasons a request is about."""
    issue_id: int | None = None
    issue_type: IssueType | None = None
    issue_status: IssueStatus | None = None
    issue_season: int | None = None
    issue_episode: int | None = None
    reported_by: str | None = None
    comment: str | None = None
    commented_by: str | None = None


class WebhookState(BaseModel):
    """What Seerr's webhook is set to, seen from the address Filmarr wants it to call."""

    enabled: bool = False
    points_here: bool = False
    other_target: str | None = None
    """Host the webhook calls instead, if it is not Filmarr. Never the whole address, it can
    carry a token."""
    template_current: bool = False
    """Seerr holds exactly ``webhook_template()`` and will be able to send it."""
    events_complete: bool = False
    """Every kind of event Filmarr reads is switched on."""
    authorization_current: bool = False
    """Seerr sends the ``Authorization`` value Filmarr expects (or none, if none is
    expected)."""

    @property
    def installed(self) -> bool:
        return (
            self.enabled
            and self.points_here
            and self.template_current
            and self.events_complete
            and self.authorization_current
        )


# ------------------------------------------------------------------------------ interface


class RequestPortal(ServiceAdapter, Protocol):
    """What the core asks of the request portal.

    Besides the errors of ``integrations.base`` the methods raise ``PortalRefusedError`` when
    Seerr says no for a reason, and ``PortalNotFoundError`` when the thing to change is gone.
    Reading one thing that does not exist answers ``None``.

    ``acting_user_id`` lets a change happen as a person of Seerr instead of as the owner of the
    API key: Seerr then checks the rights of that person and writes their name next to it.
    """

    # requests

    async def list_requests(
        self,
        *,
        only: RequestFilter = RequestFilter.ALL,
        kind: TitleKind | None = None,
        requested_by: int | None = None,
        sort: RequestSort = RequestSort.ADDED,
        descending: bool = True,
        take: int = 50,
        skip: int = 0,
    ) -> Page[MediaRequest]:
        """Requests, newest first by default. ``requested_by`` is the id of a person."""
        ...

    async def get_request(self, request_id: int) -> MediaRequest | None: ...

    async def count_requests(self) -> RequestCounts: ...

    async def create_request(self, new: NewRequest) -> MediaRequest:
        """Ask for a film, a series or some seasons. The answer says whether it waits or was
        approved at once."""
        ...

    async def approve_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> MediaRequest:
        """Only a waiting request can be approved."""
        ...

    async def decline_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> MediaRequest:
        """Only a waiting request can be declined."""
        ...

    async def retry_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> MediaRequest:
        """Hand a failed request to Radarr or Sonarr once more."""
        ...

    async def delete_request(self, request_id: int, *, acting_user_id: int | None = None) -> None:
        """Remove the request from Seerr. Films, series and files stay where they are."""
        ...

    # search and details

    async def search(
        self, query: str, *, language: str = "de", page: int = 1
    ) -> Page[SearchResult]:
        """Films and series for a text. ``total`` also counts the people and collections
        Seerr found and this method leaves out."""
        ...

    async def get_movie(self, tmdb_id: int, *, language: str = "de") -> MovieDetails: ...

    async def get_series(self, tmdb_id: int, *, language: str = "de") -> SeriesDetails: ...

    # persons and servers

    async def list_users(self, *, take: int = 50, skip: int = 0) -> Page[PortalUser]: ...

    async def get_user(self, user_id: int) -> PortalUser | None: ...

    async def list_servers(self) -> tuple[PortalServer, ...]:
        """The Radarr and Sonarr servers Seerr sends requests to."""
        ...

    # reported problems

    async def list_issues(
        self,
        *,
        only: IssueFilter = IssueFilter.OPEN,
        sort: RequestSort = RequestSort.ADDED,
        take: int = 50,
        skip: int = 0,
    ) -> Page[Issue]: ...

    async def get_issue(self, issue_id: int) -> Issue | None: ...

    async def comment_issue(
        self, issue_id: int, message: str, *, acting_user_id: int | None = None
    ) -> Issue: ...

    async def resolve_issue(self, issue_id: int, *, acting_user_id: int | None = None) -> Issue: ...

    async def reopen_issue(self, issue_id: int, *, acting_user_id: int | None = None) -> Issue: ...

    # webhook

    def webhook_template(self) -> str:
        """The JSON text Seerr has to hold as "JSON Payload" so that ``parse_webhook`` can
        read what it sends."""
        ...

    def parse_webhook(self, payload: object) -> WebhookEvent:
        """Read the decoded JSON body of a message Seerr sent with ``webhook_template()``.

        Raises ``IntegrationResponseError`` if the body was not made with that template.
        """
        ...

    async def get_webhook(
        self, url: str, *, authorization: SecretStr | None = None
    ) -> WebhookState:
        """Compare Seerr's webhook with what ``install_webhook`` would set."""
        ...

    async def install_webhook(
        self, url: str, *, authorization: SecretStr | None = None, replace: bool = False
    ) -> WebhookState:
        """Point Seerr's webhook at ``url`` with Filmarr's template and events.

        ``authorization`` is sent by Seerr as the ``Authorization`` header of every message.
        Seerr has a single webhook: if it is in use for something else this refuses with
        ``RefusalReason.WEBHOOK_IN_USE`` unless ``replace`` is set.
        """
        ...

    async def remove_webhook(self, url: str) -> bool:
        """Switch the webhook off again if it points at ``url``. ``False``: it did not, and
        nothing was changed."""
        ...
