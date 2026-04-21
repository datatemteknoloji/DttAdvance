"""Add local user expiration fields and local groups tables.

Revision ID: 20260421_local_user_exp
Revises: 20260420_vm_list_idx
Create Date: 2026-04-21 11:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = "20260421_local_user_exp"
down_revision = "20260420_vm_list_idx"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_unlimited_access", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "users",
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_users_access_expires_at", "users", ["access_expires_at"], unique=False)

    op.execute(
        "UPDATE users SET is_unlimited_access = true WHERE user_type IN ('LOCAL', 'ROOT')"
    )

    op.create_table(
        "local_groups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_local_groups_id", "local_groups", ["id"], unique=False)
    op.create_index("ix_local_groups_name", "local_groups", ["name"], unique=True)

    op.create_table(
        "local_group_members",
        sa.Column("local_group_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["local_group_id"], ["local_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("local_group_id", "user_id"),
    )


def downgrade() -> None:
    op.drop_table("local_group_members")
    op.drop_index("ix_local_groups_name", table_name="local_groups")
    op.drop_index("ix_local_groups_id", table_name="local_groups")
    op.drop_table("local_groups")
    op.drop_index("ix_users_access_expires_at", table_name="users")
    op.drop_column("users", "access_expires_at")
    op.drop_column("users", "is_unlimited_access")
