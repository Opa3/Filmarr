"""Whether Radarr searches a film yet, and since when.

A film in the cinemas that Radarr waits for showed as wanted and, after a day, as not found.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("title_instances") as batch:
        batch.add_column(sa.Column("available", sa.Boolean(), nullable=True))
        batch.add_column(sa.Column("available_since", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("title_instances") as batch:
        batch.drop_column("available_since")
        batch.drop_column("available")
