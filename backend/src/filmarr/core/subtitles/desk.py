"""Asking Bazarr: search the missing subtitles, see what the providers have, load one of them
(FP-16, moved here from the interventions of FP-14, which use it unchanged).

Bazarr knows films and episodes only by their IDs in Radarr and Sonarr (``Target``). A search
only starts work at Bazarr; what came of it shows in its jobs and, after the next sync, in
``subtitle_states``.

The hits of the providers are kept here for 30 minutes under an ID of Filmarr's own
(``SubtitleChoice.id``): the handle Bazarr needs to load one is its business and never leaves
the server. A hit is kept per ``scope`` (an intervention, the page), so it can only be loaded
where it was offered.
"""

import hashlib
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.db.base import utcnow
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    IntegrationResponseError,
    ServiceKind,
)
from filmarr.integrations.subtitles.base import (
    SubtitleCandidate,
    SubtitleLanguage,
    SubtitleManager,
    SubtitleRequestRefusedError,
)

logger = logging.getLogger(__name__)

REMEMBER = timedelta(minutes=30)
"""How long offered subtitles can be chosen. Bazarr keeps a handle for an hour."""

type TargetKind = Literal["movie", "series", "episode"]

type ErrorCode = Literal[
    "no_connection",
    "invalid",
    "expired",
    "gone",
    "nothing_missing",
    "refused",
    "csrf",
    "auth",
    "unreachable",
]


class SubtitleError(Exception):
    """Bazarr was not asked, or did not do it.

    ``code``: ``no_connection`` (no active Bazarr), ``invalid`` (a series has no hits of its own,
    only its episodes), ``expired`` (the hit is no longer known: search again), ``gone``
    (Bazarr does not know the film or episode), ``nothing_missing`` (no episode of what was
    named misses a subtitle, ``orders.py``), ``refused`` (Bazarr said no; its sentence in
    ``reason``, for ``gone`` too), ``csrf``, ``auth``, ``unreachable``. The codes are those of
    the interventions. The message is English, for the logs, and never carries credentials.
    """

    def __init__(self, code: ErrorCode, message: str, *, reason: str | None = None) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.reason = reason


@dataclass(frozen=True)
class Target:
    """A film, a series or an episode, as Bazarr knows it."""

    kind: TargetKind
    service_id: int
    """``radarr_id`` (film), ``sonarr_series_id`` (series) or ``sonarr_episode_id``."""

    @classmethod
    def movie(cls, radarr_id: int) -> "Target":
        return cls("movie", radarr_id)

    @classmethod
    def series(cls, sonarr_series_id: int) -> "Target":
        return cls("series", sonarr_series_id)

    @classmethod
    def episode(cls, sonarr_episode_id: int) -> "Target":
        return cls("episode", sonarr_episode_id)


@dataclass(frozen=True)
class SubtitleChoice:
    """A hit of the providers for a film or an episode, without its handle."""

    id: str
    provider: str
    language: str
    """``de``, ``en:forced``, ``en:hi``, as Bazarr writes the missing ones."""
    score: float
    """How well it fits the file, 0.0 to 1.0."""
    release_names: tuple[str, ...]
    uploader: str | None
    matches: tuple[str, ...]
    misses: tuple[str, ...]
    forced: bool = False
    hearing_impaired: bool = False


class Bazarr(Protocol):
    """``filmarr.connections.Connections`` is one."""

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...

    def bazarr(self) -> AbstractAsyncContextManager[SubtitleManager]: ...


def language_label(language: SubtitleLanguage) -> str:
    """``de``, ``en:forced``, ``en:hi``: how Filmarr writes a subtitle language."""
    if language.forced:
        return f"{language.code}:forced"
    if language.hearing_impaired:
        return f"{language.code}:hi"
    return language.code


def parse_language(label: str) -> SubtitleLanguage:
    """The other way round: ``en:forced`` to a ``SubtitleLanguage``. Raises ``SubtitleError``
    (``invalid``) for anything else."""
    code, _, variant = label.strip().lower().partition(":")
    if not code.isalpha() or not 2 <= len(code) <= 3 or variant not in ("", "forced", "hi"):
        raise SubtitleError("invalid", f"{label!r} is no subtitle language")
    return SubtitleLanguage(code=code, forced=variant == "forced", hearing_impaired=variant == "hi")


@asynccontextmanager
async def asking_bazarr() -> AsyncIterator[None]:
    """Turn the errors of the adapter into ``SubtitleError`` s."""
    try:
        yield
    except SubtitleError:
        raise
    except IntegrationAuthError as exc:
        raise SubtitleError("csrf" if "CSRF" in str(exc) else "auth", str(exc)) from exc
    except IntegrationResponseError as exc:
        # The adapter answers 404 itself for a film or an episode Bazarr does not know.
        code: ErrorCode = "gone" if exc.status_code == 404 else "refused"
        reason = exc.reason if isinstance(exc, SubtitleRequestRefusedError) else None
        raise SubtitleError(code, str(exc), reason=reason) from exc
    except (IntegrationError, TimeoutError) as exc:
        logger.info("bazarr: %s", exc)
        raise SubtitleError("unreachable", str(exc) or type(exc).__name__) from exc
    except UnreadableCredentialsError as exc:
        raise SubtitleError("auth", str(exc)) from exc


def _offer_id(scope: str, *parts: object) -> str:
    text = ":".join(str(part) for part in (scope, *parts))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class SubtitleDesk:
    """Searches, hits and loading at Bazarr. Keeps the hits it offered for ``REMEMBER``."""

    def __init__(self, services: Bazarr, *, clock: Callable[[], datetime] = utcnow) -> None:
        self._services = services
        self._clock = clock
        self._offers: dict[tuple[str, str], tuple[datetime, Target, SubtitleCandidate]] = {}

    @asynccontextmanager
    async def bazarr(self) -> AsyncIterator[SubtitleManager]:
        """The adapter of the active Bazarr connection, with its errors as ``SubtitleError``."""
        async with asking_bazarr():
            config = await self._services.config(ServiceKind.BAZARR)
        if config is None:
            raise SubtitleError("no_connection", "no active bazarr connection")
        async with asking_bazarr(), self._services.bazarr() as bazarr:
            yield bazarr

    async def search(self, *targets: Target, language: SubtitleLanguage | None = None) -> None:
        """Let Bazarr search the missing subtitles of films, series or episodes and load the
        best hits, one order after the other. With ``language`` only that one (not for a whole
        series: Bazarr takes no language there)."""
        async with self.bazarr() as bazarr:
            for target in targets:
                match target.kind:
                    case "movie":
                        await bazarr.search_movie(target.service_id, language=language)
                    case "series":
                        await bazarr.search_series(target.service_id)
                    case "episode":
                        await bazarr.search_episode(target.service_id, language=language)

    async def find(self, scope: str, target: Target) -> list[SubtitleChoice]:
        """What the providers have for a film or an episode, best first. Takes a while."""
        if target.kind == "series":
            raise SubtitleError("invalid", "a series has no hits of its own, its episodes do")
        async with self.bazarr() as bazarr:
            if target.kind == "movie":
                found = await bazarr.find_movie_subtitles(target.service_id)
            else:
                found = await bazarr.find_episode_subtitles(target.service_id)
        now = self._clock()
        self._prune(now)
        choices: list[SubtitleChoice] = []
        for candidate in found:
            key = _offer_id(scope, candidate.provider, candidate.handle)
            self._offers[(scope, key)] = (now + REMEMBER, target, candidate)
            choices.append(_choice(key, candidate))
        return choices

    async def load(self, scope: str, target: Target, subtitle_id: str) -> SubtitleChoice:
        """Load a hit ``find`` offered in this ``scope`` for this film or episode."""
        candidate = self._take(scope, target, subtitle_id)
        if candidate is None:
            raise SubtitleError("expired", "the subtitle is no longer known: search again")
        async with self.bazarr() as bazarr:
            if target.kind == "movie":
                await bazarr.download_movie_subtitle(target.service_id, candidate)
            else:
                await bazarr.download_episode_subtitle(target.service_id, candidate)
        return _choice(subtitle_id, candidate)

    def _take(self, scope: str, target: Target, subtitle_id: str) -> SubtitleCandidate | None:
        found = self._offers.get((scope, subtitle_id))
        if found is None:
            return None
        until, offered_for, candidate = found
        if until <= self._clock() or offered_for != target:
            return None
        return candidate

    def _prune(self, now: datetime) -> None:
        for key in [key for key, (until, _, _) in self._offers.items() if until <= now]:
            del self._offers[key]


def _choice(key: str, candidate: SubtitleCandidate) -> SubtitleChoice:
    return SubtitleChoice(
        id=key,
        provider=candidate.provider,
        language=language_label(candidate.language),
        score=candidate.score,
        release_names=candidate.release_names,
        uploader=candidate.uploader,
        matches=candidate.matches,
        misses=candidate.misses,
        forced=candidate.language.forced,
        hearing_impaired=candidate.language.hearing_impaired,
    )
