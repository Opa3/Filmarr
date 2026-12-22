"""How much room a title takes in Jellyfin, for what Radarr and Sonarr do not have (FP-21.1).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("library_items") as batch:
        batch.add_column(sa.Column("size_bytes", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("season_sizes", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    with op.batch_alter_table("library_items") as batch:
        batch.drop_column("season_sizes")
        batch.drop_column("size_bytes")
