"""The blocklists of Radarr and Sonarr: which releases they do not load any more, and why, and
letting one be loaded again. Admins only. See ``docs/radarr-sonarr.md``."""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.connections import get_connections
from filmarr.context import AppContext
from filmarr.core.problems.blocklist import BlockedReleases, BlocklistError
from filmarr.core.titles.events import display_name
from filmarr.core.titles.queries import titles_by_id
from filmarr.db.models.titles import TitleKind
from filmarr.integrations.base import ServiceKind

router = APIRouter(prefix="/blocklist", tags=["blocklist"])

type Service = Literal["radarr", "sonarr"]


class BlockedTitleOut(BaseModel):
    id: int
    kind: TitleKind
    name: str
    year: int | None


class BlockedOut(BaseModel):
    service: Service
    id: int
    """For ``DELETE /blocklist/{service}/{id}``. The number belongs to the service."""
    release: str | None
    title: BlockedTitleOut | None
    """``None``: Filmarr does not know the film or series (any more)."""
    blocked_at: datetime | None
    message: str | None
    """Why, in the words of the service, such as ``Manually marked as failed``."""
    indexer: str | None
    protocol: str
    quality: str | None


class BlocklistFailure(BaseModel):
    code: str
    """``unknown_entry`` (no longer on the list), ``no_connection``, ``auth``,
    ``unreachable``."""
    message: str
    """English, for the logs."""


class FailedOut(BaseModel):
    service: Service
    code: str
    """``auth`` or ``unreachable``."""


class BlocklistOut(BaseModel):
    items: list[BlockedOut]
    """Newest first, both services together. A release that is on the list several times is one
    item."""
    failed: list[FailedOut]
    """The services that could not be asked: their part is missing in ``items``."""
    more: list[Service]
    """The services that block more than the newest 1000 entries, which are all that is read."""


class _Error(BaseModel):
    detail: BlocklistFailure


_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": _Error, "description": "Not on the blocklist (any more)."},
    409: {"model": _Error, "description": "The service is not connected."},
    502: {"model": _Error, "description": "The service cannot be reached or lets nobody in."},
}
_STATUS = {
    "unknown_entry": status.HTTP_404_NOT_FOUND,
    "no_connection": status.HTTP_409_CONFLICT,
}
"""Everything else is 502."""


def _releases(context: AppContext) -> BlockedReleases:
    return BlockedReleases(context.session_factory, get_connections(context))


@router.get("")
async def list_blocked(session: SessionDep, context: ContextDep) -> BlocklistOut:
    """What Radarr and Sonarr do not load any more, as they say it now. A service that does not
    answer is named in ``failed``, the other one is listed all the same."""
    found = await _releases(context).read()
    titles = await titles_by_id(session, {r.title_id for r in found.releases if r.title_id})
    items: list[BlockedOut] = []
    for blocked in found.releases:
        title = titles.get(blocked.title_id or 0)
        items.append(
            BlockedOut(
                service=blocked.service.value,
                id=blocked.id,
                release=blocked.release,
                title=BlockedTitleOut(
                    id=title.id, kind=title.kind, name=display_name(title), year=title.year
                )
                if title is not None
                else None,
                blocked_at=blocked.blocked_at,
                message=blocked.message,
                indexer=blocked.indexer,
                protocol=blocked.protocol,
                quality=blocked.quality,
            )
        )
    return BlocklistOut(
        items=items,
        failed=[FailedOut(service=s.value, code=code) for s, code in found.failed.items()],
        more=[service.value for service in found.more],
    )


@router.delete("/{service}/{entry_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
async def unblock(
    service: Service, entry_id: int, context: ContextDep, user: CurrentUserDep
) -> None:
    """Take a release off the blocklist, with every entry it has there. The service may load it
    again the next time it finds it; nothing is searched now. It stands in the history as
    ``action.release_unblocked`` with the login as actor."""
    try:
        await _releases(context).lift(
            ServiceKind(service), entry_id, actor=user.actor, who=user.name
        )
    except BlocklistError as exc:
        body = BlocklistFailure(code=exc.code, message=str(exc))
        code = _STATUS.get(exc.code, status.HTTP_502_BAD_GATEWAY)
        raise HTTPException(code, body.model_dump()) from exc
