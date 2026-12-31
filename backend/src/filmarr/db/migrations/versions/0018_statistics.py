"""Statistics: watch time and streamed data per playback, traffic and disks per day.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("playbacks") as table:
        table.add_column(sa.Column("sampled_at", sa.DateTime(), nullable=True))
        table.add_column(sa.Column("watched_seconds", sa.Integer(), nullable=True))
        table.add_column(sa.Column("sent_bytes", sa.BigInteger(), nullable=True))
        table.add_column(sa.Column("remote", sa.Boolean(), nullable=True))
        table.add_column(sa.Column("transcode_reasons", sa.JSON(), nullable=True))

    op.create_table(
        "traffic_days",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("client", sa.String(length=32), nullable=False),
        sa.Column("category", sa.String(length=255), nullable=False),
        sa.Column("indexer", sa.String(length=255), nullable=False),
        sa.Column("downloaded", sa.BigInteger(), nullable=False),
        sa.Column("uploaded", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_traffic_days"),
        sa.UniqueConstraint("day", "client", "category", "indexer", name="uq_traffic_days_day"),
    )
    op.create_index("ix_traffic_days_day", "traffic_days", ["day"])

    op.create_table(
        "traffic_marks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("client", sa.String(length=32), nullable=False),
        sa.Column("download_id", sa.String(length=255), nullable=False),
        sa.Column("indexer", sa.String(length=255), nullable=False),
        sa.Column("downloaded", sa.BigInteger(), nullable=False),
        sa.Column("uploaded", sa.BigInteger(), nullable=False),
        sa.Column("seen_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_traffic_marks"),
        sa.UniqueConstraint("client", "download_id", name="uq_traffic_marks_client"),
    )
    op.create_index("ix_traffic_marks_seen_at", "traffic_marks", ["seen_at"])

    op.create_table(
        "disk_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False),
        sa.Column("used_bytes", sa.BigInteger(), nullable=False),
        sa.Column("library_bytes", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("day", name="pk_disk_days"),
    )


def downgrade() -> None:
    op.drop_table("disk_days")
    op.drop_index("ix_traffic_marks_seen_at", table_name="traffic_marks")
    op.drop_table("traffic_marks")
    op.drop_index("ix_traffic_days_day", table_name="traffic_days")
    op.drop_table("traffic_days")
    with op.batch_alter_table("playbacks") as table:
        table.drop_column("transcode_reasons")
        table.drop_column("remote")
        table.drop_column("sent_bytes")
        table.drop_column("watched_seconds")
        table.drop_column("sampled_at")
