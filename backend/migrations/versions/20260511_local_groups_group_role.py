"""Add group_role to local_groups (IAM parity with AD group roles).

Revision ID: 20260511_local_groups_role
Revises: 20260511_local_group_host_iam
Create Date: 2026-05-11
"""

from alembic import op
import sqlalchemy as sa


revision = "20260511_local_groups_role"
down_revision = "20260511_local_group_host_iam"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "local_groups",
        sa.Column(
            "group_role",
            sa.String(length=20),
            nullable=False,
            server_default="none",
        ),
    )


def downgrade() -> None:
    op.drop_column("local_groups", "group_role")
