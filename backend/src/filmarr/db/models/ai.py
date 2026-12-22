"""Log of every call to a language model (FP-23)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from filmarr.db.base import Base, utcnow
from filmarr.db.columns import UTCDateTime


class AiCall(Base):
    """One question to the language model and its answer, with tokens and estimated cost.

    Written for every call, also failed and refused ones, so the limits count what was really
    used. Prompt and answer are stored so a suggestion can be traced back. They hold titles,
    release names and a watch history, never credentials (masked again before saving).
    """

    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    feature: Mapped[str] = mapped_column(String(64))
    """What asked: ``suggestions``, ``ask``, ``advice``, ..."""
    actor: Mapped[str] = mapped_column(String(255), default="system")
    """``user:<login>``, ``hermes`` or ``system``."""
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16))
    """``ok``, ``invalid`` (answer not in the asked format), ``refused``, ``truncated``,
    ``error`` (the call failed) or ``limit`` (not sent: a limit was reached)."""
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    """Estimated from the price list in ``core/ai/pricing.py``. ``None``: price unknown."""
    duration_ms: Mapped[int] = mapped_column(default=0)
    prompt: Mapped[str] = mapped_column(Text, default="")
    response: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text)

    title_id: Mapped[int | None] = mapped_column(
        ForeignKey("titles.id", ondelete="SET NULL"), index=True
    )
    """The film or series the call was about, if it was about one."""
    problem_id: Mapped[int | None] = mapped_column(
        ForeignKey("problems.id", ondelete="SET NULL"), index=True
    )
    """The intervention the call advised on, if it did."""

    def __repr__(self) -> str:
        return f"<AiCall {self.id} {self.feature} {self.status}>"
