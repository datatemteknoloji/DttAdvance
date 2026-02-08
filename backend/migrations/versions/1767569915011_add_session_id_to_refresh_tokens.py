"""add_session_id_to_refresh_tokens

Revision ID: 1767569915011
Revises: 7fc95bc55d87
Create Date: 2026-01-05 02:38:35

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "1767569915011"
down_revision = "7fc95bc55d87"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check existing columns
    from sqlalchemy import inspect
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    
    # Add column only if table exists and column doesn't exist
    if "refresh_tokens" in tables:
        columns = [col["name"] for col in inspector.get_columns("refresh_tokens")]
        if "session_id" not in columns:
            op.add_column("refresh_tokens", sa.Column("session_id", sa.String(length=64), nullable=True))
            # Add index on session_id only if column was created
            op.create_index("ix_refresh_token_session_id", "refresh_tokens", ["session_id"], unique=False)
        else:
            # Column exists, check if index exists
            indexes = [idx["name"] for idx in inspector.get_indexes("refresh_tokens")]
            if "ix_refresh_token_session_id" not in indexes:
                op.create_index("ix_refresh_token_session_id", "refresh_tokens", ["session_id"], unique=False)


def downgrade() -> None:
    # Drop index
    op.drop_index("ix_refresh_token_session_id", table_name="refresh_tokens")
    # Drop column
    op.drop_column("refresh_tokens", "session_id")
