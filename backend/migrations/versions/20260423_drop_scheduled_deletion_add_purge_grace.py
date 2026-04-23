"""Drop scheduled_deletion_at; seed local_user_expire_purge_grace_days IAM setting.

Revision ID: 20260423_purge_grace
Revises: 20260422_sched_del
"""

from alembic import op
import sqlalchemy as sa


revision = "20260423_purge_grace"
down_revision = "20260422_sched_del"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    try:
        conn.execute(sa.text("DROP INDEX IF EXISTS ix_users_scheduled_deletion_at"))
    except Exception:
        pass
    try:
        op.drop_column("users", "scheduled_deletion_at")
    except Exception:
        pass

    conn.execute(
        sa.text(
            """
            INSERT INTO iam_settings (key, value, value_type, description)
            SELECT
                'local_user_expire_purge_grace_days',
                '7',
                'integer',
                'Days after access expiry before a locked local user is permanently deleted'
            WHERE NOT EXISTS (
                SELECT 1 FROM iam_settings WHERE key = 'local_user_expire_purge_grace_days'
            )
            """
        )
    )


def downgrade() -> None:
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
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "DELETE FROM iam_settings WHERE key = 'local_user_expire_purge_grace_days'"
        )
    )
