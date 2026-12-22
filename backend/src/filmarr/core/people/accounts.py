"""The accounts a person can have, as Filmarr knows them.

Seerr's people come live from Seerr (Filmarr keeps no table of them), the accounts of Jellyfin
from ``media_accounts`` (FP-25) and the logins from ``users``. Chat names exist only where a
person was given one by hand.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.people import AccountKind
from filmarr.db.models.playback import MediaAccount
from filmarr.db.models.users import User
from filmarr.integrations.portal.base import PortalUser, RequestPortal

MAX_SEERR_PEOPLE = 500
"""Seerr lists its people a hundred at a time; a household has far fewer."""

_JELLYFIN_ID = re.compile(r"^[0-9a-f]{32}$")
_CHAT_NAME = re.compile(r"^\S{1,255}$")


class InvalidKeyError(ValueError):
    """The key does not look like an account of its kind."""


@dataclass(frozen=True, slots=True)
class AccountRef:
    kind: AccountKind
    key: str


@dataclass(frozen=True)
class KnownAccount:
    """An account as its service lists it now."""

    kind: AccountKind
    key: str
    label: str
    admin: bool = False
    gone: bool = False
    """Jellyfin no longer lists the account."""
    method: str | None = None
    """Logins: ``local`` or ``oidc``."""
    jellyfin_username: str | None = None
    """Seerr: the name of the Jellyfin account Seerr knows the person by."""
    jellyfin_id: str | None = field(default=None, repr=False)
    """Seerr: the id of that Jellyfin account. For suggestions only."""
    email: str | None = field(default=None, repr=False)
    """Seerr and logins. For suggestions only: never sent out."""

    @property
    def ref(self) -> AccountRef:
        return AccountRef(self.kind, self.key)


def normalize_key(kind: AccountKind, key: str) -> str:
    """The key as Filmarr stores it. Raises ``InvalidKeyError``."""
    value = key.strip()
    if kind is AccountKind.SEERR:
        if not value.isdigit() or int(value) < 1:
            raise InvalidKeyError("a Seerr account is a number from 1")
        return str(int(value))
    if kind is AccountKind.JELLYFIN:
        value = value.lower().replace("-", "")
        if not _JELLYFIN_ID.match(value):
            raise InvalidKeyError("a Jellyfin account is 32 hex digits")
        return value
    if kind is AccountKind.CHAT:
        if not _CHAT_NAME.match(value):
            raise InvalidKeyError("a name in the chat has no spaces")
        return value.lower()
    if not value or len(value) > 255:
        raise InvalidKeyError("a login is a name")
    return value


async def seerr_people(seerr: RequestPortal) -> list[PortalUser]:
    """Seerr's people, up to ``MAX_SEERR_PEOPLE``."""
    found: list[PortalUser] = []
    while len(found) < MAX_SEERR_PEOPLE:
        page = await seerr.list_users(take=100, skip=len(found))
        found += page.items
        if not page.has_more or not page.items:
            break
    return found[:MAX_SEERR_PEOPLE]


def seerr_accounts(users: Iterable[PortalUser]) -> list[KnownAccount]:
    return [
        KnownAccount(
            kind=AccountKind.SEERR,
            key=str(user.id),
            label=user.display_name,
            admin=user.is_admin,
            jellyfin_username=user.jellyfin_username,
            jellyfin_id=_jellyfin(user.jellyfin_user_id),
            email=user.email,
        )
        for user in users
    ]


async def stored_accounts(session: AsyncSession) -> list[KnownAccount]:
    """The accounts of Jellyfin and the logins, from Filmarr's own tables."""
    found: list[KnownAccount] = []
    seen: set[str] = set()
    media = await session.scalars(
        select(MediaAccount).order_by(MediaAccount.gone_at.is_not(None), MediaAccount.name)
    )
    for account in media:
        # One Jellyfin, one account per id; should two connections have existed, the first
        # (the one Jellyfin still lists) wins.
        key = _jellyfin(account.user_id)
        if key is None or key in seen:
            continue
        seen.add(key)
        found.append(
            KnownAccount(
                kind=AccountKind.JELLYFIN,
                key=key,
                label=account.name,
                admin=account.is_admin,
                gone=account.gone_at is not None,
            )
        )
    for user in await session.scalars(select(User).order_by(User.login)):
        found.append(
            KnownAccount(
                kind=AccountKind.LOGIN,
                key=user.login,
                label=user.display_name or user.login,
                admin=user.role == "admin",
                method=user.method,
                email=user.email,
            )
        )
    return found


def by_ref(accounts: Sequence[KnownAccount]) -> dict[AccountRef, KnownAccount]:
    return {account.ref: account for account in accounts}


def _jellyfin(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return normalize_key(AccountKind.JELLYFIN, value)
    except InvalidKeyError:
        return None
