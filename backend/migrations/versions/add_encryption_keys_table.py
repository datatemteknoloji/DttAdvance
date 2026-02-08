"""add_encryption_keys_table

Revision ID: add_encryption_keys_table
Revises: 1767569915011
Create Date: 2026-01-08 15:00:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "add_encryption_keys_table"
down_revision = "1767569915011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check if table already exists
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    if "encryption_keys" in inspector.get_table_names():
        # Table already exists, skip creation
        return
    
    # Create encryption_keys table
    op.create_table(
        "encryption_keys",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key_id", sa.String(length=255), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_deprecated", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deprecated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    
    # Create indexes
    op.create_index("ix_encryption_keys_id", "encryption_keys", ["id"], unique=False)
    op.create_index("ix_encryption_keys_key_id", "encryption_keys", ["key_id"], unique=True)
    op.create_index("idx_encryption_keys_active", "encryption_keys", ["is_active", "is_deprecated"], unique=False)


def downgrade() -> None:
    # Drop indexes
    op.drop_index("idx_encryption_keys_active", table_name="encryption_keys")
    op.drop_index("ix_encryption_keys_key_id", table_name="encryption_keys")
    op.drop_index("ix_encryption_keys_id", table_name="encryption_keys")
    
    # Drop table
    op.drop_table("encryption_keys")

