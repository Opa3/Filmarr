"""The account of the person who is logged in: what they have seen of the introduction.

See ``docs/einfuehrung.md``. Kept at the account (table ``users``), not in the browser, so that
the setup assistant and the tour do not come back on another device.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.api.deps import CurrentUserDep, SessionDep
from filmarr.core.auth import AuthMethod, Principal
from filmarr.core.users import Hint, find_user, mark_seen, seen_hints
from filmarr.db.models.users import User

router = APIRouter(prefix="/account", tags=["account"])


class AccountView(BaseModel):
    name: str
    seen: list[Hint]
    """Parts of the introduction the person has seen, see ``core.users.Hint``."""
    stored: bool
    """``False``: a login without a row in ``users`` (the API key). Nothing is kept for it."""


class SeenUpdate(BaseModel):
    hints: list[Hint] = Field(min_length=1, max_length=20)


_NO_ACCOUNT: dict[int | str, dict[str, Any]] = {
    409: {"description": "The login has no account (the API key): nothing can be kept."}
}


async def _row(session: AsyncSession, user: Principal) -> User | None:
    # The API key is nobody's account, even if a person happens to log in as "api".
    return None if user.method is AuthMethod.API_KEY else await find_user(session, user.name)


@router.get("")
async def get_account(user: CurrentUserDep, session: SessionDep) -> AccountView:
    row = await _row(session, user)
    return AccountView(name=user.name, seen=seen_hints(row), stored=row is not None)


@router.post("/seen", responses=_NO_ACCOUNT)
async def add_seen(body: SeenUpdate, user: CurrentUserDep, session: SessionDep) -> AccountView:
    """Remember that the person has seen these parts. Adds only, never takes one away."""
    row = await _row(session, user)
    if row is None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "no_account"})
    seen = await mark_seen(session, row, body.hints)
    await session.commit()
    return AccountView(name=user.name, seen=seen, stored=True)
