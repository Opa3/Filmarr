"""The tool ``search_subtitles`` (FP-16): Bazarr searches the missing subtitles of a film or a
series, of one season, one episode or in one language, and loads the best fitting ones.

It runs over the same orders as the page "Untertitel" (``core/subtitles/orders.py``), with
``hermes`` as actor, and needs no switch: a search changes nothing in the library but adds
subtitle files. Choosing a hit by hand stays on the page (FP-14 offers ``pick_subtitles`` only
there), so Bazarr's handles and the providers' links never reach the agent.

The title is named as for ``get_status``: ``query``, ``tmdb_id`` or ``title_id``.
"""

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from pydantic import Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.events import HERMES
from filmarr.core.hermes.base import Services, ToolError, ToolSpec, compact
from filmarr.core.hermes.status import StatusArgs, StatusTools
from filmarr.core.hermes.texts import listing
from filmarr.core.settings import SettingsStore
from filmarr.core.settings.sections.hermes import HermesLanguage
from filmarr.core.subtitles.desk import SubtitleError
from filmarr.core.subtitles.orders import Search, Searched, Subtitles, episode_code
from filmarr.core.subtitles.queries import gap_of_title
from filmarr.db.base import utcnow
from filmarr.db.models.titles import TitleKind

SEARCH_SUBTITLES_TOOL = "search_subtitles"
LANGUAGE_PATTERN = r"^[a-z]{2,3}(:(forced|hi))?$"


class SubtitleSearchArgs(StatusArgs):
    season: int | None = Field(
        default=None, ge=0, le=1000, description="Only this season of a series."
    )
    episode: int | None = Field(
        default=None, ge=0, le=10000, description="Only this episode of `season`."
    )
    language: str | None = Field(
        default=None,
        pattern=LANGUAGE_PATTERN,
        description=(
            "Only this language, as Bazarr writes it: de, en, en:forced (forced, for foreign "
            "dialogue only), en:hi (hearing impaired). Left out: whatever is missing."
        ),
    )

    @model_validator(mode="after")
    def _episode_in_a_season(self) -> "SubtitleSearchArgs":
        if self.episode is not None and self.season is None:
            raise ValueError("an episode needs its season")
        return self


SUBTITLE_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name=SEARCH_SUBTITLES_TOOL,
        title="Search subtitles",
        description=(
            "Have Bazarr search the missing subtitles of a film or series, or of one season, "
            "one episode or in one language, and load the best fitting ones. Name the title "
            "with query, tmdb_id or title_id as for get_status. Bazarr works in the "
            "background; the subtitles usually arrive within minutes. Without language it "
            "searches what Bazarr misses; if nothing is missing, it says so and searches nothing."
        ),
        arguments=SubtitleSearchArgs,
        read_only=False,
    ),
)

_NAMES: dict[HermesLanguage, dict[str, str]] = {
    HermesLanguage.DE: {
        "de": "Deutsch",
        "en": "Englisch",
        "fr": "Französisch",
        "es": "Spanisch",
        "it": "Italienisch",
        "nl": "Niederländisch",
        "pt": "Portugiesisch",
        "pl": "Polnisch",
        "sv": "Schwedisch",
        "da": "Dänisch",
        "no": "Norwegisch",
        "fi": "Finnisch",
        "tr": "Türkisch",
        "ru": "Russisch",
        "ja": "Japanisch",
        "ko": "Koreanisch",
        "zh": "Chinesisch",
        "forced": "erzwungen",
        "hi": "für Hörgeschädigte",
    },
    HermesLanguage.EN: {
        "de": "German",
        "en": "English",
        "fr": "French",
        "es": "Spanish",
        "it": "Italian",
        "nl": "Dutch",
        "pt": "Portuguese",
        "pl": "Polish",
        "sv": "Swedish",
        "da": "Danish",
        "no": "Norwegian",
        "fi": "Finnish",
        "tr": "Turkish",
        "ru": "Russian",
        "ja": "Japanese",
        "ko": "Korean",
        "zh": "Chinese",
        "forced": "forced",
        "hi": "hearing impaired",
    },
}


def language_name(language: HermesLanguage, label: str) -> str:
    """``en:forced`` → ``Englisch (erzwungen)``; a code it does not know stays as it is."""
    code, _, variant = label.partition(":")
    names = _NAMES[language]
    name = names.get(code, code)
    return f"{name} ({names[variant]})" if variant in ("forced", "hi") else name


class SubtitleTools(StatusTools):
    """The handler of ``search_subtitles``. ``after`` runs after each search: the page's
    recheck of Bazarr two minutes later."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        settings_store: SettingsStore,
        services: Callable[[], Services],
        subtitles: Callable[[], Subtitles],
        after: Callable[[], Awaitable[None]],
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        super().__init__(
            session_factory=session_factory,
            settings_store=settings_store,
            services=services,
            clock=clock,
        )
        self._subtitles = subtitles
        self._after = after

    def handlers(self) -> dict[str, tuple[type[SubtitleSearchArgs], Any]]:
        return {SEARCH_SUBTITLES_TOOL: (SubtitleSearchArgs, self.search_subtitles)}

    async def search_subtitles(self, args: SubtitleSearchArgs) -> dict[str, Any]:
        async with self._sessions() as session:
            found = await self._find(session, args)
            if isinstance(found, dict):
                return found
            gap = await gap_of_title(session, found.id)
        title = found
        name = self._label(title)
        narrowed = args.season is not None
        if title.kind is TitleKind.MOVIE and narrowed:
            raise ToolError(self._say("subtitles.not_series", title=name))
        if args.language is None and not narrowed and gap is None:
            return {
                "result": "nothing_missing",
                "text": self._say("subtitles.nothing_missing", title=name),
                "title_id": title.id,
            }
        orders = self._subtitles()
        service_id = await orders.service_id(title)
        if service_id is None:
            raise ToolError(self._say("subtitles.unknown", title=name))
        what = Search(
            kind=title.kind,
            service_id=service_id,
            season=args.season,
            episode=args.episode,
            language=args.language,
        )
        try:
            searched = await orders.search(what, actor=HERMES, who="Hermes")
        except SubtitleError as exc:
            if exc.code == "nothing_missing":
                return {
                    "result": "nothing_missing",
                    "text": self._say("subtitles.nothing_missing_there", title=name),
                    "title_id": title.id,
                }
            raise ToolError(self._failure(exc, name)) from None
        await self._after()
        return compact(
            {
                "result": "searching",
                "text": self._searching(name, searched),
                "title_id": title.id,
                "languages": list(searched.languages),
                "episodes": [episode_code(*numbers) for numbers in searched.episodes],
                "left_out": searched.left_out or None,
            }
        )

    def _searching(self, name: str, searched: Searched) -> str:
        languages = listing(
            self._language, [language_name(self._language, code) for code in searched.languages]
        )
        episodes = searched.episodes
        if len(episodes) == 1:
            where = f"{name} {episode_code(*episodes[0])}"
        elif episodes:
            where = self._say("subtitles.episodes_of", count=len(episodes), title=name)
        else:
            where = name
        key = "subtitles.searching" if languages else "subtitles.searching_any"
        text = self._say(key, title=where, languages=languages)
        if searched.left_out:
            text += " " + self._say("subtitles.left_out", count=searched.left_out)
        return text

    def _failure(self, exc: SubtitleError, name: str) -> str:
        match exc.code:
            case "no_connection":
                return self._say("subtitles.no_bazarr")
            case "gone":
                return self._say("subtitles.gone", title=name)
            case "refused":
                return self._say("subtitles.refused", error=exc.reason or str(exc))
            case "csrf" | "auth":
                return self._say("subtitles.locked_out")
            case "unreachable":
                return self._say("subtitles.unreachable")
            case _:
                return self._say("subtitles.failed", error=str(exc))
