"""Cleanup: suggestions a person passed over (FP-21.1).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cleanup_dismissals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title_id", sa.Integer(), nullable=False),
        sa.Column("season_number", sa.Integer(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("episodes", sa.Integer(), nullable=True),
        sa.Column("watched", sa.Boolean(), nullable=False),
        sa.Column("last_watched_at", sa.DateTime(), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(), nullable=False),
        sa.Column("dismissed_by", sa.String(length=255), nullable=False),
        sa.ForeignKeyConstraint(
            ["title_id"],
            ["titles.id"],
            name=op.f("fk_cleanup_dismissals_title_id_titles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cleanup_dismissals")),
    )
    with op.batch_alter_table("cleanup_dismissals", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_cleanup_dismissals_title_id"), ["title_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("cleanup_dismissals", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_cleanup_dismissals_title_id"))
    op.drop_table("cleanup_dismissals")
