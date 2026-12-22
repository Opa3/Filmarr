"""The person behind an account: where Filmarr shows a requester or a viewer, it shows the
person's name instead of the account's, once the account belongs to a person."""

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.people import AccountKind, Person, PersonAccount


@dataclass(frozen=True)
class PeopleNames:
    seerr: dict[int, str] = field(default_factory=dict)
    """Name of the person by Seerr id."""
    jellyfin: dict[str, str] = field(default_factory=dict)
    """Name of the person by Jellyfin account id."""

    def requester(self, seerr_id: int | None, account_name: str | None) -> str | None:
        """Who asked: the person, else the name Seerr gave."""
        if seerr_id is not None and seerr_id in self.seerr:
            return self.seerr[seerr_id]
        return account_name


async def people_names(session: AsyncSession) -> PeopleNames:
    rows = await session.execute(
        select(PersonAccount.kind, PersonAccount.key, Person.name)
        .join(Person, Person.id == PersonAccount.person_id)
        .where(PersonAccount.kind.in_((AccountKind.SEERR, AccountKind.JELLYFIN)))
    )
    names = PeopleNames()
    for kind, key, name in rows:
        if kind is AccountKind.SEERR:
            names.seerr[int(key)] = name
        else:
            names.jellyfin[key] = name
    return names


async def seerr_ids_of(session: AsyncSession, person_name: str) -> list[int]:
    """The Seerr accounts of the people with this name, for a filter by requester."""
    keys = await session.scalars(
        select(PersonAccount.key)
        .join(Person, Person.id == PersonAccount.person_id)
        .where(PersonAccount.kind == AccountKind.SEERR, Person.name == person_name)
    )
    return [int(key) for key in keys]
