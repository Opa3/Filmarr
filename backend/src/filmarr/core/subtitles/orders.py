"""What the page "Untertitel" and Hermes do with subtitles (FP-16): search them at Bazarr, see
what the providers have and load one by hand, lift the blocks of the providers.

Every order changes something at Bazarr, so it stands in the history as ``action.*`` with
whoever gave it as actor (the login, ``hermes``): ``action.subtitles_searched`` and
``action.subtitle_downloaded`` are the same events the interventions write, without
``problem_id``; ``action.subtitle_providers_reset`` is this area's own.

A film is searched as a whole, a series as a whole, by season or by episode. Bazarr has no
season search and takes a language only per film or episode, so a season, or a series with a
language, becomes one order per episode, for the episodes that miss something (at most
``MAX_EPISODES``). An episode named on its own is searched whatever it misses.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import record
from filmarr.core.titles.events import display_name, title_data
from filmarr.db.base import utcnow
from filmarr.db.models.titles import SubtitleState, Title, TitleInstance, TitleKind
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.subtitles.base import (
    EpisodeSubtitles,
    ProviderStatus,
    SubtitleJob,
)

from .desk import (
    Bazarr,
    SubtitleChoice,
    SubtitleDesk,
    SubtitleError,
    Target,
    language_label,
    parse_language,
)

SUBTITLES_SEARCHED = "action.subtitles_searched"
SUBTITLE_DOWNLOADED = "action.subtitle_downloaded"
PROVIDERS_RESET = "action.subtitle_providers_reset"

MAX_EPISODES = 50
"""Orders for single episodes in one search, at most. Bazarr works them off one by one."""

PAGE = "page"
"""Scope of the hits offered on the page (``SubtitleDesk``)."""


@dataclass(frozen=True)
class Search:
    """What to search. A film or a series by its ID in Radarr or Sonarr, a series narrowed to a
    season, an episode (``season`` and ``episode``) or ``episode_id``; ``language`` as Filmarr
    writes it (``de``, ``en:forced``, ``en:hi``), else whatever is missing."""

    kind: TitleKind
    service_id: int
    """``radarr_id`` or ``sonarr_series_id``."""
    season: int | None = None
    episode: int | None = None
    """The number of the episode in ``season``."""
    episode_id: int | None = None
    """``sonarr_episode_id``, instead of ``season`` and ``episode``."""
    language: str | None = None


@dataclass(frozen=True)
class EpisodeGap:
    """An episode that misses subtitles, live from Bazarr."""

    episode_id: int
    season: int
    episode: int
    title: str
    missing: tuple[str, ...]
    present: tuple[str, ...]
    """The subtitles it has, embedded ones included."""


@dataclass(frozen=True)
class Searched:
    """What was ordered."""

    name: str
    """The title, as the history names it."""
    title_id: int | None
    episodes: tuple[tuple[int, int], ...] = ()
    """Season and number of each episode searched one by one. Empty: the film or the whole
    series."""
    left_out: int = 0
    """Episodes that would have been searched as well, beyond ``MAX_EPISODES``."""
    languages: tuple[str, ...] = ()
    """The language asked for, or the ones that were missing."""


@dataclass(frozen=True)
class Picked:
    choice: SubtitleChoice
    name: str
    title_id: int | None
    episode: tuple[int, int] | None = None


@dataclass(frozen=True)
class BazarrState:
    """The providers and the queue of Bazarr, live."""

    providers: tuple[ProviderStatus, ...]
    jobs: tuple[SubtitleJob, ...]


@dataclass
class _Named:
    """A film or a series as the history names it."""

    title: Title | None
    fallback: str
    connection_id: int | None
    missing: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return display_name(self.title) if self.title is not None else self.fallback

    @property
    def label(self) -> str:
        return f"„{self.name}“"


def episode_code(season: int, episode: int) -> str:
    return f"S{season:02d}E{episode:02d}"


def episode_gap(episode: EpisodeSubtitles) -> EpisodeGap:
    return EpisodeGap(
        episode_id=episode.sonarr_episode_id,
        season=episode.season,
        episode=episode.episode,
        title=episode.title,
        missing=tuple(language_label(language) for language in episode.missing),
        present=tuple(
            dict.fromkeys(language_label(subtitle.language) for subtitle in episode.subtitles)
        ),
    )


class Subtitles:
    """The orders of the page and of Hermes. One per application (``get_subtitles``)."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        services: Bazarr,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session_factory = session_factory
        self._services = services
        self.desk = SubtitleDesk(services, clock=clock)

    # ------------------------------------------------------------------------ reading

    async def state(self) -> BazarrState:
        """Which providers deliver, and what Bazarr is working on."""
        async with self.desk.bazarr() as bazarr:
            return BazarrState(providers=await bazarr.providers(), jobs=await bazarr.jobs())

    async def episodes(self, sonarr_series_id: int) -> list[EpisodeGap]:
        """The episodes of a series that miss subtitles, first season first."""
        async with self.desk.bazarr() as bazarr:
            if await bazarr.series(sonarr_series_id) is None:
                raise SubtitleError("gone", f"Bazarr knows no series {sonarr_series_id}")
            found = await bazarr.episodes(sonarr_series_id)
        return [episode_gap(episode) for episode in found if episode.missing]

    async def candidates(self, target: Target) -> list[SubtitleChoice]:
        """What the providers have for a film or an episode. Takes a while."""
        return await self.desk.find(PAGE, target)

    async def service_id(self, title: Title) -> int | None:
        """The film in Radarr or the series in Sonarr behind ``title``, as Bazarr knows it.
        ``None``: neither Bazarr's list nor the manager has it."""
        async with self._session_factory() as session:
            known = await session.scalar(
                select(SubtitleState.service_id).where(
                    SubtitleState.title_id == title.id, SubtitleState.kind == title.kind
                )
            )
        if known is not None:
            return known
        manager = ServiceKind.RADARR if title.kind is TitleKind.MOVIE else ServiceKind.SONARR
        config = await self._services.config(manager)
        if config is None:
            return None
        async with self._session_factory() as session:
            return await session.scalar(
                select(TitleInstance.service_id).where(
                    TitleInstance.title_id == title.id,
                    TitleInstance.connection_id == config.id,
                )
            )

    # ------------------------------------------------------------------------ orders

    async def search(self, what: Search, *, actor: str, who: str) -> Searched:
        """Have Bazarr search. Raises ``SubtitleError``."""
        language = parse_language(what.language) if what.language else None
        named = await self._named(what.kind, what.service_id)
        episodes: list[EpisodeGap] = []
        targets: list[Target]
        narrowed = what.season is not None or what.episode_id is not None
        if what.kind is TitleKind.MOVIE:
            targets = [Target.movie(what.service_id)]
        elif not narrowed and language is None:
            targets = [Target.series(what.service_id)]
        else:
            episodes = await self._episodes_for(
                what, language_label(language) if language else None
            )
            targets = [Target.episode(episode.episode_id) for episode in episodes]
        left_out = max(0, len(targets) - MAX_EPISODES)
        await self.desk.search(*targets[:MAX_EPISODES], language=language)
        episodes = episodes[:MAX_EPISODES]

        if language is not None:
            languages: tuple[str, ...] = (language_label(language),)
        elif episodes:
            languages = tuple(dict.fromkeys(code for e in episodes for code in e.missing))
        else:
            languages = tuple(named.missing)
        searched = Searched(
            name=named.name,
            title_id=named.title.id if named.title else None,
            episodes=tuple((episode.season, episode.episode) for episode in episodes),
            left_out=left_out,
            languages=languages,
        )
        data: dict[str, Any] = {"languages": list(languages)}
        if len(episodes) == 1:
            data["season"], data["episode"] = searched.episodes[0]
        elif episodes:
            data["seasons"] = sorted({season for season, _ in searched.episodes})
            data["episodes"] = len(episodes)
        if language is not None:
            data["language"] = language_label(language)
        await self._record(
            named, SUBTITLES_SEARCHED, _search_sentence(who, named, searched, language), actor, data
        )
        return searched

    async def pick(self, target: Target, subtitle_id: str, *, actor: str, who: str) -> Picked:
        """Load a hit of ``candidates``. Raises ``SubtitleError``."""
        episode: EpisodeSubtitles | None = None
        if target.kind == "episode":
            async with self.desk.bazarr() as bazarr:
                episode = await bazarr.episode(target.service_id)
            if episode is None:
                raise SubtitleError("gone", f"Bazarr knows no episode {target.service_id}")
            named = await self._named(TitleKind.SERIES, episode.sonarr_series_id)
        elif target.kind == "movie":
            named = await self._named(TitleKind.MOVIE, target.service_id)
        else:
            raise SubtitleError("invalid", "a series has no hits of its own, its episodes do")
        choice = await self.desk.load(PAGE, target, subtitle_id)
        numbers = (episode.season, episode.episode) if episode is not None else None
        where = named.label + (f" {episode_code(*numbers)}" if numbers else "")
        data: dict[str, Any] = {"language": choice.language, "provider": choice.provider}
        if numbers:
            data["season"], data["episode"] = numbers
        await self._record(
            named,
            SUBTITLE_DOWNLOADED,
            f"{who} hat für {where} Untertitel ({choice.language}) von {choice.provider} geladen",
            actor,
            data,
        )
        return Picked(
            choice=choice,
            name=named.name,
            title_id=named.title.id if named.title else None,
            episode=numbers,
        )

    async def reset_providers(self, *, actor: str, who: str) -> tuple[str, ...]:
        """Lift the blocks of all providers. Gives the ones that were blocked."""
        async with self.desk.bazarr() as bazarr:
            blocked = tuple(
                provider.name for provider in await bazarr.providers() if not provider.ok
            )
            await bazarr.reset_providers()
        config = await self._services.config(ServiceKind.BAZARR)
        sentence = f"{who} hat in Bazarr die Sperren der Untertitel-Anbieter aufgehoben"
        if blocked:
            sentence += f" ({', '.join(blocked)})"
        async with self._session_factory() as session:
            record(
                session,
                PROVIDERS_RESET,
                sentence,
                actor=actor,
                data={"service": ServiceKind.BAZARR.value, "providers": list(blocked)},
                connection_id=config.id if config else None,
            )
            await session.commit()
        return blocked

    # ------------------------------------------------------------------------ helpers

    async def _episodes_for(self, what: Search, language: str | None) -> list[EpisodeGap]:
        async with self.desk.bazarr() as bazarr:
            if await bazarr.series(what.service_id) is None:
                raise SubtitleError("gone", f"Bazarr knows no series {what.service_id}")
            every = [episode_gap(episode) for episode in await bazarr.episodes(what.service_id)]
        if what.episode_id is not None or what.episode is not None:
            named = [
                episode
                for episode in every
                if (what.episode_id is not None and episode.episode_id == what.episode_id)
                or (
                    what.episode_id is None
                    and episode.season == what.season
                    and episode.episode == what.episode
                )
            ]
            if not named:
                raise SubtitleError("gone", "Bazarr knows no such episode (or it has no file)")
            return named
        scope = [e for e in every if what.season is None or e.season == what.season]
        wanted = [e for e in scope if (language in e.missing if language else e.missing)]
        if not wanted:
            raise SubtitleError("nothing_missing", "no episode there misses that subtitle")
        return wanted

    async def _named(self, kind: TitleKind, service_id: int) -> _Named:
        """The title behind a film or series of Bazarr, for the history."""
        manager = ServiceKind.RADARR if kind is TitleKind.MOVIE else ServiceKind.SONARR
        manager_config = await self._services.config(manager)
        bazarr_config = await self._services.config(ServiceKind.BAZARR)
        async with self._session_factory() as session:
            state = await session.scalar(
                select(SubtitleState).where(
                    SubtitleState.kind == kind, SubtitleState.service_id == service_id
                )
            )
            title: Title | None = None
            if state is not None and state.title_id is not None:
                title = await session.get(Title, state.title_id)
            if title is None and manager_config is not None:
                title = await session.scalar(
                    select(Title)
                    .join(TitleInstance, TitleInstance.title_id == Title.id)
                    .where(
                        TitleInstance.connection_id == manager_config.id,
                        TitleInstance.service_id == service_id,
                        Title.kind == kind,
                    )
                )
            fallback = state.name if state is not None else _nameless(kind)
            return _Named(
                title=title,
                fallback=fallback,
                connection_id=bazarr_config.id if bazarr_config else None,
                missing=list(state.missing) if state is not None else [],
            )

    async def _record(
        self, named: _Named, event_type: str, sentence: str, actor: str, data: dict[str, Any]
    ) -> None:
        facts: dict[str, Any] = title_data(named.title) if named.title else {"name": named.name}
        facts["service"] = ServiceKind.BAZARR.value
        facts.update(data)
        async with self._session_factory() as session:
            record(
                session,
                event_type,
                sentence,
                actor=actor,
                data={key: value for key, value in facts.items() if value not in (None, [], ())},
                connection_id=named.connection_id,
                title_id=named.title.id if named.title else None,
            )
            await session.commit()


def _nameless(kind: TitleKind) -> str:
    return "Film" if kind is TitleKind.MOVIE else "Serie"


def _search_sentence(who: str, named: _Named, searched: Searched, language: object | None) -> str:
    where = named.label
    episodes: Sequence[tuple[int, int]] = searched.episodes
    if len(episodes) == 1:
        where += f" {episode_code(*episodes[0])}"
    elif episodes:
        seasons = sorted({season for season, _ in episodes})
        season_text = (
            f"Staffel {seasons[0]}"
            if len(seasons) == 1
            else "Staffel " + ", ".join(str(s) for s in seasons[:-1]) + f" und {seasons[-1]}"
        )
        where += f" ({season_text}, {len(episodes)} Folgen)"
    if language is not None and searched.languages:
        return f"{who} hat Bazarr Untertitel ({searched.languages[0]}) für {where} suchen lassen"
    return f"{who} hat Bazarr die fehlenden Untertitel für {where} suchen lassen"
