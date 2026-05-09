"""drop ansible_scripts and ansible_executions (Ansible execution removed)

Revision ID: 20260509_drop_ansible
Revises: 20260425_ip_search
Create Date: 2026-05-09

"""
from alembic import op
import sqlalchemy as sa


revision = "20260509_drop_ansible"
down_revision = "20260425_ip_search"
branch_labels = None
depends_on = None


def _table_exists(conn: sa.Connection, name: str) -> bool:
    return bool(
        conn.execute(
            sa.text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = :t
                )
                """
            ),
            {"t": name},
        ).scalar()
    )


def upgrade() -> None:
    conn = op.get_bind()
    # Child table first (FK to ansible_scripts)
    if _table_exists(conn, "ansible_executions"):
        op.drop_table("ansible_executions")
    if _table_exists(conn, "ansible_scripts"):
        op.drop_table("ansible_scripts")


def downgrade() -> None:
    # Feature removed; tables are not recreated.
    pass
