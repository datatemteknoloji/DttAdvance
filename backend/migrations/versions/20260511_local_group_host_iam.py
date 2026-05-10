"""Local group host targets and host function permissions (IAM parity with AD groups).

Revision ID: 20260511_local_group_host_iam
Revises: 20260509_audit_backfill
Create Date: 2026-05-11

"""
from alembic import op
import sqlalchemy as sa


revision = "20260511_local_group_host_iam"
down_revision = "20260509_audit_backfill"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "local_group_host_targets",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("local_group_id", sa.Integer(), nullable=False),
        sa.Column("host_target_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["local_group_id"], ["local_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["host_target_id"], ["host_targets.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_local_group_host_targets_id",
        "local_group_host_targets",
        ["id"],
        unique=False,
    )
    op.create_index(
        "uq_local_group_host_target",
        "local_group_host_targets",
        ["local_group_id", "host_target_id"],
        unique=True,
    )

    op.create_table(
        "local_group_host_permissions",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("local_group_id", sa.Integer(), nullable=False),
        sa.Column("console_permission", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("power_permission", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("iso_permission", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("snapshot_permission", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["local_group_id"], ["local_groups.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_local_group_host_permissions_id",
        "local_group_host_permissions",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_local_group_host_permissions_local_group_id",
        "local_group_host_permissions",
        ["local_group_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_local_group_host_permissions_local_group_id",
        table_name="local_group_host_permissions",
    )
    op.drop_index("ix_local_group_host_permissions_id", table_name="local_group_host_permissions")
    op.drop_table("local_group_host_permissions")

    op.drop_index("uq_local_group_host_target", table_name="local_group_host_targets")
    op.drop_index("ix_local_group_host_targets_id", table_name="local_group_host_targets")
    op.drop_table("local_group_host_targets")
