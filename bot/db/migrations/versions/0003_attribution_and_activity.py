"""add attribution fields and activity_logs table

Revision ID: 0003_attribution_and_activity
Revises: 0002_blocked_chats
Create Date: 2026-08-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_attribution_and_activity"
down_revision = "0002_blocked_chats"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("forward_tasks", sa.Column("source_title", sa.String(255), nullable=True))
    op.add_column("forward_tasks", sa.Column("hashtag", sa.String(64), nullable=True))

    op.create_table(
        "activity_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_activity_logs_user_id", "activity_logs", ["user_id"])
    op.create_index("ix_activity_logs_created_at", "activity_logs", ["created_at"])


def downgrade() -> None:
    op.drop_table("activity_logs")
    op.drop_column("forward_tasks", "hashtag")
    op.drop_column("forward_tasks", "source_title")