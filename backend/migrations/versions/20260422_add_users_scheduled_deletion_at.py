"""Add scheduled_deletion_at to users for planned account removal.

Revision ID: 20260422_sched_del
Revises: 20260421_local_user_exp
"""

from alembic import op
import sqlalchemy as sa


revision = "20260422_sched_del"
down_revision = "20260421_local_user_exp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("scheduled_deletion_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_users_scheduled_deletion_at",
        "users",
        ["scheduled_deletion_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_users_scheduled_deletion_at", table_name="users")
    op.drop_column("users", "scheduled_deletion_at")
