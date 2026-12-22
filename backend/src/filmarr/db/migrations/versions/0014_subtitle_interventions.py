"""Missing subtitles are one intervention for all titles, no longer one per title.

The old ones per title go without a trace: closing them one by one would write "resolved"
into the history for each, although nothing about them changed.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM problems WHERE kind = 'subtitles_missing' AND closed_at IS NULL")


def downgrade() -> None:
    pass  # the next detection run finds them again
