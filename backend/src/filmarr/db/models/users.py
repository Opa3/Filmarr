"""People who logged in to Filmarr."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, TimestampMixin
from filmarr.db.columns import UTCDateTime


class User(TimestampMixin, Base):
    """Someone who logged in. Recorded at every login, see ``core.users.record_login``.

    The row is for display and for later features that address a person (notifications). It
    grants nothing: who gets in, and as what, is worked out from the login on every request.
    """

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("login", name="uq_users_login"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(255))
    """Login name: the local admin's user name or the user name claim from Keycloak."""
    email: Mapped[str | None] = mapped_column(String(320))
    """From Keycloak."""
    display_name: Mapped[str | None] = mapped_column(String(255))
    """``name`` from Keycloak at the last login."""
    picture_url: Mapped[str | None] = mapped_column(String(1000))
    """``picture`` from Keycloak at the last login, only ``https://``."""
    role: Mapped[str] = mapped_column(String(16), default="admin")
    """Role at the last login, for display. ``core.roles.Role``."""
    method: Mapped[str] = mapped_column(String(16), default="local")
    """How the person logged in last, ``core.auth.AuthMethod``."""
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    seen_hints: Mapped[list[str] | None] = mapped_column(JSON)
    """Parts of the introduction the person has seen or put aside, ``core.users.Hint``
    (docs/einfuehrung.md). Kept at the account, so they do not come back in another browser."""

    def __repr__(self) -> str:
        return f"<User {self.id} {self.login}>"
