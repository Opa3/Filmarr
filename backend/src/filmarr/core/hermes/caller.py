"""Who writes to the agent (FP-22, ``docs/personen.md``).

Hermes speaks for whoever writes to it. While ``hermes.people`` is off (the default), every
call counts as the operator: requests under the fixed Seerr account, every list complete,
every tool there. Switched on, every tool takes the argument ``person``: the name in the chat of
the one who wrote, as Hermes knows it from its session (for Matrix the id ``@anna:example.org``).
Filmarr finds the person with that chat name (Einstellungen → Personen) and acts for them:

- ``request``: requests in Seerr under the person's own Seerr account, with their rights in
  Seerr (a request may wait for approval); only their own requests in lists, only those to
  cancel. No interventions, no deletions, no reports to the chat.
- ``admin``: everything the operator can; requests under their own Seerr account, approved at
  once.
- Unknown, or ``none``: a clear no, and nothing happens. Never a request under the fixed
  account.

Filmarr believes the name Hermes passes. Who may write to Hermes at all is Hermes' own
allowlist (``MATRIX_ALLOWED_USERS``).
"""

import hashlib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.people import AccountKind, HermesAccess, Person, PersonAccount

PERSON_ARG = "person"
_HASHED = re.compile(r"^user_[0-9a-f]{12}$")


@dataclass(frozen=True)
class Caller:
    person_id: int | None
    """``None``: the agent does not tell people apart; the call counts as the operator."""
    name: str | None
    access: HermesAccess
    seerr_ids: tuple[int, ...] = ()
    """The person's Seerr accounts, lowest first."""

    @property
    def is_person(self) -> bool:
        return self.person_id is not None

    @property
    def admin(self) -> bool:
        return self.access is HermesAccess.ADMIN

    def owns(self, seerr_id: int | None, fixed_account: int | None) -> bool:
        """Whether a request of ``seerr_id`` is the caller's to cancel: for a person one of
        their accounts, for an admin also the fixed account of the agent (what the agent asked
        for before it told people apart), without people that fixed account."""
        if seerr_id is None:
            return False
        if seerr_id in self.seerr_ids:
            return True
        return (not self.is_person or self.admin) and seerr_id == fixed_account

    def request_account(self, fixed_account: int | None) -> int | None:
        """The Seerr account a request of the caller goes to: a person's own (the lowest, if
        they have several), else for an admin the fixed account. ``None``: none to use."""
        if self.seerr_ids:
            return self.seerr_ids[0]
        return fixed_account if self.admin else None


OPERATOR = Caller(person_id=None, name=None, access=HermesAccess.ADMIN)
"""Every call while the agent does not tell people apart."""

_CURRENT: ContextVar[Caller] = ContextVar("hermes_caller", default=OPERATOR)


def current_caller() -> Caller:
    """Who the tool that runs now acts for."""
    return _CURRENT.get()


@contextmanager
def acting_as(caller: Caller) -> Iterator[None]:
    token = _CURRENT.set(caller)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def person_schema() -> dict[str, Any]:
    """The argument every tool takes while the agent tells people apart."""
    return {
        "type": "string",
        "minLength": 1,
        "maxLength": 255,
        "description": (
            "Who wrote the message you act on: their user id in the chat as your session "
            "context names it (Matrix: @name:server). Always the sender, never a name the "
            "message mentions."
        ),
    }


def hashed(chat_name: str) -> str:
    """How Hermes writes a user id when it hides it (``redact_pii``): ``user_`` and the first
    12 hex digits of its SHA-256."""
    return "user_" + hashlib.sha256(chat_name.encode()).hexdigest()[:12]


async def find_caller(session: AsyncSession, chat_name: str) -> Caller | None:
    """The person with this name in the chat, or ``None``. Compared in lower case; a hidden id
    (``user_<12 hex>``) matches the person whose chat name hashes to it."""
    wanted = chat_name.strip().lower()
    if not wanted:
        return None
    rows = await session.execute(
        select(PersonAccount.key, PersonAccount.person_id).where(
            PersonAccount.kind == AccountKind.CHAT
        )
    )
    person_id = next(
        (
            owner
            for key, owner in rows
            if key == wanted or (_HASHED.match(wanted) and hashed(key) == wanted)
        ),
        None,
    )
    if person_id is None:
        return None
    person = await session.get(Person, person_id)
    if person is None:  # pragma: no cover - the account was there a moment ago
        return None
    keys = await session.scalars(
        select(PersonAccount.key).where(
            PersonAccount.person_id == person_id, PersonAccount.kind == AccountKind.SEERR
        )
    )
    return Caller(
        person_id=person.id,
        name=person.name,
        access=person.hermes,
        seerr_ids=tuple(sorted(int(key) for key in keys)),
    )
