"""drop scheduled_jobs (planned jobs / Jobs API removed)

Revision ID: 20260509_drop_scheduled_jobs
Revises: 20260509_drop_ansible
Create Date: 2026-05-09

"""
from alembic import op
import sqlalchemy as sa


revision = "20260509_drop_scheduled_jobs"
down_revision = "20260509_drop_ansible"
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
    if _table_exists(conn, "scheduled_jobs"):
        op.drop_table("scheduled_jobs")


def downgrade() -> None:
    # Feature removed; table is not recreated.
    pass
