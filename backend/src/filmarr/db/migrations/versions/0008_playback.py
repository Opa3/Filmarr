"""Playbacks: who watched what and when, the accounts of Jellyfin, and what they last played
(FP-25).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("connection_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("is_admin", sa.Boolean(), nullable=False),
        sa.Column("is_disabled", sa.Boolean(), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("synced_at", sa.DateTime(), nullable=False),
        sa.Column("gone_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f("fk_media_accounts_connection_id_connections"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_accounts")),
        sa.UniqueConstraint(
            "connection_id", "user_id", name=op.f("uq_media_accounts_connection_id")
        ),
    )
    with op.batch_alter_table("media_accounts", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_media_accounts_connection_id"), ["connection_id"], unique=False
        )

    op.create_table(
        "playbacks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("connection_id", sa.Integer(), nullable=False),
        sa.Column("title_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("user_name", sa.String(length=255), nullable=True),
        sa.Column("item_id", sa.String(length=64), nullable=False),
        sa.Column("item_kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("series_item_id", sa.String(length=64), nullable=True),
        sa.Column("series_name", sa.String(length=500), nullable=True),
        sa.Column("season_number", sa.Integer(), nullable=True),
        sa.Column("episode_number", sa.Integer(), nullable=True),
        sa.Column("episode_number_end", sa.Integer(), nullable=True),
        sa.Column("device", sa.String(length=255), nullable=True),
        sa.Column("client", sa.String(length=255), nullable=True),
        sa.Column("method", sa.String(length=16), nullable=True),
        sa.Column("session_id", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("start_known", sa.Boolean(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("end", sa.String(length=32), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("position_seconds", sa.Integer(), nullable=True),
        sa.Column("runtime_seconds", sa.Integer(), nullable=True),
        sa.Column("progress", sa.Float(), nullable=True),
        sa.Column("completed", sa.Boolean(), nullable=True),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f("fk_playbacks_connection_id_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["title_id"],
            ["titles.id"],
            name=op.f("fk_playbacks_title_id_titles"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_playbacks")),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table("playbacks", schema=None) as batch_op:
        batch_op.create_index(
            "ix_playbacks_account_item", ["connection_id", "user_id", "item_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_playbacks_connection_id"), ["connection_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_playbacks_ended_at"), ["ended_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_playbacks_started_at"), ["started_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_playbacks_title_id"), ["title_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_playbacks_user_id"), ["user_id"], unique=False)

    op.create_table(
        "watch_states",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("connection_id", sa.Integer(), nullable=False),
        sa.Column("title_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("item_id", sa.String(length=64), nullable=False),
        sa.Column("item_kind", sa.String(length=16), nullable=False),
        sa.Column("series_item_id", sa.String(length=64), nullable=True),
        sa.Column("season_number", sa.Integer(), nullable=True),
        sa.Column("episode_number", sa.Integer(), nullable=True),
        sa.Column("played", sa.Boolean(), nullable=False),
        sa.Column("play_count", sa.Integer(), nullable=False),
        sa.Column("last_played_at", sa.DateTime(), nullable=True),
        sa.Column("position_seconds", sa.Integer(), nullable=True),
        sa.Column("synced_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f("fk_watch_states_connection_id_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["title_id"],
            ["titles.id"],
            name=op.f("fk_watch_states_title_id_titles"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_watch_states")),
        sa.UniqueConstraint(
            "connection_id", "user_id", "item_id", name=op.f("uq_watch_states_connection_id")
        ),
    )
    with op.batch_alter_table("watch_states", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_watch_states_connection_id"), ["connection_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_watch_states_last_played_at"), ["last_played_at"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_watch_states_title_id"), ["title_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("watch_states", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_watch_states_title_id"))
        batch_op.drop_index(batch_op.f("ix_watch_states_last_played_at"))
        batch_op.drop_index(batch_op.f("ix_watch_states_connection_id"))

    op.drop_table("watch_states")
    with op.batch_alter_table("playbacks", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_playbacks_user_id"))
        batch_op.drop_index(batch_op.f("ix_playbacks_title_id"))
        batch_op.drop_index(batch_op.f("ix_playbacks_started_at"))
        batch_op.drop_index(batch_op.f("ix_playbacks_ended_at"))
        batch_op.drop_index(batch_op.f("ix_playbacks_connection_id"))
        batch_op.drop_index("ix_playbacks_account_item")

    op.drop_table("playbacks")
    with op.batch_alter_table("media_accounts", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_media_accounts_connection_id"))

    op.drop_table("media_accounts")
