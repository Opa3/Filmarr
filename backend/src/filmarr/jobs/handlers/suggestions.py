"""Suggestions of films and series from the watch history and a sentence: job ``ai.suggest``
(FP-23.1, ``core/ai/suggestions.py``).

A person asks on the page "Vorschläge" (``POST /api/v1/suggestions``); the job asks the model,
checks the answer against Seerr or the library and returns what is left (see ``_ai.feature``).
Nothing runs by itself, and nothing at all while the switch is off.
"""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any

import httpx
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.connections import get_companions, get_connections
from filmarr.context import AppContext
from filmarr.core.ai.suggestions import (
    Scope,
    SuggestionError,
    SuggestionQuery,
    SuggestionRun,
    suggest,
)
from filmarr.core.companion.taste import Audiobooks, Entry, Offer
from filmarr.core.settings.sections.audioarr import AudioarrSettings
from filmarr.core.settings.sections.suggestions import SuggestionsSettings
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.base import IntegrationError
from filmarr.jobs.handlers._ai import TIMEOUT, feature, get_ai
from filmarr.jobs.registry import JobRegistry

logger = logging.getLogger(__name__)

SUGGEST = "ai.suggest"
AUDIOARR_TIMEOUT = httpx.Timeout(8.0, connect=3.0)
AUDIOARR_DEADLINE = 10.0


def query_of(payload: Mapping[str, Any], settings: SuggestionsSettings) -> SuggestionQuery:
    """The query a job payload describes, with the sizes from the settings."""
    kind = payload.get("kind")
    person = payload.get("person_id")
    account = payload.get("user_id")
    return SuggestionQuery(
        scope=Scope(payload.get("scope", Scope.NEW)),
        person_id=int(person) if person is not None else None,
        user_id=str(account) if account else None,
        kind=TitleKind(kind) if kind else None,
        wish=str(payload.get("wish") or ""),
        count=settings.count,
        history_titles=settings.history_titles,
        actor=str(payload.get("actor") or "system"),
    )


def audiobooks_of(context: AppContext) -> Audiobooks | None:
    """What AudioARR says a person listened to, while ``audiobooks_in_suggestions`` is on and
    AudioARR is set up; ``None`` otherwise. A failing AudioARR is no failure of the run: the
    suggestions go by the history of Jellyfin alone."""
    if not context.settings_store.get(AudioarrSettings).audiobooks_in_suggestions:
        return None
    companions = get_companions(context)

    async def heard(logins: Sequence[str]) -> list[Entry]:
        client = companions.audioarr(timeout=AUDIOARR_TIMEOUT)
        if client is None:
            return []
        async with client:
            for login in logins:
                try:
                    async with asyncio.timeout(AUDIOARR_DEADLINE):
                        offered = Offer.model_validate(await client.taste(login))
                except (IntegrationError, TimeoutError, ValidationError) as error:
                    logger.warning("The audiobooks of AudioARR could not be read: %s", error)
                    return []
                if offered.app != "audioarr":
                    return []
                if offered.person == "found":
                    return [entry for entry in offered.items if entry.kind == "audiobook"]
        return []

    return heard


def register(registry: JobRegistry, context: AppContext) -> None:
    async def run(session: AsyncSession, payload: Mapping[str, Any]) -> SuggestionRun:
        settings = context.settings_store.get(SuggestionsSettings)
        if not settings.enabled:
            raise SuggestionError("Die Vorschläge sind ausgeschaltet (Einstellungen, KI)")
        return await suggest(
            session,
            get_ai(context),
            get_connections(context),
            query_of(payload, settings),
            audiobooks=audiobooks_of(context),
        )

    # A model that cannot answer is no failure of the job: a person asks again.
    registry.register(SUGGEST, feature(context, run), max_attempts=1, timeout=TIMEOUT)
