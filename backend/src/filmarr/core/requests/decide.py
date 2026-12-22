"""Deciding a request in Seerr from Filmarr: approve it, decline it with a reason, or hand a
failed one on again (FP-12.4, moved here for the interventions and Hermes in FP-14).

Seerr decides; Filmarr asks it as the owner of the API key and takes Seerr's answer into the
request at once, so pages show the new state without waiting for the sync.

Two entries go into the history: ``action.request_approved`` or ``action.request_declined``
with whoever decided as actor (what was done in Filmarr), and ``request.approved`` or
``request.declined`` for the title, with that person as ``decided_by`` and the reason. The sync
sees the same state in Seerr later and writes nothing again. Seerr itself takes no reason for a
decline; the reason stays in Filmarr's history (``data.reason``).
"""

import logging
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.core.events import record
from filmarr.core.sync.requests import take_request
from filmarr.core.titles import events
from filmarr.core.titles.refresh import refresh_titles
from filmarr.db.base import utcnow
from filmarr.db.models.titles import Title, TitleRequest
from filmarr.integrations.base import (
    ConnectionConfig,
    IntegrationAuthError,
    IntegrationError,
    ServiceKind,
)
from filmarr.integrations.portal.base import (
    MediaRequest,
    PortalNotFoundError,
    PortalRefusedError,
    RefusalReason,
    RequestPortal,
)

logger = logging.getLogger(__name__)

REASON_LENGTH = 500

type Decision = Literal["approve", "decline", "retry"]

type ErrorCode = Literal[
    "unknown_request", "gone", "no_seerr", "refused", "csrf", "auth", "unreachable"
]


class DecisionError(Exception):
    """A decision Seerr did not take, or that could not be put to it.

    ``code``: ``unknown_request`` (Filmarr knows no such request), ``gone`` (Seerr does not),
    ``no_seerr``, ``refused`` (Seerr said no, mostly because the request no longer waits; with
    ``reason``), ``csrf`` (Seerr's CSRF protection lets no other program change anything),
    ``auth``, ``unreachable``. The message is English, for the logs.
    """

    def __init__(self, code: ErrorCode, message: str, reason: RefusalReason | None = None) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.reason = reason


class Seerr(Protocol):
    """``filmarr.connections.Connections`` is one."""

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]: ...

    async def config(self, kind: ServiceKind) -> ConnectionConfig | None: ...


@dataclass(frozen=True)
class Decided:
    request_id: int
    """The request in Filmarr."""
    service_id: int
    """Its number in Seerr."""
    status: str
    """What Seerr says now: ``approved``, ``declined``, ``pending``, ..."""
    title_id: int | None
    name: str


async def decide_request(
    session: AsyncSession,
    services: Seerr,
    request_id: int,
    decision: Decision,
    *,
    actor: str,
    who: str,
    reason: str | None = None,
    now: datetime | None = None,
) -> Decided:
    """Put the decision to Seerr, take its answer into the request and write the history.
    Commits. ``who`` is the name in the sentences (the login, ``Hermes``)."""
    row = await session.get(TitleRequest, request_id)
    if row is None:
        raise DecisionError("unknown_request", f"no request {request_id}")
    title = await session.get(Title, row.title_id)
    service_id, connection_id = row.service_id, row.connection_id
    reason = (reason or "").strip()[:REASON_LENGTH] or None
    try:
        async with services.seerr() as seerr:
            changed = await _ask(seerr, service_id, decision)
    except LookupError as exc:  # NoConnectionError
        raise DecisionError("no_seerr", "no active Seerr connection") from exc
    except PortalNotFoundError as exc:
        raise DecisionError("gone", str(exc)) from exc
    except PortalRefusedError as exc:
        raise DecisionError("refused", exc.detail or str(exc), exc.reason) from exc
    except IntegrationAuthError as exc:
        # The adapter names Seerr's CSRF protection when that is what refuses.
        raise DecisionError("csrf" if "CSRF" in str(exc) else "auth", str(exc)) from exc
    except (IntegrationError, UnreadableCredentialsError) as exc:
        logger.info("Request %d not decided in Seerr: %s", service_id, exc)
        raise DecisionError("unreachable", str(exc)) from exc

    now = now or utcnow()
    before = row.status
    take_request(row, changed)
    row.synced_at = now
    name = title.name if title else f"#{service_id}"
    data: dict[str, Any] = {
        "request_id": service_id,
        "kind": title.kind.value if title else None,
        "name": name,
        "year": title.year if title else None,
        "tmdb_id": title.tmdb_id if title else None,
        "seasons": list(row.seasons or []),
        "requested_by": row.requested_by_name,
        "status": row.status,
    }
    if reason:
        data["reason"] = reason
    event_type, sentence = _ACTIONS[decision]
    record(
        session,
        event_type,
        sentence.format(who=who, name=name) + (f": {reason}" if reason else ""),
        actor=actor,
        data={key: value for key, value in data.items() if value is not None},
        connection_id=connection_id,
        title_id=title.id if title else None,
    )
    if title is not None:
        if decision != "retry":
            _write_title_event(session, title, row, before, who, reason, now)
        await session.flush()
        bazarr = await services.config(ServiceKind.BAZARR)
        await refresh_titles(session, [title.id], now=now, subtitles_known=bazarr is not None)
    await session.commit()
    return Decided(
        request_id=request_id,
        service_id=service_id,
        status=row.status,
        title_id=title.id if title else None,
        name=name,
    )


_ACTIONS: dict[Decision, tuple[str, str]] = {
    "approve": ("action.request_approved", "{who} hat die Anfrage für „{name}“ freigegeben"),
    "decline": ("action.request_declined", "{who} hat die Anfrage für „{name}“ abgelehnt"),
    "retry": ("action.request_retried", "{who} hat die Anfrage für „{name}“ erneut weitergegeben"),
}

_STATUS_EVENTS = {
    "approved": (events.REQUEST_APPROVED, "freigegeben"),
    "declined": (events.REQUEST_DECLINED, "abgelehnt"),
    "failed": (events.REQUEST_FAILED, "freigegeben, aber in Seerr fehlgeschlagen"),
}


def _write_title_event(
    session: AsyncSession,
    title: Title,
    row: TitleRequest,
    before: str,
    who: str,
    reason: str | None,
    now: datetime,
) -> None:
    """The step in the title's history, as the sync would write it, with the person who
    decided and the reason. Nothing when Seerr's state did not change."""
    found = _STATUS_EVENTS.get(row.status)
    if found is None or row.status == before:
        return
    event_type, verb = found
    seasons = f" ({events.episodes_text(row.seasons, 0)})" if row.seasons else ""
    message = f"Anfrage für „{events.display_name(title)}“{seasons} {verb} von {who}"
    data: dict[str, Any] = {
        "request_id": row.service_id,
        "status": row.status,
        "is_4k": row.is_4k,
        "seasons": row.seasons,
        "requested_by": row.requested_by_name,
        "requested_by_id": row.requested_by_id,
        "decided_by": who,
    }
    if reason:
        data["reason"] = reason
        message += f": {reason}"
    events.write(
        session,
        title,
        event_type,
        message,
        data=data,
        connection_id=row.connection_id,
        occurred_at=now,
    )


async def _ask(seerr: RequestPortal, service_id: int, decision: Decision) -> MediaRequest:
    if decision == "approve":
        return await seerr.approve_request(service_id)
    if decision == "decline":
        return await seerr.decline_request(service_id)
    return await seerr.retry_request(service_id)
