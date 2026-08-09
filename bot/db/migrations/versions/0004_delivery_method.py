"""add delivery_method to forward_tasks

Revision ID: 0004_delivery_method
Revises: 0003_attribution_and_activity
Create Date: 2026-08-05
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_delivery_method"
down_revision = "0003_attribution_and_activity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    delivery_method = sa.Enum("telethon", "bot_dm", name="delivery_method")
    delivery_method.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "forward_tasks",
        sa.Column("delivery_method", delivery_method, nullable=False, server_default="telethon"),
    )


def downgrade() -> None:
    op.drop_column("forward_tasks", "delivery_method")
    sa.Enum(name="delivery_method").drop(op.get_bind(), checkfirst=True)