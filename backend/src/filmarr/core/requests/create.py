"""A person of the household asks for a film or a series from a page of Filmarr (FP-23.1: the
button on a suggestion). Seerr stays the place where requests live; Filmarr puts the request
to it and writes it into the history, the way ``decide.py`` does for a decision.

Whose request it is: a person's own account in Seerr (their rights and quota count) when the
suggestion was made for them and they have one, else the owner of Filmarr's API key. The
admin who presses the button decides, so a request that waits is approved at once.
"""

import logging
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Literal, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.events import record
from filmarr.core.people.store import get_person
from filmarr.db.models.people import AccountKind
from filmarr.integrations.base import IntegrationError
from filmarr.integrations.portal.base import (
    MediaStatus,
    NewRequest,
    PortalRefusedError,
    RefusalReason,
    RequestPortal,
    RequestStatus,
    TitleDetails,
    TitleKind,
)

logger = logging.getLogger(__name__)


class Seerr(Protocol):
    """``filmarr.connections.Connections`` is one."""

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]: ...


type Result = Literal["requested", "available", "already_requested", "nothing_to_request"]


class RequestError(Exception):
    """The request did not go through. ``code``: ``no_seerr``, ``blocklisted``, ``refused``
    (Seerr said no, the message says why), ``unreachable``. The message is German, for the UI."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Created:
    result: Result
    title: str
    year: int | None
    request_id: int | None
    """The request in Seerr, ``None`` when nothing was asked."""
    waiting: str | None = None
    """Why it still waits for approval, if the approval failed."""


def _label(details: TitleDetails) -> str:
    return f"„{details.title}“ ({details.year})" if details.year else f"„{details.title}“"


async def _seerr_account(session: AsyncSession, person_id: int | None) -> tuple[int | None, str]:
    """The Seerr account of a person (the lowest) and a phrase for the history."""
    if person_id is None:
        return None, ""
    row = await get_person(session, person_id)
    if row is None:
        return None, ""
    ids = sorted(int(account.key) for account in row.accounts if account.kind is AccountKind.SEERR)
    return (ids[0] if ids else None), f" für {row.person.name}"


async def request_title(
    session: AsyncSession,
    services: Seerr,
    *,
    kind: TitleKind,
    tmdb_id: int,
    person_id: int | None,
    actor: str,
    who: str,
) -> Created:
    """Ask Seerr for the title (a series with all its seasons) and write the history.
    Commits. Raises ``RequestError``."""
    account, for_whom = await _seerr_account(session, person_id)
    try:
        async with services.seerr() as seerr:
            details = (
                await seerr.get_movie(tmdb_id)
                if kind is TitleKind.MOVIE
                else await seerr.get_series(tmdb_id)
            )
            label = _label(details)
            status = details.status()
            if status is MediaStatus.BLOCKLISTED:
                raise RequestError("blocklisted", f"{label} darf in Seerr nicht angefragt werden")
            if status is MediaStatus.AVAILABLE or (kind is TitleKind.MOVIE and status.in_library):
                return Created("available", details.title, details.year, None)
            if kind is TitleKind.MOVIE and status.requested:
                return Created("already_requested", details.title, details.year, None)
            try:
                created = await seerr.create_request(
                    NewRequest(kind=kind, tmdb_id=tmdb_id, user_id=account, approve=True)
                )
            except PortalRefusedError as exc:
                if exc.reason is RefusalReason.ALREADY_REQUESTED:
                    return Created("already_requested", details.title, details.year, None)
                if exc.reason is RefusalReason.NOTHING_TO_REQUEST:
                    return Created("nothing_to_request", details.title, details.year, None)
                raise RequestError("refused", f"Seerr hat die Anfrage abgelehnt: {exc}") from exc
            waiting: str | None = None
            if created.status is RequestStatus.PENDING:
                # The owner of the API key may not be allowed to approve in Seerr; the request
                # then waits there for a person.
                try:
                    created = await seerr.approve_request(created.id)
                except IntegrationError as exc:
                    waiting = str(exc)
    except LookupError as exc:  # no connection to Seerr
        raise RequestError("no_seerr", "Seerr ist nicht verbunden") from exc
    except RequestError:
        raise
    except IntegrationError as exc:
        logger.info("Request for %s %d not made: %s", kind.value, tmdb_id, exc)
        raise RequestError("unreachable", f"Seerr antwortet nicht: {exc}") from exc

    record(
        session,
        "action.request_created",
        f"{who} hat {label} aus einem Vorschlag der KI in Seerr angefragt{for_whom}",
        actor=actor,
        data={
            "request_id": created.id,
            "kind": kind.value,
            "tmdb_id": tmdb_id,
            "title": details.title,
            "year": details.year,
            "seerr_user_id": account,
            "person_id": person_id,
        },
    )
    await session.commit()
    return Created("requested", details.title, details.year, created.id, waiting)
