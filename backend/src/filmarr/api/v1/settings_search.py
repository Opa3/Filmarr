"""The search in the settings (``docs/einstellungen.md#suche-in-den-einstellungen``).

``/settings-search/index`` is what this app tells the other one: what its settings pages hold,
for admins and the API key like every route. It works whether this app searches in the other one
or not. ``/settings-search/other`` is what the page of the settings asks: the other app's index,
read for the person (nothing, while the search across both apps is off).
"""

import asyncio
import logging
from typing import Annotated

import httpx
from fastapi import APIRouter, Query
from pydantic import ValidationError

from filmarr import __version__
from filmarr.api.deps import ContextDep, SettingsDep, SettingsStoreDep
from filmarr.connections import get_companions
from filmarr.core.settings.sections.settings_search import SettingsSearchSettings
from filmarr.core.settings_search.index import (
    APP,
    Language,
    SettingsIndex,
    read_entries,
)
from filmarr.core.settings_search.other import OtherEntry, OtherSettings, State
from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationUnavailableError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings-search", tags=["settings"])

LanguageQuery = Annotated[
    Language, Query(alias="lang", description="Language of the labels and texts.")
]

OTHER_TIMEOUT = httpx.Timeout(8.0, connect=3.0)
"""The search does not wait long for the other app: without it, it shows its own part."""
OTHER_DEADLINE = 10.0
"""Seconds for the whole answer, however slowly it trickles in (the timeouts above are per
read)."""
INDEX_PATH = "/api/v1/settings-search/index"


@router.get("/index")
async def get_index(settings: SettingsDep, language: LanguageQuery = "de") -> SettingsIndex:
    """What the pages of the settings hold, as the other app searches it."""
    return SettingsIndex(
        app=APP, version=__version__, entries=read_entries(settings.static_dir, language)
    )


@router.get("/other")
async def get_other(
    context: ContextDep, store: SettingsStoreDep, language: LanguageQuery = "de"
) -> OtherSettings:
    """The settings of the other app. ``state`` ``off`` while the search across both is off."""
    if not store.get(SettingsSearchSettings).other_app:
        return OtherSettings(enabled=False, state="off")
    return await _read_other(context, language)


def _without_entries(
    state: State, *, message: str | None = None, url: str | None = None
) -> OtherSettings:
    return OtherSettings(enabled=True, state=state, message=message, url=url, entries=[])


async def _read_other(context: ContextDep, language: Language) -> OtherSettings:
    """The index of AudioARR's settings, or why there is none. Never raises."""
    client = get_companions(context).audioarr(timeout=OTHER_TIMEOUT)
    if client is None:
        return _without_entries("not_set_up")
    url = client.link("/")
    async with client:
        try:
            async with asyncio.timeout(OTHER_DEADLINE):
                answer = await client.get_json(INDEX_PATH, {"lang": language})
            index = SettingsIndex.model_validate(answer)
        except IntegrationAuthError as error:
            return _without_entries("refused", message=str(error), url=url)
        except IntegrationUnavailableError as error:
            return _without_entries("unreachable", message=str(error), url=url)
        except IntegrationError as error:
            state: State = "outdated" if error.status_code == 404 else "invalid"
            return _without_entries(state, message=str(error), url=url)
        except TimeoutError:
            return _without_entries(
                "unreachable", message="AudioARR did not answer in time", url=url
            )
        except ValidationError:
            return _without_entries(
                "invalid", message="AudioARR: the answer is not an index", url=url
            )
        except Exception:  # an answer that breaks the reading (encoding, nesting) is no index
            logger.warning(
                "AudioARR's answer to the settings index could not be read", exc_info=True
            )
            return _without_entries(
                "invalid", message="AudioARR: the answer could not be read", url=url
            )
    if index.app != "audioarr":
        return _without_entries(
            "invalid", message="The address leads to another app than AudioARR", url=url
        )
    base = url.rstrip("/")
    return OtherSettings(
        enabled=True,
        state="ok",
        version=index.version,
        url=url,
        entries=[
            OtherEntry(**entry.model_dump(), href=f"{base}{entry.path}") for entry in index.entries
        ],
    )
