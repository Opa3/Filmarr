"""Adapter for Seerr, the request portal (formerly Jellyseerr and Overseerr).

Written against the source and the OpenAPI description of Seerr 3.0 to 3.5 and Jellyseerr 2.0
to 2.7. Where the versions differ, the place that deals with it says so; ``docs/seerr.md``
has the list.

Three things about Seerr shape this module:

- It checks every request against its OpenAPI description. A ``+`` for a space, an unescaped
  reserved character or a parameter it does not know is refused with HTTP 400, so query
  strings are built here and only parameters every supported version knows are sent.
- It says why it refuses in the body of the answer, and uses the same HTTP status for
  different things. The shared HTTP helper only looks at the status, so a response hook keeps
  Seerr's sentence and ``_explain`` turns both into the right error.
- Requests and problems carry ids, never titles. Names come from ``get_movie`` and
  ``get_series``.
"""

import hmac
import json
import logging
import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from functools import partial
from types import TracebackType
from typing import Annotated, Any, ClassVar, Self
from urllib.parse import quote, urlsplit

import httpx
from pydantic import AfterValidator, BaseModel, ConfigDict, SecretStr, ValidationError
from pydantic.alias_generators import to_camel

from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationRateLimitError,
    IntegrationResponseError,
    IntegrationUnavailableError,
    ServiceKind,
    ServiceStatus,
)
from filmarr.integrations.http import build_client, request
from filmarr.integrations.portal.base import (
    Issue,
    IssueComment,
    IssueFilter,
    IssueStatus,
    IssueType,
    MediaRequest,
    MediaSeason,
    MediaStatus,
    MovieDetails,
    NewRequest,
    Page,
    PortalMedia,
    PortalNotFoundError,
    PortalRefusedError,
    PortalServer,
    PortalUser,
    QualityState,
    RefusalReason,
    RequestCounts,
    RequestedSeason,
    RequestFilter,
    RequestSort,
    RequestStatus,
    SearchResult,
    SeriesDetails,
    SeriesSeason,
    TitleKind,
    WebhookEvent,
    WebhookEventType,
    WebhookState,
    api_key_fingerprint,
)
from filmarr.logging import redact, register_secret

logger = logging.getLogger(__name__)

API = "/api/v1"
POSTER_BASE = "https://image.tmdb.org/t/p/w600_and_h900_bestv2"
"""Seerr passes TMDB's image paths on. This is the size its own notifications use."""
SEARCH_PAGE_SIZE = 20
"""TMDB's fixed page size, which Seerr hands through."""

WEBHOOK_TEMPLATE_VERSION = 1
WEBHOOK_EVENTS = 2 | 4 | 8 | 16 | 64 | 128 | 256 | 512 | 1024 | 2048
"""Seerr's notification types Filmarr reads: request pending, approved, available, failed,
declined and auto-approved; problem created, commented, resolved and reopened."""

_WEBHOOK_TEMPLATE: dict[str, Any] = {
    "filmarr": WEBHOOK_TEMPLATE_VERSION,
    "notification_type": "{{notification_type}}",
    "subject": "{{subject}}",
    "message": "{{message}}",
    "{{media}}": {
        "media_type": "{{media_type}}",
        "tmdbId": "{{media_tmdbid}}",
        "tvdbId": "{{media_tvdbid}}",
        "imdbId": "{{media_imdbid}}",
        "status": "{{media_status}}",
        "status4k": "{{media_status4k}}",
        "jellyfinMediaId": "{{media_jellyfinMediaId}}",
    },
    "{{request}}": {
        "request_id": "{{request_id}}",
        "requestedBy_username": "{{requestedBy_username}}",
    },
    "{{issue}}": {
        "issue_id": "{{issue_id}}",
        "issue_type": "{{issue_type}}",
        "issue_status": "{{issue_status}}",
        "reportedBy_username": "{{reportedBy_username}}",
    },
    "{{comment}}": {
        "comment_message": "{{comment_message}}",
        "commentedBy_username": "{{commentedBy_username}}",
    },
    "{{extra}}": [],
}
"""Seerr fills ``{{name}}`` in text values and turns the keys ``{{media}}``, ``{{request}}``,
``{{issue}}``, ``{{comment}}`` and ``{{extra}}`` into ``media`` and so on (``null`` if the
event has none). Every value arrives as text. A variable an older Seerr does not know stays as
it is written here. The number under ``filmarr`` passes untouched and tells ``parse_webhook``
that the message was made with this template."""

_WEBHOOK_PATH = "/settings/notifications/webhook"

# Seerr's permission bits (server/lib/permissions.ts). ADMIN includes everything.
_ADMIN = 2
_MANAGE_REQUESTS = 16
_REQUEST = 32
_AUTO_APPROVE = 128
_AUTO_APPROVE_MOVIE = 256
_AUTO_APPROVE_TV = 512
_REQUEST_ADVANCED = 8192
_REQUEST_MOVIE = 262144
_REQUEST_TV = 524288

_REQUEST_STATUS = {
    1: RequestStatus.PENDING,
    2: RequestStatus.APPROVED,
    3: RequestStatus.DECLINED,
    4: RequestStatus.FAILED,
    5: RequestStatus.COMPLETED,
}
_MEDIA_STATUS = {
    1: MediaStatus.UNKNOWN,
    2: MediaStatus.PENDING,
    3: MediaStatus.PROCESSING,
    4: MediaStatus.PARTIALLY_AVAILABLE,
    5: MediaStatus.AVAILABLE,
    6: MediaStatus.BLOCKLISTED,
    7: MediaStatus.DELETED,
}
_ISSUE_TYPE = {1: IssueType.VIDEO, 2: IssueType.AUDIO, 3: IssueType.SUBTITLES, 4: IssueType.OTHER}
_ISSUE_STATUS = {1: IssueStatus.OPEN, 2: IssueStatus.RESOLVED}
_KINDS = {"movie": TitleKind.MOVIE, "tv": TitleKind.SERIES}
_MEDIA_TYPES = {kind: word for word, kind in _KINDS.items()}

_REFUSAL_WORDS = {
    RefusalReason.NO_PERMISSION: "not allowed",
    RefusalReason.QUOTA_EXCEEDED: "the quota is used up",
    RefusalReason.BLOCKLISTED: "the title is blocklisted",
    RefusalReason.ALREADY_REQUESTED: "the title is already requested",
    RefusalReason.NOTHING_TO_REQUEST: "every season asked for is already requested or there",
    RefusalReason.WRONG_STATE: "the request is not in a state that allows this",
    RefusalReason.UNKNOWN_SERVER: "the server wished for does not exist",
    RefusalReason.WEBHOOK_IN_USE: "the webhook is already used for something else",
    RefusalReason.OTHER: "refused",
}

_SAID = "filmarr.seerr.said"
"""Key in the extensions of a request under which the response hook finds its ``_Said``."""
_MAX_SENTENCE = 200
_ADDRESS = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
_GONE = re.compile(r"not found|could not find any entity", re.IGNORECASE)
_PLACEHOLDER = re.compile(r"\{\{\w+\}\}")
_RELEASE = re.compile(r"v?(\d+)\.(\d+)(?:\.(\d+))?")


# ------------------------------------------------------------------- what Seerr sends (raw)


def _alias(name: str) -> str:
    """Seerr writes ``is4k`` and ``status4k`` where ``to_camel`` would write ``status4K``."""
    return to_camel(name).replace("4K", "4k")


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


_Utc = Annotated[datetime, AfterValidator(_as_utc)]


class _Raw(BaseModel):
    """Only what Filmarr reads. Seerr sends much more, and more with every version."""

    model_config = ConfigDict(extra="ignore", alias_generator=_alias)


class _RawUser(_Raw):
    id: int
    email: str | None = None
    username: str | None = None
    plex_username: str | None = None
    jellyfin_username: str | None = None
    display_name: str | None = None
    jellyfin_user_id: str | None = None
    permissions: int | None = None
    request_count: int | None = None
    created_at: _Utc | None = None


class _RawMediaSeason(_Raw):
    season_number: int
    status: int | None = None
    status_4k: int | None = None


class _RawMedia(_Raw):
    id: int
    media_type: str
    tmdb_id: int
    tvdb_id: int | None = None
    imdb_id: str | None = None
    status: int | None = None
    status_4k: int | None = None
    seasons: tuple[_RawMediaSeason, ...] | None = None
    service_id: int | None = None
    service_id_4k: int | None = None
    external_service_id: int | None = None
    external_service_id_4k: int | None = None
    jellyfin_media_id: str | None = None
    jellyfin_media_id_4k: str | None = None
    media_added_at: _Utc | None = None
    created_at: _Utc | None = None
    updated_at: _Utc | None = None


class _RawRequestedSeason(_Raw):
    season_number: int
    status: int | None = None


class _RawRequest(_Raw):
    id: int
    status: int
    type: str | None = None
    is_4k: bool | None = None
    media: _RawMedia | None = None
    seasons: tuple[_RawRequestedSeason, ...] | None = None
    requested_by: _RawUser | None = None
    modified_by: _RawUser | None = None
    created_at: _Utc
    updated_at: _Utc
    server_id: int | None = None
    profile_id: int | None = None
    profile_name: str | None = None
    root_folder: str | None = None
    language_profile_id: int | None = None
    tags: tuple[int, ...] | None = None
    is_auto_request: bool | None = None


class _RawMediaInfo(_RawMedia):
    """The title as details carry it: with every request for it."""

    requests: tuple[_RawRequest, ...] | None = None


class _RawId(_Raw):
    id: int


class _RawPageInfo(_Raw):
    pages: int = 0
    page_size: int = 0
    results: int = 0
    page: int = 1


class _RawRequestPage(_Raw):
    page_info: _RawPageInfo
    results: tuple[_RawRequest, ...]


class _RawUserPage(_Raw):
    page_info: _RawPageInfo
    results: tuple[_RawUser, ...]


class _RawCounts(_Raw):
    total: int
    movie: int = 0
    tv: int = 0
    pending: int = 0
    approved: int = 0
    declined: int = 0
    processing: int = 0
    available: int = 0
    completed: int | None = None


class _RawSearchResult(_Raw):
    id: int
    media_type: str
    title: str | None = None
    name: str | None = None
    original_title: str | None = None
    original_name: str | None = None
    release_date: str | None = None
    first_air_date: str | None = None
    overview: str | None = None
    poster_path: str | None = None
    original_language: str | None = None
    media_info: _RawMedia | None = None


class _RawSearchPage(_Raw):
    page: int = 1
    total_pages: int = 0
    total_results: int = 0
    results: tuple[_RawSearchResult, ...]


class _RawGenre(_Raw):
    name: str | None = None


class _RawExternalIds(_Raw):
    imdb_id: str | None = None
    tvdb_id: int | None = None


class _RawMovie(_Raw):
    id: int
    title: str
    original_title: str | None = None
    imdb_id: str | None = None
    overview: str | None = None
    release_date: str | None = None
    runtime: int | None = None
    genres: tuple[_RawGenre, ...] | None = None
    poster_path: str | None = None
    original_language: str | None = None
    status: str | None = None
    external_ids: _RawExternalIds | None = None
    media_info: _RawMediaInfo | None = None


class _RawSeriesSeason(_Raw):
    season_number: int
    name: str | None = None
    episode_count: int | None = None
    air_date: str | None = None
    poster_path: str | None = None


class _RawSeries(_Raw):
    id: int
    name: str
    original_name: str | None = None
    overview: str | None = None
    first_air_date: str | None = None
    last_air_date: str | None = None
    episode_run_time: tuple[int, ...] | None = None
    genres: tuple[_RawGenre, ...] | None = None
    seasons: tuple[_RawSeriesSeason, ...] | None = None
    number_of_seasons: int | None = None
    number_of_episodes: int | None = None
    poster_path: str | None = None
    original_language: str | None = None
    status: str | None = None
    external_ids: _RawExternalIds | None = None
    media_info: _RawMediaInfo | None = None


class _RawComment(_Raw):
    id: int
    message: str | None = None
    user: _RawUser | None = None
    created_at: _Utc | None = None


class _RawIssue(_Raw):
    id: int
    issue_type: int | None = None
    status: int | None = None
    problem_season: int | None = None
    problem_episode: int | None = None
    media: _RawMedia | None = None
    created_by: _RawUser | None = None
    modified_by: _RawUser | None = None
    comments: tuple[_RawComment, ...] | None = None
    created_at: _Utc
    updated_at: _Utc


class _RawIssuePage(_Raw):
    page_info: _RawPageInfo
    results: tuple[_RawIssue, ...]


class _RawServer(_Raw):
    """An entry of ``/settings/radarr`` or ``/settings/sonarr``."""

    id: int
    name: str | None = None
    hostname: str | None = None
    port: int | None = None
    api_key: SecretStr | None = None
    use_ssl: bool | None = None
    base_url: str | None = None
    is_4k: bool | None = None
    is_default: bool | None = None
    active_profile_id: int | None = None
    active_directory: str | None = None


class _RawService(_Raw):
    """An entry of ``/service/radarr`` or ``/service/sonarr``, which carries no secrets."""

    id: int
    is_4k: bool | None = None


class _RawStatus(_Raw):
    version: str


class _RawMainSettings(_Raw):
    application_title: str | None = None


class _RawWebhookOptions(_Raw):
    webhook_url: str | None = None
    auth_header: str | None = None
    json_payload: Any = None
    """Text when the template is stored the way Seerr can send it, see ``_stored_template``."""


class _RawWebhook(_Raw):
    enabled: bool | None = None
    types: int | None = None
    options: _RawWebhookOptions = _RawWebhookOptions()


# ------------------------------------------------------------------ raw to Filmarr's types


class _UnexpectedAnswerError(ValueError):
    """Seerr's answer has the right shape and still makes no sense."""


_reported_states: set[tuple[str, int]] = set()


def _state[S](table: Mapping[int, S], value: int | None, default: S, what: str) -> S:
    if value is None:
        return default
    found = table.get(value)
    if found is None:
        if (what, value) not in _reported_states:
            _reported_states.add((what, value))
            logger.warning("Seerr reports a %s that Filmarr does not know: %s", what, value)
        return default
    return found


def _kind(word: str) -> TitleKind:
    try:
        return _KINDS[word]
    except KeyError:
        raise _UnexpectedAnswerError(f"neither a film nor a series: {word[:20]!r}") from None


def _jellyfin_id(value: str | None) -> str | None:
    cleaned = (value or "").replace("-", "").strip().lower()
    return cleaned or None


def _date(value: str | None) -> date | None:
    """TMDB sends ``2021-09-15``, an empty text or nothing."""
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _poster(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith("https://"):
        return path
    return f"{POSTER_BASE}{path}" if path.startswith("/") else None


def _media(raw: _RawMedia) -> PortalMedia:
    return PortalMedia(
        id=raw.id,
        kind=_kind(raw.media_type),
        tmdb_id=raw.tmdb_id,
        tvdb_id=raw.tvdb_id or None,
        imdb_id=raw.imdb_id or None,
        standard=QualityState(
            status=_state(_MEDIA_STATUS, raw.status, MediaStatus.UNKNOWN, "state of a title"),
            server_id=raw.service_id,
            server_item_id=raw.external_service_id,
            jellyfin_media_id=_jellyfin_id(raw.jellyfin_media_id),
        ),
        four_k=QualityState(
            status=_state(_MEDIA_STATUS, raw.status_4k, MediaStatus.UNKNOWN, "state of a title"),
            server_id=raw.service_id_4k,
            server_item_id=raw.external_service_id_4k,
            jellyfin_media_id=_jellyfin_id(raw.jellyfin_media_id_4k),
        ),
        seasons=tuple(
            MediaSeason(
                season_number=season.season_number,
                status=_state(
                    _MEDIA_STATUS, season.status, MediaStatus.UNKNOWN, "state of a season"
                ),
                status_4k=_state(
                    _MEDIA_STATUS, season.status_4k, MediaStatus.UNKNOWN, "state of a season"
                ),
            )
            for season in sorted(raw.seasons or (), key=lambda season: season.season_number)
        ),
        added_at=raw.media_added_at,
        created_at=raw.created_at,
        updated_at=raw.updated_at,
    )


def _user(raw: _RawUser) -> PortalUser:
    permissions = raw.permissions or 0
    admin = bool(permissions & _ADMIN)
    names = (raw.display_name, raw.username, raw.jellyfin_username, raw.plex_username, raw.email)
    return PortalUser(
        id=raw.id,
        display_name=next((name.strip() for name in names if name and name.strip()), f"#{raw.id}"),
        email=raw.email or None,
        jellyfin_username=raw.jellyfin_username or None,
        jellyfin_user_id=_jellyfin_id(raw.jellyfin_user_id),
        is_admin=admin,
        can_request=admin or bool(permissions & (_REQUEST | _REQUEST_MOVIE | _REQUEST_TV)),
        auto_approve=admin
        or bool(
            permissions
            & (_MANAGE_REQUESTS | _AUTO_APPROVE | _AUTO_APPROVE_MOVIE | _AUTO_APPROVE_TV)
        ),
        request_count=raw.request_count,
        created_at=raw.created_at,
    )


def _may_choose_target(raw: _RawUser) -> bool:
    """Whether Seerr lets this person pick the server, profile and folder of a request."""
    return bool((raw.permissions or 0) & (_ADMIN | _MANAGE_REQUESTS | _REQUEST_ADVANCED))


def _request(raw: _RawRequest, media: PortalMedia | None = None) -> MediaRequest:
    """``media`` is the title a request hangs on when it comes nested in that title."""
    if raw.media is not None:
        media = _media(raw.media)
    if media is None:
        raise _UnexpectedAnswerError("request without a title")
    return MediaRequest(
        id=raw.id,
        kind=_kind(raw.type) if raw.type else media.kind,
        status=_state(_REQUEST_STATUS, raw.status, RequestStatus.UNKNOWN, "state of a request"),
        is_4k=bool(raw.is_4k),
        media=media,
        seasons=tuple(
            RequestedSeason(
                season_number=season.season_number,
                status=_state(
                    _REQUEST_STATUS, season.status, RequestStatus.UNKNOWN, "state of a request"
                ),
            )
            for season in sorted(raw.seasons or (), key=lambda season: season.season_number)
        ),
        requested_by=_user(raw.requested_by) if raw.requested_by else None,
        decided_by=_user(raw.modified_by) if raw.modified_by else None,
        created_at=raw.created_at,
        updated_at=raw.updated_at,
        server_id=raw.server_id,
        profile_id=raw.profile_id,
        profile_name=raw.profile_name or None,
        root_folder=raw.root_folder or None,
        language_profile_id=raw.language_profile_id,
        tags=tuple(raw.tags or ()),
        is_auto_request=bool(raw.is_auto_request),
    )


def _page[T](info: _RawPageInfo, items: tuple[T, ...], take: int) -> Page[T]:
    return Page(
        items=items,
        total=info.results,
        page=max(info.page, 1),
        pages=info.pages,
        page_size=info.page_size or take,
    )


def _search_result(raw: _RawSearchResult) -> SearchResult | None:
    """``None`` for what is neither a film nor a series (people, collections)."""
    kind = _KINDS.get(raw.media_type)
    if kind is None:
        return None
    if kind is TitleKind.MOVIE:
        title, original, released = raw.title, raw.original_title, _date(raw.release_date)
    else:
        title, original, released = raw.name, raw.original_name, _date(raw.first_air_date)
    title = title or original
    if not title:
        return None
    return SearchResult(
        kind=kind,
        tmdb_id=raw.id,
        title=title,
        original_title=original or None,
        year=released.year if released else None,
        release_date=released,
        overview=raw.overview or "",
        poster_url=_poster(raw.poster_path),
        original_language=raw.original_language or None,
        media=_media(raw.media_info) if raw.media_info else None,
    )


def _requests_of(info: _RawMediaInfo | None, media: PortalMedia | None) -> tuple[MediaRequest, ...]:
    if info is None:
        return ()
    found = [_request(request, media) for request in info.requests or ()]
    return tuple(sorted(found, key=lambda request: request.id))


def _genres(raw: tuple[_RawGenre, ...] | None) -> tuple[str, ...]:
    return tuple(genre.name for genre in raw or () if genre.name)


def _minutes(value: int | None) -> timedelta | None:
    return timedelta(minutes=value) if value and value > 0 else None


def _movie(raw: _RawMovie) -> MovieDetails:
    media = _media(raw.media_info) if raw.media_info else None
    external = raw.external_ids or _RawExternalIds()
    released = _date(raw.release_date)
    return MovieDetails(
        tmdb_id=raw.id,
        tvdb_id=external.tvdb_id or (media.tvdb_id if media else None),
        imdb_id=raw.imdb_id or external.imdb_id or (media.imdb_id if media else None),
        title=raw.title,
        original_title=raw.original_title or None,
        year=released.year if released else None,
        release_date=released,
        overview=raw.overview or "",
        poster_url=_poster(raw.poster_path),
        original_language=raw.original_language or None,
        genres=_genres(raw.genres),
        runtime=_minutes(raw.runtime),
        release_status=raw.status or None,
        media=media,
        requests=_requests_of(raw.media_info, media),
    )


def _series(raw: _RawSeries) -> SeriesDetails:
    media = _media(raw.media_info) if raw.media_info else None
    external = raw.external_ids or _RawExternalIds()
    first = _date(raw.first_air_date)
    known = {season.season_number: season for season in media.seasons} if media else {}
    seasons = tuple(
        SeriesSeason(
            season_number=season.season_number,
            name=season.name or None,
            episode_count=season.episode_count or 0,
            air_date=_date(season.air_date),
            poster_url=_poster(season.poster_path),
            status=known[season.season_number].status
            if season.season_number in known
            else MediaStatus.UNKNOWN,
            status_4k=known[season.season_number].status_4k
            if season.season_number in known
            else MediaStatus.UNKNOWN,
        )
        for season in sorted(raw.seasons or (), key=lambda season: season.season_number)
    )
    return SeriesDetails(
        tmdb_id=raw.id,
        tvdb_id=external.tvdb_id or (media.tvdb_id if media else None),
        imdb_id=external.imdb_id or (media.imdb_id if media else None),
        title=raw.name,
        original_title=raw.original_name or None,
        year=first.year if first else None,
        release_date=first,
        overview=raw.overview or "",
        poster_url=_poster(raw.poster_path),
        original_language=raw.original_language or None,
        genres=_genres(raw.genres),
        runtime=next(
            (found for minutes in raw.episode_run_time or () if (found := _minutes(minutes))),
            None,
        ),
        release_status=raw.status or None,
        media=media,
        requests=_requests_of(raw.media_info, media),
        last_air_date=_date(raw.last_air_date),
        season_count=raw.number_of_seasons or 0,
        episode_count=raw.number_of_episodes or 0,
        seasons=seasons,
    )


def _issue(raw: _RawIssue) -> Issue:
    if raw.media is None:
        raise _UnexpectedAnswerError("problem without a title")
    return Issue(
        id=raw.id,
        type=_state(_ISSUE_TYPE, raw.issue_type, IssueType.OTHER, "kind of problem"),
        status=_state(_ISSUE_STATUS, raw.status, IssueStatus.OPEN, "state of a problem"),
        media=_media(raw.media),
        # Seerr writes 0 for "all seasons" and for "all episodes".
        season=raw.problem_season or None,
        episode=raw.problem_episode or None,
        reported_by=_user(raw.created_by) if raw.created_by else None,
        changed_by=_user(raw.modified_by) if raw.modified_by else None,
        comments=tuple(
            IssueComment(
                id=comment.id,
                message=comment.message or "",
                author=_user(comment.user) if comment.user else None,
                created_at=comment.created_at,
            )
            for comment in sorted(raw.comments or (), key=lambda comment: comment.id)
        ),
        created_at=raw.created_at,
        updated_at=raw.updated_at,
    )


def _server(raw: _RawServer, kind: ServiceKind) -> PortalServer:
    scheme = "https" if raw.use_ssl else "http"
    port = f":{raw.port}" if raw.port else ""
    key = raw.api_key.get_secret_value() if raw.api_key else ""
    # The key of another service: it is compared, never passed on, and must not reach a log.
    register_secret(key)
    return PortalServer(
        id=raw.id,
        kind=kind,
        name=raw.name or f"{kind.value} {raw.id}",
        is_4k=bool(raw.is_4k),
        is_default=bool(raw.is_default),
        base_url=f"{scheme}://{raw.hostname or ''}{port}{(raw.base_url or '').rstrip('/')}",
        api_key_fingerprint=api_key_fingerprint(key) if key else None,
        default_profile_id=raw.active_profile_id,
        default_root_folder=raw.active_directory or None,
    )


# ------------------------------------------------------------------------ small helpers


def _url(path: str, query: Mapping[str, object] | None = None) -> str:
    """Path and query, every value percent-encoded completely (a space is ``%20``)."""
    pairs = [
        f"{quote(name, safe='')}={quote(str(value), safe='')}"
        for name, value in (query or {}).items()
        if value is not None
    ]
    return f"{API}{path}?{'&'.join(pairs)}" if pairs else f"{API}{path}"


def _sentence(value: object) -> str | None:
    """Seerr's own words as one line that is safe to show: no addresses, no known secrets."""
    if not isinstance(value, str):
        return None
    text = redact(_ADDRESS.sub("[address]", " ".join(value.split())))
    if len(text) > _MAX_SENTENCE:
        text = f"{text[: _MAX_SENTENCE - 1].rstrip()}…"
    return text or None


def _reason(detail: str | None) -> RefusalReason | None:
    """Which rule of Seerr a refusal is about, read from its sentence."""
    text = (detail or "").lower()
    if "quota" in text:
        return RefusalReason.QUOTA_EXCEEDED
    if "blocklist" in text or "blacklist" in text:
        return RefusalReason.BLOCKLISTED
    if "already exists" in text:
        return RefusalReason.ALREADY_REQUESTED
    if text.startswith("only "):
        return RefusalReason.WRONG_STATE
    if "permission" in text:
        return RefusalReason.NO_PERMISSION
    return None


def _release(version: str | None) -> tuple[int, int, int] | None:
    """``(3, 5, 2)`` for a released version, ``None`` for builds without a number."""
    match = _RELEASE.match(version or "")
    if match is None:
        return None
    return int(match[1]), int(match[2]), int(match[3] or 0)


def _same_address(one: str | None, other: str) -> bool:
    return bool(one and one.strip()) and (one or "").strip().rstrip("/") == other.strip().rstrip(
        "/"
    )


def _host(address: str) -> str:
    try:
        return urlsplit(address).hostname or "?"
    except ValueError:
        return "?"


def _stored_template(value: object) -> object:
    """The template Seerr will fill, or ``None`` if it is stored in a way Seerr cannot send.

    Seerr sends ``JSON.parse(JSON.parse(stored))`` and shows ``JSON.parse(stored)`` in its
    settings. So the settings must show a text that is the JSON of an object. A setting written
    in the form another version expects shows an object, or a text that holds a text.
    """
    if not isinstance(value, str):
        return None
    try:
        template = json.loads(value)
    except ValueError:
        return None
    return template if isinstance(template, dict) else None


def _filled(value: object) -> str | None:
    """A text value of the webhook. Empty and unfilled variables count as missing."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    return None if not text or _PLACEHOLDER.fullmatch(text) else text


def _number(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value > 0 else None
    text = _filled(value)
    return int(text) if text and text.isdigit() and int(text) > 0 else None


def _section(payload: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = payload.get(name)
    return value if isinstance(value, Mapping) else {}


def _named[E: (MediaStatus, IssueType, IssueStatus)](words: type[E], value: object) -> E | None:
    """A state the webhook sends by its name: ``PARTIALLY_AVAILABLE``."""
    word = (_filled(value) or "").lower().replace("blacklisted", "blocklisted")
    try:
        return words(word)
    except ValueError:
        return None


def _extra(value: object) -> dict[str, str]:
    """Seerr's ``extra``: a list of ``{"name": ..., "value": ...}``."""
    found: dict[str, str] = {}
    for entry in value if isinstance(value, list) else ():
        if isinstance(entry, Mapping):
            name, text = _filled(entry.get("name")), _filled(entry.get("value"))
            if name and text:
                found[name.lower()] = text
    return found


def _what_failed(error: Exception) -> str:
    """Where an answer could not be read, without anything the answer contained."""
    if isinstance(error, ValidationError):
        places = [
            f"{'.'.join(str(part) for part in problem['loc'])}: {problem['type']}"
            for problem in error.errors(include_url=False, include_input=False)
        ]
        return "; ".join(places[:5])
    return str(error)


class _Said:
    """What Seerr wrote into the body of an answer that is not a plain success."""

    __slots__ = ("error", "message")

    def __init__(self) -> None:
        self.message: str | None = None
        """The reason of a rule or of a failure: ``{"message": ...}``."""
        self.error: str | None = None
        """The login guard's sentence: ``{"status": 403, "error": ...}``."""


async def _keep_what_seerr_said(response: httpx.Response) -> None:
    said = response.request.extensions.get(_SAID)
    if not isinstance(said, _Said) or (response.status_code < 400 and response.status_code != 202):
        return
    await response.aread()
    try:
        body = response.json()
    except ValueError:
        return
    if isinstance(body, dict):
        said.message = _sentence(body.get("message"))
        said.error = _sentence(body.get("error"))


# ------------------------------------------------------------------------------ adapter


class Seerr:
    """Implements ``RequestPortal`` for one Seerr or Jellyseerr."""

    kind: ClassVar[ServiceKind] = ServiceKind.SEERR

    def __init__(
        self, config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.config = config
        self._name = config.name
        api_key = config.api_key.get_secret_value() if config.api_key else ""
        register_secret(api_key)
        self._has_key = bool(api_key)
        headers = {"Accept": "application/json"}
        if api_key:
            headers["X-Api-Key"] = api_key
        self._client = build_client(config.base_url, headers=headers, transport=transport)
        self._client.event_hooks["response"].append(_keep_what_seerr_said)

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

    async def status(self) -> ServiceStatus:
        """``/status`` answers anybody, so the key is proven with the settings on top."""
        try:
            version = await self._version()
        except IntegrationError as exc:
            return ServiceStatus.failed(exc)
        if not self._has_key:
            return ServiceStatus(
                ok=False,
                version=version,
                message=f"{self._name}: no API key is stored",
                auth_failed=True,
            )
        try:
            main = await self._get("/settings/main", _RawMainSettings, lambda raw: raw)
        except IntegrationAuthError as exc:
            return ServiceStatus.failed(
                exc,
                version=version,
                message=f"{self._name}: the API key is not accepted (HTTP {exc.status_code})",
            )
        except IntegrationError as exc:
            return ServiceStatus.failed(exc, version=version)
        return ServiceStatus(
            ok=True, version=version, instance_name=(main.application_title or "").strip() or None
        )

    # --------------------------------------------------------------------- requests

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
        take, skip = max(take, 1), max(skip, 0)
        # Seerr's defaults are left out, so the plain list works with every version.
        query = {
            "take": take,
            "skip": skip,
            "filter": None if only is RequestFilter.ALL else only.value,
            "sort": None if sort is RequestSort.ADDED else sort.value,
            "sortDirection": None if descending else "asc",
            "requestedBy": requested_by,
            "mediaType": _MEDIA_TYPES[kind] if kind else None,
        }
        return await self._get(
            "/request",
            _RawRequestPage,
            lambda raw: _page(raw.page_info, tuple(_request(entry) for entry in raw.results), take),
            query=query,
        )

    async def get_request(self, request_id: int) -> MediaRequest | None:
        try:
            return await self._get(f"/request/{request_id}", _RawRequest, _request)
        except PortalNotFoundError:
            return None

    async def count_requests(self) -> RequestCounts:
        raw = await self._get("/request/count", _RawCounts, lambda counts: counts)
        # Seerr counts no failed requests, and Jellyseerr 2 no completed ones: ask the list.
        failed = (await self.list_requests(only=RequestFilter.FAILED, take=1)).total
        completed = raw.completed
        if completed is None:
            try:
                completed = (await self.list_requests(only=RequestFilter.COMPLETED, take=1)).total
            except IntegrationResponseError as exc:
                if exc.status_code != 400:
                    raise
                completed = 0  # Jellyseerr before 2.6 has neither the state nor the filter.
        return RequestCounts(
            total=raw.total,
            movies=raw.movie,
            series=raw.tv,
            pending=raw.pending,
            approved=raw.approved,
            declined=raw.declined,
            failed=failed,
            processing=raw.processing,
            available=raw.available,
            completed=completed,
        )

    async def create_request(self, new: NewRequest) -> MediaRequest:
        """In the name of a person there are two ways, and ``new.approve`` picks one.

        With the header ``X-API-User`` Seerr treats the request as made by that person. With
        ``userId`` in the body the owner of the API key makes it for the person, and Seerr
        takes the approval from the owner's rights: approved at once.

        Wishes for a server, profile or folder are checked here first. Seerr 3.5 drops them
        without a word if the one asking may not choose them, and since 3.5.2 falls back to
        the default server for one it does not know; older versions take them as they come.
        """
        acting = new.user_id if new.user_id is not None and not new.approve else None
        if new.server_id is not None:
            await self._check_server(new)
        if acting is not None and new.has_wishes:
            await self._check_may_choose(acting)

        body: dict[str, Any] = {
            "mediaType": _MEDIA_TYPES[new.kind],
            "mediaId": new.tmdb_id,
            "is4k": new.is_4k,
        }
        if new.kind is TitleKind.SERIES:
            body["seasons"] = "all" if new.seasons is None else sorted(set(new.seasons))
        if new.user_id is not None and acting is None:
            body["userId"] = new.user_id
        wishes = {
            "serverId": new.server_id,
            "profileId": new.profile_id,
            "rootFolder": new.root_folder,
            "languageProfileId": new.language_profile_id,
            "tags": list(new.tags) if new.tags is not None else None,
        }
        body.update({name: value for name, value in wishes.items() if value is not None})

        said = _Said()
        response = await self._call(
            "POST",
            "/request",
            body=body,
            as_user=acting,
            said=said,
            refusal=RefusalReason.ALREADY_REQUESTED,
            gone="the person does not exist in Seerr",
        )
        if response.status_code == 202:
            # "Accepted" is how Seerr says that nothing was left to ask for.
            raise self._refused(said.message, 202, RefusalReason.NOTHING_TO_REQUEST)
        created = self._read(_RawId, self._json(response), lambda raw: raw.id)
        return await self._request_after_change(created)

    async def approve_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> MediaRequest:
        return await self._decide(request_id, "approve", RequestStatus.PENDING, acting_user_id)

    async def decline_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> MediaRequest:
        return await self._decide(request_id, "decline", RequestStatus.PENDING, acting_user_id)

    async def retry_request(
        self, request_id: int, *, acting_user_id: int | None = None
    ) -> MediaRequest:
        return await self._decide(request_id, "retry", RequestStatus.FAILED, acting_user_id)

    async def delete_request(self, request_id: int, *, acting_user_id: int | None = None) -> None:
        await self._call(
            "DELETE",
            f"/request/{request_id}",
            as_user=acting_user_id,
            gone=f"request {request_id} does not exist",
        )

    # ---------------------------------------------------------------- search and details

    async def search(
        self, query: str, *, language: str = "de", page: int = 1
    ) -> Page[SearchResult]:
        """Seerr answers with an empty list when TMDB fails, so "nothing found" is no proof."""
        text = " ".join(query.split())
        if not text:
            return Page(items=(), total=0, page=1, pages=0, page_size=SEARCH_PAGE_SIZE)
        return await self._get(
            "/search",
            _RawSearchPage,
            lambda raw: Page(
                items=tuple(
                    found for entry in raw.results if (found := _search_result(entry)) is not None
                ),
                total=raw.total_results,
                page=max(raw.page, 1),
                pages=raw.total_pages,
                page_size=SEARCH_PAGE_SIZE,
            ),
            query={"query": text, "page": max(page, 1), "language": language},
        )

    async def get_movie(self, tmdb_id: int, *, language: str = "de") -> MovieDetails:
        """Seerr answers HTTP 500 for an id TMDB does not know, the same as for TMDB being
        down: both arrive here as ``IntegrationUnavailableError``."""
        return await self._get(f"/movie/{tmdb_id}", _RawMovie, _movie, query={"language": language})

    async def get_series(self, tmdb_id: int, *, language: str = "de") -> SeriesDetails:
        return await self._get(f"/tv/{tmdb_id}", _RawSeries, _series, query={"language": language})

    # --------------------------------------------------------------- persons and servers

    async def list_users(self, *, take: int = 50, skip: int = 0) -> Page[PortalUser]:
        take, skip = max(take, 1), max(skip, 0)
        return await self._get(
            "/user",
            _RawUserPage,
            lambda raw: _page(raw.page_info, tuple(_user(entry) for entry in raw.results), take),
            query={"take": take, "skip": skip},
        )

    async def get_user(self, user_id: int) -> PortalUser | None:
        raw = await self._raw_user(user_id)
        return _user(raw) if raw else None

    async def list_servers(self) -> tuple[PortalServer, ...]:
        found: list[PortalServer] = []
        for path, kind in (
            ("/settings/radarr", ServiceKind.RADARR),
            ("/settings/sonarr", ServiceKind.SONARR),
        ):
            response = await self._call("GET", path)
            found += self._read_list(_RawServer, self._json(response), partial(_server, kind=kind))
        return tuple(found)

    # ------------------------------------------------------------------ reported problems

    async def list_issues(
        self,
        *,
        only: IssueFilter = IssueFilter.OPEN,
        sort: RequestSort = RequestSort.ADDED,
        take: int = 50,
        skip: int = 0,
    ) -> Page[Issue]:
        take, skip = max(take, 1), max(skip, 0)
        query = {
            "take": take,
            "skip": skip,
            # Without a filter Seerr shows the open ones only, so it is always named.
            "filter": only.value,
            "sort": None if sort is RequestSort.ADDED else sort.value,
        }
        return await self._get(
            "/issue",
            _RawIssuePage,
            lambda raw: _page(raw.page_info, tuple(_issue(entry) for entry in raw.results), take),
            query=query,
        )

    async def get_issue(self, issue_id: int) -> Issue | None:
        try:
            return await self._get(f"/issue/{issue_id}", _RawIssue, _issue)
        except PortalNotFoundError:
            return None

    async def comment_issue(
        self, issue_id: int, message: str, *, acting_user_id: int | None = None
    ) -> Issue:
        if not message.strip():
            raise ValueError("a comment needs a text")
        return await self._change_issue(
            issue_id, "comment", acting_user_id, body={"message": message.strip()}
        )

    async def resolve_issue(self, issue_id: int, *, acting_user_id: int | None = None) -> Issue:
        return await self._change_issue(issue_id, "resolved", acting_user_id)

    async def reopen_issue(self, issue_id: int, *, acting_user_id: int | None = None) -> Issue:
        return await self._change_issue(issue_id, "open", acting_user_id)

    # ---------------------------------------------------------------------------- webhook

    def webhook_template(self) -> str:
        return json.dumps(_WEBHOOK_TEMPLATE, indent=2)

    def parse_webhook(self, payload: object) -> WebhookEvent:
        if (
            not isinstance(payload, Mapping)
            or payload.get("filmarr") != WEBHOOK_TEMPLATE_VERSION
            or isinstance(payload.get("filmarr"), bool)
        ):
            raise IntegrationResponseError(
                f"{self._name}: the message was not made with Filmarr's webhook template"
            )
        name = (_filled(payload.get("notification_type")) or "").lower()
        try:
            event = WebhookEventType(name)
        except ValueError:
            logger.warning("%s sent an event Filmarr does not know: %.40s", self._name, name)
            event = WebhookEventType.UNKNOWN
        media = _section(payload, "media")
        asked = _section(payload, "request")
        issue = _section(payload, "issue")
        comment = _section(payload, "comment")
        extra = _extra(payload.get("extra"))
        seasons = [_number(part) for part in extra.get("requested seasons", "").split(",")]
        return WebhookEvent(
            type=event,
            subject=_filled(payload.get("subject")),
            message=_filled(payload.get("message")),
            kind=_KINDS.get(_filled(media.get("media_type")) or ""),
            tmdb_id=_number(media.get("tmdbId")),
            tvdb_id=_number(media.get("tvdbId")),
            imdb_id=_filled(media.get("imdbId")),
            media_status=_named(MediaStatus, media.get("status")),
            media_status_4k=_named(MediaStatus, media.get("status4k")),
            jellyfin_media_id=_jellyfin_id(_filled(media.get("jellyfinMediaId"))),
            request_id=_number(asked.get("request_id")),
            requested_by=_filled(asked.get("requestedBy_username")),
            seasons=tuple(season for season in seasons if season is not None),
            issue_id=_number(issue.get("issue_id")),
            issue_type=_named(IssueType, issue.get("issue_type")),
            issue_status=_named(IssueStatus, issue.get("issue_status")),
            issue_season=_number(extra.get("affected season")),
            issue_episode=_number(extra.get("affected episode")),
            reported_by=_filled(issue.get("reportedBy_username")),
            comment=_filled(comment.get("comment_message")),
            commented_by=_filled(comment.get("commentedBy_username")),
        )

    async def get_webhook(
        self, url: str, *, authorization: SecretStr | None = None
    ) -> WebhookState:
        _, raw = await self._webhook()
        return self._webhook_state(raw, url, authorization)

    async def install_webhook(
        self, url: str, *, authorization: SecretStr | None = None, replace: bool = False
    ) -> WebhookState:
        payload, raw = await self._webhook()
        target = (raw.options.webhook_url or "").strip()
        if target and not _same_address(target, url) and not replace:
            raise PortalRefusedError(
                f"{self._name}: the webhook is already used for something else "
                f"(it calls {_host(target)})",
                reason=RefusalReason.WEBHOOK_IN_USE,
            )
        expected = authorization.get_secret_value() if authorization else ""
        register_secret(expected)
        raw = await self._write_webhook(payload, enabled=True, url=url, authorization=expected)
        return self._webhook_state(raw, url, authorization)

    async def remove_webhook(self, url: str) -> bool:
        payload, raw = await self._webhook()
        if not _same_address(raw.options.webhook_url, url):
            return False
        await self._write_webhook(payload, enabled=False, url="", authorization="")
        return True

    # -------------------------------------------------------------------------- internals

    async def _version(self) -> str:
        return await self._get("/status", _RawStatus, lambda raw: raw.version)

    async def _raw_user(self, user_id: int) -> _RawUser | None:
        try:
            return await self._get(f"/user/{user_id}", _RawUser, lambda raw: raw)
        except PortalNotFoundError:
            return None

    async def _check_server(self, new: NewRequest) -> None:
        """The server wished for has to exist in Seerr, and for the quality asked for."""
        path = "/service/radarr" if new.kind is TitleKind.MOVIE else "/service/sonarr"
        response = await self._call("GET", path)
        servers = self._read_list(_RawService, self._json(response), lambda raw: raw)
        if not any(
            server.id == new.server_id and bool(server.is_4k) == new.is_4k for server in servers
        ):
            quality = "4K" if new.is_4k else "standard quality"
            raise PortalRefusedError(
                f"{self._name}: has no server {new.server_id} for "
                f"{'films' if new.kind is TitleKind.MOVIE else 'series'} in {quality}",
                reason=RefusalReason.UNKNOWN_SERVER,
            )

    async def _check_may_choose(self, user_id: int) -> None:
        raw = await self._raw_user(user_id)
        if raw is None:
            raise PortalNotFoundError(
                f"{self._name}: the person does not exist in Seerr", status_code=404
            )
        if not _may_choose_target(raw):
            raise PortalRefusedError(
                f"{self._name}: the person may not choose the server, profile or folder of a "
                "request",
                reason=RefusalReason.NO_PERMISSION,
            )

    async def _decide(
        self, request_id: int, action: str, needs: RequestStatus, acting_user_id: int | None
    ) -> MediaRequest:
        """Seerr 3.5 decides only waiting requests and retries only failed ones. Older
        versions change any request, so the state is checked here for all of them."""
        current = await self.get_request(request_id)
        if current is None:
            raise PortalNotFoundError(
                f"{self._name}: request {request_id} does not exist", status_code=404
            )
        if current.status is not needs:
            raise PortalRefusedError(
                f"{self._name}: request {request_id} is {current.status.value}, "
                f"only a {needs.value} one can be given a '{action}'",
                reason=RefusalReason.WRONG_STATE,
            )
        await self._call(
            "POST",
            f"/request/{request_id}/{action}",
            as_user=acting_user_id,
            refusal=RefusalReason.WRONG_STATE,
            gone=f"request {request_id} does not exist",
        )
        return await self._request_after_change(request_id)

    async def _request_after_change(self, request_id: int) -> MediaRequest:
        """What a change answers differs by route and version; the request read again does
        not."""
        found = await self.get_request(request_id)
        if found is None:
            raise PortalNotFoundError(
                f"{self._name}: request {request_id} does not exist any more", status_code=404
            )
        return found

    async def _change_issue(
        self,
        issue_id: int,
        action: str,
        acting_user_id: int | None,
        *,
        body: Mapping[str, Any] | None = None,
    ) -> Issue:
        gone = f"problem {issue_id} does not exist"
        await self._call(
            "POST", f"/issue/{issue_id}/{action}", body=body, as_user=acting_user_id, gone=gone
        )
        found = await self.get_issue(issue_id)
        if found is None:
            raise PortalNotFoundError(f"{self._name}: {gone} any more", status_code=404)
        return found

    async def _webhook(self) -> tuple[Mapping[str, Any], _RawWebhook]:
        """Seerr's webhook settings: as sent, to write them back, and read."""
        payload = self._json(await self._call("GET", _WEBHOOK_PATH))
        raw = self._read(_RawWebhook, payload, lambda found: found)
        # Whatever is stored there opens another service: keep it out of the log.
        register_secret(raw.options.auth_header)
        return payload, raw

    def _webhook_state(
        self, raw: _RawWebhook, url: str, authorization: SecretStr | None
    ) -> WebhookState:
        target = (raw.options.webhook_url or "").strip()
        here = _same_address(target, url)
        expected = authorization.get_secret_value() if authorization else ""
        return WebhookState(
            enabled=bool(raw.enabled),
            points_here=here,
            other_target=_host(target) if target and not here else None,
            template_current=_stored_template(raw.options.json_payload) == _WEBHOOK_TEMPLATE,
            events_complete=(raw.types or 0) & WEBHOOK_EVENTS == WEBHOOK_EVENTS,
            authorization_current=hmac.compare_digest(
                (raw.options.auth_header or "").encode(), expected.encode()
            ),
        )

    async def _write_webhook(
        self, current: Mapping[str, Any], *, enabled: bool, url: str, authorization: str
    ) -> _RawWebhook:
        """Seerr 3.3 and newer take the template as text, everything older wants that text
        encoded as JSON once more. Sent the wrong way Seerr stores something it cannot send.
        So the form is picked by version, the result is read back, and if Seerr does not show
        the template as text the other form is tried."""
        release = _release(await self._version())
        plain_first = release is None or release >= (3, 3, 0)
        text = self.webhook_template()
        for plain in (plain_first, not plain_first):
            options = dict(_section(current, "options"))
            options["webhookUrl"] = url
            options["authHeader"] = authorization
            options["jsonPayload"] = text if plain else json.dumps(text)
            if enabled:
                # Leftovers of whatever the webhook was used for before.
                if "customHeaders" in options:
                    options["customHeaders"] = []
                if "supportVariables" in options:
                    options["supportVariables"] = False
            body = {name: value for name, value in current.items() if name != "options"}
            body["enabled"] = enabled
            body["types"] = WEBHOOK_EVENTS if enabled else body.get("types") or 0
            body["options"] = options
            await self._call("POST", _WEBHOOK_PATH, body=body)
            _, raw = await self._webhook()
            if _stored_template(raw.options.json_payload) == _WEBHOOK_TEMPLATE:
                return raw
        raise IntegrationResponseError(
            f"{self._name}: did not keep the webhook template the way it was sent"
        )

    async def _get[R: BaseModel, T](
        self,
        path: str,
        model: type[R],
        convert: Callable[[R], T],
        *,
        query: Mapping[str, object] | None = None,
    ) -> T:
        response = await self._call("GET", path, query=query)
        return self._read(model, self._json(response), convert)

    async def _call(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, object] | None = None,
        body: Mapping[str, Any] | None = None,
        as_user: int | None = None,
        said: _Said | None = None,
        refusal: RefusalReason = RefusalReason.OTHER,
        gone: str | None = None,
    ) -> httpx.Response:
        """One call to Seerr. ``as_user`` acts as that person instead of the owner of the
        key, ``refusal`` is what an HTTP 409 means for this call, ``gone`` words the error for
        a thing that does not exist."""
        said = said if said is not None else _Said()
        try:
            return await request(
                self._client,
                method,
                _url(path, query),
                system=self._name,
                json=body,
                headers={"X-API-User": str(as_user)} if as_user is not None else None,
                extensions={_SAID: said},
            )
        except IntegrationRateLimitError:
            raise
        except IntegrationError as exc:
            raise await self._explain(exc, said, as_user, refusal, gone) from exc

    async def _explain(
        self,
        error: IntegrationError,
        said: _Said,
        as_user: int | None,
        refusal: RefusalReason,
        gone: str | None,
    ) -> IntegrationError:
        """The error of the HTTP helper, made exact with what Seerr wrote into the answer."""
        status = error.status_code
        if status is None:
            return error  # not reachable or timed out
        if status in (401, 403):
            if said.message and "csrf" in said.message.lower():
                # Seerr's CSRF protection lets no other program change anything.
                return IntegrationAuthError(
                    f"{self._name}: refuses every change from outside while its CSRF "
                    "protection is on (Settings, Network)",
                    status_code=status,
                )
            if said.message:
                # A rule of Seerr (rights, quota, blocklist), not the login guard.
                return self._refused(said.message, status, RefusalReason.NO_PERMISSION)
            if as_user is not None:
                return await self._why_denied(as_user, error)
            return error
        if status == 404 and said.message:
            return PortalNotFoundError(f"{self._name}: {gone or said.message}", status_code=404)
        if status == 409:
            return self._refused(said.message, status, refusal)
        if status >= 500 and said.message:
            if _GONE.search(said.message):
                # Seerr answers 500 where a problem or a person does not exist.
                return PortalNotFoundError(
                    f"{self._name}: {gone or said.message}", status_code=status
                )
            return IntegrationUnavailableError(
                f"{self._name}: server error (HTTP {status}): {said.message}", status_code=status
            )
        if 400 <= status < 500 and said.message:
            return IntegrationResponseError(
                f"{self._name}: unexpected HTTP {status}: {said.message}", status_code=status
            )
        return error

    async def _why_denied(self, user_id: int, denied: IntegrationError) -> IntegrationError:
        """Seerr answers the same 403 for a wrong key, for a person it does not know and for
        a person who lacks the right. Asking for the person with the key alone tells which."""
        try:
            raw = await self._raw_user(user_id)
        except IntegrationError as probe:
            return probe
        if raw is None:
            return PortalNotFoundError(
                f"{self._name}: the person does not exist in Seerr", status_code=404
            )
        return PortalRefusedError(
            f"{self._name}: the person is not allowed to do this in Seerr",
            reason=RefusalReason.NO_PERMISSION,
            status_code=denied.status_code,
        )

    def _refused(
        self, detail: str | None, status: int, default: RefusalReason
    ) -> PortalRefusedError:
        reason = _reason(detail) or default
        return PortalRefusedError(
            f"{self._name}: {detail or _REFUSAL_WORDS[reason]}",
            reason=reason,
            detail=detail,
            status_code=status,
        )

    def _json(self, response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            raise IntegrationResponseError(
                f"{self._name}: response is not valid JSON", status_code=response.status_code
            ) from None

    def _read[R: BaseModel, T](
        self, model: type[R], payload: object, convert: Callable[[R], T]
    ) -> T:
        """Answers are never logged or quoted: they hold names, addresses and keys."""
        try:
            return convert(model.model_validate(payload))
        except (ValidationError, _UnexpectedAnswerError) as exc:
            logger.warning(
                "%s: answer not understood (%s: %s)", self._name, model.__name__, _what_failed(exc)
            )
            raise IntegrationResponseError(
                f"{self._name}: the answer is not what Seerr usually sends"
            ) from None

    def _read_list[R: BaseModel, T](
        self, model: type[R], payload: object, convert: Callable[[R], T]
    ) -> list[T]:
        if not isinstance(payload, list):
            raise IntegrationResponseError(
                f"{self._name}: the answer is not what Seerr usually sends"
            )
        return [self._read(model, entry, convert) for entry in payload]


def build(config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> Seerr:
    return Seerr(config, transport=transport)
