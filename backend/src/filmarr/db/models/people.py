"""People (FP-22): one person with their accounts in Seerr, Jellyfin and Filmarr, and the names
they write under to the chat agent.

Every service keeps its own accounts. A person ties them together, so that Filmarr can say "Anna"
where Seerr says "anna_s" and Jellyfin "Anna (iPad)", and so that the chat agent asks in Seerr
under the account of whoever writes. See ``docs/personen.md``.

An account belongs to at most one person. The rows keep the key of the account as the service
names it and the label it had when it was saved; the live name comes from the service.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, TimestampMixin
from filmarr.db.columns import StrEnumType


class AccountKind(StrEnum):
    """Where an account lives."""

    SEERR = "seerr"
    """A person of Seerr. Key: their id in Seerr, as a number in text."""
    JELLYFIN = "jellyfin"
    """An account of Jellyfin. Key: its id, 32 hex digits, lower case, no dashes."""
    LOGIN = "login"
    """A login of Filmarr (``users.login``): the local admin or a name from Keycloak."""
    CHAT = "chat"
    """How the chat agent names the person, for example the Matrix id ``@anna:example.org``.
    Kept in lower case."""


class HermesAccess(StrEnum):
    """What a person may do through the chat agent, while the agent tells people apart
    (``hermes.people``, docs/personen.md)."""

    NONE = "none"
    """Nothing: the agent gets a clear no."""
    REQUEST = "request"
    """Search, request in their own name, see and cancel their own requests."""
    ADMIN = "admin"
    """Everything the agent may do, interventions and deletions included (each still behind
    its switch)."""


class Person(TimestampMixin, Base):
    __tablename__ = "people"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    hermes: Mapped[HermesAccess] = mapped_column(
        StrEnumType(HermesAccess, 16), default=HermesAccess.NONE
    )

    def __repr__(self) -> str:
        return f"<Person {self.id} {self.name}>"


class PersonAccount(Base):
    """One account of a person."""

    __tablename__ = "person_accounts"
    __table_args__ = (UniqueConstraint("kind", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    kind: Mapped[AccountKind] = mapped_column(StrEnumType(AccountKind, 16))
    key: Mapped[str] = mapped_column(String(255))
    label: Mapped[str | None] = mapped_column(String(255))
    """The name of the account when it was saved, shown while the service does not list it."""
