"""add host target tables for IAM tag-based access

Revision ID: 009_add_host_target_tables
Revises: 008_add_ad_groups_tables
Create Date: 2025-12-01
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()

    # Eğer host_targets tablosu zaten varsa, migration'ı tekrar çalıştırma
    result = connection.execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = 'host_targets'
            );
            """
        )
    )
    if result.scalar():
        # Tablolar zaten oluşturulmuş; bu migration'ı idempotent hale getiriyoruz
        return

    # host_targets table
    op.create_table(
        "host_targets",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(op.f("ix_host_targets_id"), "host_targets", ["id"], unique=False)
    op.create_index(op.f("ix_host_targets_name"), "host_targets", ["name"], unique=True)

    # ad_user_host_targets table
    op.create_table(
        "ad_user_host_targets",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("ad_user_id", sa.Integer(), nullable=False),
        sa.Column("host_target_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["ad_user_id"], ["ad_users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["host_target_id"], ["host_targets.id"], ondelete="CASCADE"),
    )
    op.create_index(op.f("ix_ad_user_host_targets_id"), "ad_user_host_targets", ["id"], unique=False)
    op.create_index(
        "uq_ad_user_host_target",
        "ad_user_host_targets",
        ["ad_user_id", "host_target_id"],
        unique=True,
    )

    # ad_group_host_targets table
    op.create_table(
        "ad_group_host_targets",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("ad_group_id", sa.Integer(), nullable=False),
        sa.Column("host_target_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.ForeignKeyConstraint(["ad_group_id"], ["ad_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["host_target_id"], ["host_targets.id"], ondelete="CASCADE"),
    )
    op.create_index(op.f("ix_ad_group_host_targets_id"), "ad_group_host_targets", ["id"], unique=False)
    op.create_index(
        "uq_ad_group_host_target",
        "ad_group_host_targets",
        ["ad_group_id", "host_target_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_ad_group_host_target", table_name="ad_group_host_targets")
    op.drop_index(op.f("ix_ad_group_host_targets_id"), table_name="ad_group_host_targets")
    op.drop_table("ad_group_host_targets")

    op.drop_index("uq_ad_user_host_target", table_name="ad_user_host_targets")
    op.drop_index(op.f("ix_ad_user_host_targets_id"), table_name="ad_user_host_targets")
    op.drop_table("ad_user_host_targets")

    op.drop_index(op.f("ix_host_targets_name"), table_name="host_targets")
    op.drop_index(op.f("ix_host_targets_id"), table_name="host_targets")
    op.drop_table("host_targets")


