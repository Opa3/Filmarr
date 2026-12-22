"""Bazarr as a plain object that remembers the orders it was given, for the subtitle orders
and the API (FP-16)."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

from pydantic import SecretStr

from filmarr.integrations.base import ConnectionConfig, ServiceKind
from filmarr.integrations.subtitles.base import (
    EpisodeSubtitles,
    MovieSubtitles,
    ProviderStatus,
    SeriesSubtitles,
    Subtitle,
    SubtitleCandidate,
    SubtitleJob,
    SubtitleJobState,
    SubtitleLanguage,
    SubtitleManager,
    SubtitleRequestRefusedError,
)

GERMAN = SubtitleLanguage(code="de")
FORCED = SubtitleLanguage(code="en", forced=True)
NOW = datetime(2026, 12, 10, 20, 0, tzinfo=UTC)


def episode(number: int, season: int = 1, *missing: SubtitleLanguage) -> EpisodeSubtitles:
    return EpisodeSubtitles(
        sonarr_series_id=3,
        sonarr_episode_id=30_000 + season * 100 + number,
        season=season,
        episode=number,
        title=f"Episode {number}",
        subtitles=(Subtitle(language=SubtitleLanguage(code="en"), embedded=True),),
        missing=missing,
    )


@dataclass
class FakeBazarr:
    """Knows the film 41 ("Fallen Leaves") and the series 3 ("Shōgun") with two seasons."""

    movies: dict[int, MovieSubtitles] = field(
        default_factory=lambda: {
            41: MovieSubtitles(radarr_id=41, title="Fallen Leaves", missing=(GERMAN,))
        }
    )
    every_episode: list[EpisodeSubtitles] = field(
        default_factory=lambda: [
            episode(1, 1, FORCED),
            episode(2, 1, FORCED),
            episode(3, 1, GERMAN, FORCED),
            episode(4, 1),
            episode(1, 2, GERMAN),
        ]
    )
    blocked: list[str] = field(default_factory=lambda: ["addic7ed"])
    found: list[SubtitleCandidate] = field(default_factory=list)
    refuse: str | None = None
    """Bazarr's sentence for every order, as it sends it with HTTP 500."""
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def providers(self) -> tuple[ProviderStatus, ...]:
        return tuple(
            ProviderStatus(name=name, ok=name not in self.blocked, reason=None)
            for name in ("opensubtitlescom", "addic7ed")
        )

    async def reset_providers(self) -> None:
        self.calls.append(("reset_providers", None))
        self.blocked = []

    async def jobs(self) -> tuple[SubtitleJob, ...]:
        return (
            SubtitleJob(id=1, name="old", state=SubtitleJobState.COMPLETED, updated_at=NOW),
            SubtitleJob(id=2, name="now", state=SubtitleJobState.RUNNING, updated_at=NOW),
        )

    async def movie(self, radarr_id: int) -> MovieSubtitles | None:
        return self.movies.get(radarr_id)

    async def series(self, sonarr_series_id: int) -> SeriesSubtitles | None:
        if sonarr_series_id != 3:
            return None
        return SeriesSubtitles(sonarr_series_id=3, title="Shōgun")

    async def episodes(self, sonarr_series_id: int) -> tuple[EpisodeSubtitles, ...]:
        return tuple(e for e in self.every_episode if e.sonarr_series_id == sonarr_series_id)

    async def episode(self, sonarr_episode_id: int) -> EpisodeSubtitles | None:
        return next(
            (e for e in self.every_episode if e.sonarr_episode_id == sonarr_episode_id), None
        )

    def _order(self, name: str, args: Any) -> None:
        if self.refuse:
            raise SubtitleRequestRefusedError(
                f"Bazarr: {self.refuse} (HTTP 500)", reason=self.refuse, status_code=500
            )
        self.calls.append((name, args))

    async def search_movie(
        self, radarr_id: int, *, language: SubtitleLanguage | None = None
    ) -> None:
        self._order("search_movie", (radarr_id, language))

    async def search_series(self, sonarr_series_id: int) -> None:
        self._order("search_series", sonarr_series_id)

    async def search_episode(
        self, sonarr_episode_id: int, *, language: SubtitleLanguage | None = None
    ) -> None:
        self._order("search_episode", (sonarr_episode_id, language))

    async def find_movie_subtitles(self, radarr_id: int) -> tuple[SubtitleCandidate, ...]:
        return tuple(self.found)

    async def find_episode_subtitles(self, sonarr_episode_id: int) -> tuple[SubtitleCandidate, ...]:
        return tuple(self.found)

    async def download_movie_subtitle(self, radarr_id: int, candidate: SubtitleCandidate) -> None:
        self._order("download_movie", (radarr_id, candidate.handle))

    async def download_episode_subtitle(
        self, sonarr_episode_id: int, candidate: SubtitleCandidate
    ) -> None:
        self._order("download_episode", (sonarr_episode_id, candidate.handle))


@dataclass
class FakeServices:
    """What ``Connections`` is to the orders. Connection IDs as stored by the test."""

    bazarr_fake: FakeBazarr = field(default_factory=FakeBazarr)
    ids: dict[ServiceKind, int] = field(default_factory=dict)
    missing: set[ServiceKind] = field(default_factory=set)

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None:
        if kind in self.missing:
            return None
        return ConnectionConfig(
            id=self.ids.get(kind, 1),
            kind=kind,
            name=kind.value.capitalize(),
            base_url=f"http://{kind.value}",
            api_key=SecretStr("not-a-real-key"),
        )

    def bazarr(self) -> AbstractAsyncContextManager[SubtitleManager]:
        return _yield(cast(SubtitleManager, self.bazarr_fake))


@asynccontextmanager
async def _yield[T](value: T) -> AsyncIterator[T]:
    yield value
