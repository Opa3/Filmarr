"""Converting big files with Tdarr: files, excluded titles and the current state.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "transcode_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("connection_id", sa.Integer(), nullable=False),
        sa.Column("title_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("service_id", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("label", sa.String(length=32), nullable=False),
        sa.Column("path", sa.String(length=1000), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.DateTime(), nullable=True),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=True),
        sa.Column("download_id", sa.String(length=255), nullable=True),
        sa.Column("seed_until", sa.DateTime(), nullable=True),
        sa.Column("tdarr_path", sa.String(length=1000), nullable=True),
        sa.Column("progress", sa.Float(), nullable=True),
        sa.Column("eta", sa.String(length=32), nullable=True),
        sa.Column("encoder", sa.String(length=32), nullable=True),
        sa.Column("queued_at", sa.DateTime(), nullable=True),
        sa.Column("replaced_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("new_path", sa.String(length=1000), nullable=True),
        sa.Column("size_after", sa.Integer(), nullable=True),
        sa.Column("before", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f("fk_transcode_items_connection_id_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["title_id"],
            ["titles.id"],
            name=op.f("fk_transcode_items_title_id_titles"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcode_items")),
        sa.UniqueConstraint(
            "connection_id", "file_id", name=op.f("uq_transcode_items_connection_id")
        ),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table("transcode_items", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_transcode_items_connection_id"), ["connection_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_transcode_items_title_id"), ["title_id"])
        batch_op.create_index(batch_op.f("ix_transcode_items_state"), ["state"])
    op.create_table(
        "transcode_exclusions",
        sa.Column("title_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["title_id"],
            ["titles.id"],
            name=op.f("fk_transcode_exclusions_title_id_titles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("title_id", name=op.f("pk_transcode_exclusions")),
    )
    op.create_table(
        "transcode_status",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("new_since", sa.DateTime(), nullable=True),
        sa.Column("discovered_at", sa.DateTime(), nullable=True),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
        sa.Column("waiting", sa.String(length=32), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcode_status")),
    )


def downgrade() -> None:
    op.drop_table("transcode_status")
    op.drop_table("transcode_exclusions")
    with op.batch_alter_table("transcode_items", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_transcode_items_state"))
        batch_op.drop_index(batch_op.f("ix_transcode_items_title_id"))
        batch_op.drop_index(batch_op.f("ix_transcode_items_connection_id"))
    op.drop_table("transcode_items")
