"""People who logged in: one row per login name, refreshed at every login."""

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.core.auth.principal import Principal
from filmarr.db.models.users import User


async def record_login(
    session: AsyncSession,
    principal: Principal,
    *,
    now: datetime,
    email: str | None = None,
    display_name: str | None = None,
    picture_url: str | None = None,
) -> User:
    """Create or refresh the row of someone who just logged in. Flushes, does not commit.

    ``email``, ``display_name`` and ``picture_url`` come from Keycloak. A login without them
    (the local admin) keeps what an earlier login stored.
    """
    user = await find_user(session, principal.name)
    if user is None:
        user = User(login=principal.name)
        session.add(user)
    user.role = principal.role.value
    user.method = principal.method.value
    user.last_login_at = now
    if email:
        user.email = email
    if display_name:
        user.display_name = display_name
    if picture_url:
        user.picture_url = picture_url
    await session.flush()
    return user


async def find_user(session: AsyncSession, login: str) -> User | None:
    return await session.scalar(select(User).where(User.login == login))


class Hint(StrEnum):
    """A part of the introduction a person can have seen (docs/einfuehrung.md)."""

    SETUP = "setup"
    """The setup assistant: finished or put aside, it no longer opens by itself."""
    TOUR = "tour"
    """The tour through the pages: finished or skipped, it no longer offers itself."""


def seen_hints(user: User | None) -> list[Hint]:
    """What ``user`` has seen, in the order of ``Hint``. Unknown values (from a newer version)
    are left out."""
    stored = set(user.seen_hints or []) if user else set()
    return [hint for hint in Hint if hint.value in stored]


async def mark_seen(session: AsyncSession, user: User, hints: Iterable[Hint]) -> list[Hint]:
    """Add ``hints`` to what ``user`` has seen; nothing is ever taken away. Flushes, does not
    commit. Returns all that the person has seen now."""
    stored = list(user.seen_hints or [])
    added = [hint.value for hint in hints if hint.value not in stored]
    if added:
        # A new list, so that SQLAlchemy notices the change of the JSON column.
        user.seen_hints = stored + sorted(set(added), key=added.index)
        await session.flush()
    return seen_hints(user)
