"""The shared overview of AudioARR and Filmarr (``docs/gesamtuebersicht.md``).

``/dashboard/feed`` is what this app tells the other one: what is stuck, what loads and what is
new, for admins and the API key like every route. It works whether this app shows the page or
not. ``/dashboard`` is the page: this app's feed and AudioARR's, put together.
"""

import asyncio
import logging
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Query
from pydantic import ValidationError

from filmarr.api.deps import ContextDep, SessionDep, SettingsStoreDep
from filmarr.connections import get_companions
from filmarr.core.dashboard.feed import Feed, build_feed
from filmarr.core.dashboard.merge import Dashboard, OtherApp, empty_column, merge
from filmarr.core.settings.sections.dashboard import DashboardSettings
from filmarr.db.base import utcnow
from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationUnavailableError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

type Language = Literal["de", "en"]
LanguageQuery = Annotated[
    Language, Query(alias="lang", description="Language of the sentences in ``text``.")
]
DaysQuery = Annotated[int, Query(ge=1, le=60, description="How far back ``recent`` reaches.")]

OTHER_TIMEOUT = httpx.Timeout(8.0, connect=3.0)
"""The page does not wait long for the other app: without it, it shows its own part."""
OTHER_DEADLINE = 10.0
"""Seconds for the whole answer, however slowly it trickles in (the timeouts above are per
read)."""
FEED_PATH = "/api/v1/dashboard/feed"


@router.get("/feed")
async def get_feed(
    session: SessionDep, language: LanguageQuery = "de", days: DaysQuery = 7
) -> Feed:
    """What is stuck, what loads and what is new in this app."""
    return await build_feed(session, now=utcnow(), language=language, days=days)


@router.get("")
async def get_dashboard(
    context: ContextDep,
    session: SessionDep,
    store: SettingsStoreDep,
    language: LanguageQuery = "de",
) -> Dashboard:
    """The page: both apps in three columns. Empty while the page is switched off."""
    settings = store.get(DashboardSettings)
    if not settings.enabled:
        return Dashboard(
            enabled=False,
            new_days=settings.new_days,
            stuck=empty_column(),
            loading=empty_column(),
            recent=empty_column(),
        )
    own = await build_feed(session, now=utcnow(), language=language, days=settings.new_days)
    other, state = await _other_feed(context, language, settings.new_days)
    try:
        stuck, loading, recent = merge(own, other, other_url=state.url)
    except Exception:  # whatever the other app sent, the page keeps its own part
        logger.warning("AudioARR's feed could not be put together with the own one", exc_info=True)
        state = OtherApp(
            app="audioarr",
            state="invalid",
            message="AudioARR: the answer could not be put together",
            url=state.url,
        )
        stuck, loading, recent = merge(own, None, other_url=None)
    return Dashboard(
        enabled=True,
        new_days=settings.new_days,
        stuck=stuck,
        loading=loading,
        recent=recent,
        other=state,
    )


async def _other_feed(
    context: ContextDep, language: Language, days: int
) -> tuple[Feed | None, OtherApp]:
    """AudioARR's feed, or why there is none. Never raises: the page works without it."""
    companions = get_companions(context)
    client = companions.audioarr(timeout=OTHER_TIMEOUT)
    if client is None:
        return None, OtherApp(app="audioarr", state="not_set_up")
    url = client.link("/")
    async with client:
        try:
            async with asyncio.timeout(OTHER_DEADLINE):
                answer = await client.get_json(FEED_PATH, {"lang": language, "days": days})
            feed = Feed.model_validate(answer)
        except IntegrationAuthError as error:
            return None, OtherApp(app="audioarr", state="refused", message=str(error), url=url)
        except IntegrationUnavailableError as error:
            return None, OtherApp(app="audioarr", state="unreachable", message=str(error), url=url)
        except IntegrationError as error:
            state: Literal["outdated", "invalid"] = (
                "outdated" if error.status_code == 404 else "invalid"
            )
            return None, OtherApp(app="audioarr", state=state, message=str(error), url=url)
        except TimeoutError:
            return None, OtherApp(
                app="audioarr",
                state="unreachable",
                message="AudioARR did not answer in time",
                url=url,
            )
        except ValidationError:
            return None, OtherApp(
                app="audioarr",
                state="invalid",
                message="AudioARR: the answer is not a feed",
                url=url,
            )
        except Exception:  # an answer that breaks the reading (encoding, nesting) is not a feed
            logger.warning("AudioARR's answer to the feed could not be read", exc_info=True)
            return None, OtherApp(
                app="audioarr",
                state="invalid",
                message="AudioARR: the answer could not be read",
                url=url,
            )
    if feed.app != "audioarr":
        return None, OtherApp(
            app="audioarr",
            state="invalid",
            message="The address leads to another app than AudioARR",
            url=url,
        )
    return feed, OtherApp(app="audioarr", state="ok", version=feed.version, url=url)
