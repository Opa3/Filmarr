"""Which accounts seem to belong to the same person.

Three hints, strongest first:

- ``seerr_jellyfin``: Seerr names the Jellyfin account of its person (Seerr signs people in
  through Jellyfin and keeps the id).
- ``email``: a person of Seerr and a login from Keycloak have the same e-mail address.
- ``name``: a login and an account of Jellyfin have the same name (Jellyfin signed in through
  Keycloak, as with an SSO plugin).

Accounts that hang together through hints, or through a person they already belong to, form a
group. A group without a person and with at least two accounts is a suggestion for a new
person; a group with one person and accounts that belong to nobody is a suggestion to add them
to that person. A group that touches two people is left alone: that needs a human. Chat names
are never guessed.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from filmarr.db.models.people import AccountKind

from .accounts import AccountRef, KnownAccount


class Reason(StrEnum):
    SEERR_JELLYFIN = "seerr_jellyfin"
    EMAIL = "email"
    NAME = "name"


@dataclass(frozen=True)
class Suggestion:
    person_id: int | None
    """Add to this person; ``None``: a new one."""
    name: str
    """The name for a new person (Seerr's name first), or the person's name."""
    accounts: list[KnownAccount]
    """Only the accounts that belong to nobody yet."""
    reasons: list[Reason]


_ORDER = {AccountKind.SEERR: 0, AccountKind.JELLYFIN: 1, AccountKind.LOGIN: 2, AccountKind.CHAT: 3}


def suggest(
    accounts: Sequence[KnownAccount],
    owners: Mapping[AccountRef, int],
    person_names: Mapping[int, str],
) -> list[Suggestion]:
    """Suggestions from the known ``accounts``. ``owners`` says which person each assigned
    account belongs to, ``person_names`` names the people."""
    groups = _Groups()
    hints: list[tuple[AccountRef, AccountRef, Reason]] = []
    jellyfin = {
        account.key: account for account in accounts if account.kind is AccountKind.JELLYFIN
    }
    logins = [account for account in accounts if account.kind is AccountKind.LOGIN]
    for account in accounts:
        groups.add(account.ref)
        if account.kind is not AccountKind.SEERR:
            continue
        if account.jellyfin_id and account.jellyfin_id in jellyfin:
            hints.append((account.ref, jellyfin[account.jellyfin_id].ref, Reason.SEERR_JELLYFIN))
        email = _fold(account.email)
        for login in logins:
            if email and _fold(login.email) == email:
                hints.append((account.ref, login.ref, Reason.EMAIL))
    by_name = {_fold(account.label): account for account in jellyfin.values() if not account.gone}
    for login in logins:
        match = by_name.get(_fold(login.key))
        if match is not None:
            hints.append((login.ref, match.ref, Reason.NAME))
    for first, second, _ in hints:
        groups.join(first, second)
    by_person: dict[int, AccountRef] = {}
    for ref, person_id in owners.items():
        groups.add(ref)
        if person_id in by_person:
            groups.join(by_person[person_id], ref)
        else:
            by_person[person_id] = ref

    known = {account.ref: account for account in accounts}
    found: list[Suggestion] = []
    for members in groups.all():
        people = {owners[ref] for ref in members if ref in owners}
        free = sorted(
            (known[ref] for ref in members if ref not in owners and ref in known),
            key=lambda account: (_ORDER[account.kind], account.label.casefold()),
        )
        if not free or len(people) > 1:
            continue
        reasons = sorted(
            {reason for first, second, reason in hints if first in members or second in members},
            key=list(Reason).index,
        )
        if people:
            person_id = next(iter(people))
            found.append(Suggestion(person_id, person_names[person_id], free, reasons))
        elif len(free) >= 2:
            found.append(Suggestion(None, free[0].label, free, reasons))
    found.sort(key=lambda suggestion: (suggestion.person_id is None, suggestion.name.casefold()))
    return found


def _fold(value: str | None) -> str:
    return (value or "").strip().casefold()


class _Groups:
    """Union-find over account references."""

    def __init__(self) -> None:
        self._parent: dict[AccountRef, AccountRef] = {}

    def add(self, ref: AccountRef) -> None:
        self._parent.setdefault(ref, ref)

    def _root(self, ref: AccountRef) -> AccountRef:
        while self._parent[ref] != ref:
            self._parent[ref] = self._parent[self._parent[ref]]
            ref = self._parent[ref]
        return ref

    def join(self, first: AccountRef, second: AccountRef) -> None:
        self.add(first)
        self.add(second)
        self._parent[self._root(first)] = self._root(second)

    def all(self) -> list[set[AccountRef]]:
        grouped: dict[AccountRef, set[AccountRef]] = {}
        for ref in self._parent:
            grouped.setdefault(self._root(ref), set()).add(ref)
        return list(grouped.values())
