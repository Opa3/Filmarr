"""People and their accounts: read, save, delete.

Saving replaces the accounts of a person with the ones given. An account belongs to at most one
person; giving it to a second one is refused (``AccountTakenError``), it has to be taken from
the first one before.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from filmarr.db.models.people import AccountKind, HermesAccess, Person, PersonAccount

from .accounts import AccountRef, KnownAccount, normalize_key

MAX_NAME = 255


class AccountTakenError(ValueError):
    """An account belongs to another person already."""

    def __init__(self, ref: AccountRef, person: Person) -> None:
        super().__init__(f"{ref.kind.value} account {ref.key} belongs to {person.name}")
        self.ref = ref
        self.person = person


@dataclass(frozen=True)
class PersonRow:
    """A person with their accounts."""

    person: Person
    accounts: list[PersonAccount]


async def list_people(session: AsyncSession) -> list[PersonRow]:
    """Everyone, by name."""
    people = (await session.scalars(select(Person).order_by(Person.name, Person.id))).all()
    accounts = (
        await session.scalars(
            select(PersonAccount).order_by(PersonAccount.kind, PersonAccount.label)
        )
    ).all()
    by_person: dict[int, list[PersonAccount]] = {}
    for account in accounts:
        by_person.setdefault(account.person_id, []).append(account)
    return [PersonRow(person, by_person.get(person.id, [])) for person in people]


async def get_person(session: AsyncSession, person_id: int) -> PersonRow | None:
    person = await session.get(Person, person_id)
    if person is None:
        return None
    accounts = (
        await session.scalars(
            select(PersonAccount)
            .where(PersonAccount.person_id == person_id)
            .order_by(PersonAccount.kind, PersonAccount.label)
        )
    ).all()
    return PersonRow(person, list(accounts))


async def owners(session: AsyncSession) -> dict[AccountRef, int]:
    """Which person each assigned account belongs to."""
    rows = await session.execute(
        select(PersonAccount.kind, PersonAccount.key, PersonAccount.person_id)
    )
    return {AccountRef(kind, key): person_id for kind, key, person_id in rows}


def clean_refs(refs: Sequence[AccountRef]) -> list[AccountRef]:
    """The references with their keys as stored, without doubles. Raises
    ``InvalidKeyError``."""
    found: list[AccountRef] = []
    for ref in refs:
        clean = AccountRef(ref.kind, normalize_key(ref.kind, ref.key))
        if clean not in found:
            found.append(clean)
    return found


async def save_person(
    session: AsyncSession,
    *,
    person: Person | None,
    name: str | None = None,
    hermes: HermesAccess | None = None,
    accounts: Sequence[AccountRef] | None = None,
    known: Mapping[AccountRef, KnownAccount] | None = None,
) -> PersonRow:
    """Create a person (``person=None``) or change one. Only what is given changes; ``accounts``
    replaces all accounts of the person. ``known`` gives the labels to store. Flushes, does not
    commit. Raises ``AccountTakenError`` and ``InvalidKeyError``."""
    refs = clean_refs(accounts) if accounts is not None else None
    if person is None:
        person = Person(name=(name or "").strip()[:MAX_NAME], hermes=hermes or HermesAccess.NONE)
        session.add(person)
        await session.flush()
    else:
        if name is not None:
            person.name = name.strip()[:MAX_NAME]
        if hermes is not None:
            person.hermes = hermes
    if refs is not None:
        await _replace_accounts(session, person, refs, known or {})
    await session.flush()
    row = await get_person(session, person.id)
    if row is None:  # pragma: no cover - flushed just now
        raise LookupError(person.id)
    return row


async def _replace_accounts(
    session: AsyncSession,
    person: Person,
    refs: Sequence[AccountRef],
    known: Mapping[AccountRef, KnownAccount],
) -> None:
    taken = await owners(session)
    for ref in refs:
        owner = taken.get(ref)
        if owner is not None and owner != person.id:
            other = await session.get(Person, owner)
            if other is not None:
                raise AccountTakenError(ref, other)
    existing = {
        AccountRef(row.kind, row.key): row
        for row in await session.scalars(
            select(PersonAccount).where(PersonAccount.person_id == person.id)
        )
    }
    for ref, row in existing.items():
        if ref not in refs:
            await session.delete(row)
    for ref in refs:
        account = known.get(ref)
        row = existing.get(ref) or PersonAccount(person_id=person.id, kind=ref.kind, key=ref.key)
        if ref not in existing:
            session.add(row)
        if account is not None:
            row.label = account.label[:MAX_NAME]
        elif ref.kind is AccountKind.CHAT:
            row.label = None


async def delete_person(session: AsyncSession, person_id: int) -> bool:
    """Remove a person and their accounts (only Filmarr's own rows: nothing in the services).
    ``False`` if there was none. Flushes, does not commit."""
    person = await session.get(Person, person_id)
    if person is None:
        return False
    await session.execute(delete(PersonAccount).where(PersonAccount.person_id == person_id))
    await session.delete(person)
    await session.flush()
    return True
