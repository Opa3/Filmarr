"""Settings that are entered once for both apps (``docs/einstellungen-teilen.md``). Admins only.

Two directions of the same thing:

- ``GET /companion/settings/{group}`` is what this app hands out to AudioARR: its access data for
  the language model, the notification channels or the download services, in plain text. Only
  for the API key (a browser never gets them) and only while the switch ``share_settings`` of the
  section ``audioarr`` is on.
- ``GET /companion/taste`` is what this app hands out to AudioARR for its suggestions: the films
  and series one person watched lately, by their login (``docs/vorschlaege-gemeinsam.md``). Only
  for the API key, too. What AudioARR does with it is the switch of AudioARR.
- ``GET`` and ``POST /companion/transfer/{group}`` are what the page does: ask AudioARR for them,
  show how they compare with this app's, and take over what the person chose.
"""

import asyncio
import logging
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Body, HTTPException, Query, status
from pydantic import BaseModel, ValidationError

from filmarr import __version__
from filmarr.api.deps import ContextDep, CurrentUserDep, JobsDep, SessionDep
from filmarr.connections import get_companions
from filmarr.core.auth.principal import AuthMethod
from filmarr.core.companion import (
    Group,
    Offer,
    Row,
    Shared,
    TransferResult,
    apply,
    compare,
    offer,
    offer_taste,
)
from filmarr.core.companion.taste import MAX_ITEMS
from filmarr.core.settings.sections.audioarr import AudioarrSettings
from filmarr.integrations.base import (
    IntegrationAuthError,
    IntegrationError,
    IntegrationUnavailableError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/companion", tags=["companion"])

OTHER_TIMEOUT = httpx.Timeout(8.0, connect=3.0)
OTHER_DEADLINE = 10.0
CHECK_JOB = "connections.check"
"""The job that checks a connection (``api/v1/connections.py``)."""


@router.get("/settings/{group}")
async def shared_settings(group: Group, user: CurrentUserDep, context: ContextDep) -> Shared:
    """What this app hands out to AudioARR for ``group``, secrets in plain text."""
    if user.method is not AuthMethod.API_KEY:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only AudioARR's request with the API key may read this"
        )
    if not context.settings_store.get(AudioarrSettings).share_settings:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Sharing settings is switched off in this app"
        )
    logger.info("Settings handed out to the sister app: %s", group)
    return Shared(
        app="filmarr", version=__version__, group=group, sections=await offer(context, group)
    )


@router.get("/taste")
async def taste(
    user: CurrentUserDep,
    session: SessionDep,
    login: Annotated[str, Query(min_length=1, max_length=255)],
    limit: Annotated[int, Query(ge=1, le=MAX_ITEMS)] = 40,
) -> Offer:
    """The films and series the person with this ``login`` watched, the latest first. A login
    no person of Filmarr has gives ``person: "unknown"`` and no titles."""
    if user.method is not AuthMethod.API_KEY:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only AudioARR's request with the API key may read this"
        )
    person, items = await offer_taste(session, login=login, limit=limit)
    return Offer(app="filmarr", version=__version__, person=person, items=items)


class Preview(BaseModel):
    state: Literal["ok", "off", "not_set_up", "unreachable", "refused", "outdated", "invalid"]
    """``off``: AudioARR's switch for sharing is off. ``refused``: its key is wrong.
    ``outdated``: its version does not know this yet."""
    message: str | None = None
    """What went wrong, in English, from the connection."""
    version: str | None = None
    rows: list[Row] = []


class TransferChoice(BaseModel):
    overwrite: bool = False
    """Also replace values that are different here. Off: only fields that are empty here."""


class Transferred(BaseModel):
    result: TransferResult
    preview: Preview


@router.get("/transfer/{group}")
async def preview_transfer(group: Group, context: ContextDep) -> Preview:
    """How AudioARR's values for ``group`` compare with this app's. Never raises: the page
    shows why there is nothing."""
    preview, _ = await _fetch(group, context)
    return preview


@router.post("/transfer/{group}")
async def transfer(
    group: Group,
    context: ContextDep,
    jobs: JobsDep,
    choice: Annotated[TransferChoice | None, Body()] = None,
) -> Transferred:
    """Take over AudioARR's values for ``group``: the fields that are empty here, and with
    ``overwrite`` the different ones too."""
    preview, offered = await _fetch(group, context)
    if preview.state != "ok" or offered is None:
        raise HTTPException(status.HTTP_409_CONFLICT, preview.message or preview.state)
    done = await apply(context, group, offered, overwrite=choice.overwrite if choice else False)
    for connection_id in done.check:
        await jobs.enqueue(
            CHECK_JOB,
            {"connection_id": connection_id},
            dedupe_key=f"{CHECK_JOB}:{connection_id}",
            priority=1,
        )
    after, _ = await _fetch(group, context)
    return Transferred(result=done.result, preview=after)


async def _fetch(
    group: Group, context: ContextDep
) -> tuple[Preview, dict[str, dict[str, object]] | None]:
    client = get_companions(context).audioarr(timeout=OTHER_TIMEOUT)
    if client is None:
        return Preview(state="not_set_up"), None
    async with client:
        try:
            async with asyncio.timeout(OTHER_DEADLINE):
                answer = await client.shared_settings(group)
            shared = Shared.model_validate(answer)
        except IntegrationAuthError as error:
            return Preview(state="refused", message=str(error)), None
        except IntegrationUnavailableError as error:
            return Preview(state="unreachable", message=str(error)), None
        except IntegrationError as error:
            if error.status_code == status.HTTP_409_CONFLICT:
                return Preview(state="off", message=str(error)), None
            kind: Literal["outdated", "invalid"] = (
                "outdated" if error.status_code == status.HTTP_404_NOT_FOUND else "invalid"
            )
            return Preview(state=kind, message=str(error)), None
        except TimeoutError:
            return Preview(state="unreachable", message="AudioARR did not answer in time"), None
        except ValidationError:
            return Preview(state="invalid", message="AudioARR: the answer is not like that"), None
        except Exception:  # an answer that breaks the reading is not what AudioARR sends
            logger.warning("AudioARR's answer for the settings could not be read", exc_info=True)
            return Preview(state="invalid", message="AudioARR: the answer could not be read"), None
    if shared.app != "audioarr" or shared.group != group:
        return Preview(
            state="invalid", message="The address leads to another app than AudioARR"
        ), None
    rows = await compare(context, group, shared.sections)
    return Preview(state="ok", version=shared.version, rows=rows), shared.sections
