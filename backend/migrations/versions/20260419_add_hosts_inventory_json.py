"""add hosts_inventory json to vcenter_summaries

Revision ID: 20260419_hosts_inv
Revises: 20260418_drop_vuln
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260419_hosts_inv"
down_revision = "20260418_drop_vuln"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = [c["name"] for c in insp.get_columns("vcenter_summaries")] if "vcenter_summaries" in insp.get_table_names() else []
    if "hosts_inventory" not in cols:
        op.add_column(
            "vcenter_summaries",
            sa.Column("hosts_inventory", postgresql.JSON(astext_type=sa.Text()), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "vcenter_summaries" in insp.get_table_names():
        cols = [c["name"] for c in insp.get_columns("vcenter_summaries")]
        if "hosts_inventory" in cols:
            op.drop_column("vcenter_summaries", "hosts_inventory")
