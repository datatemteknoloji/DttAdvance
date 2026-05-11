"""Local users: exclude inherited (group) host targets per user without changing groups.

Revision ID: 20260512_user_host_target_excl
Revises: 20260511_local_groups_role
Create Date: 2026-05-12
"""

from alembic import op
import sqlalchemy as sa


revision = "20260512_user_host_target_excl"
down_revision = "20260511_local_groups_role"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_host_target_exclusions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("host_target_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["host_target_id"], ["host_targets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "host_target_id", name="uq_user_host_target_exclusion_user_target"),
    )
    op.create_index(
        "ix_user_host_target_exclusions_user_id",
        "user_host_target_exclusions",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_user_host_target_exclusions_user_id", table_name="user_host_target_exclusions")
    op.drop_table("user_host_target_exclusions")
