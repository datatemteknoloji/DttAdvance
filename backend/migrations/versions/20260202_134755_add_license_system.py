"""add_license_system

Revision ID: 20260202_134755
Revises: deafaf6cfb30
Create Date: 2026-02-02 13:47:55

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = '20260202_134755'
down_revision = 'deafaf6cfb30'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Check if table already exists
    conn = op.get_bind()
    inspector = inspect(conn)
    if "licenses" in inspector.get_table_names():
        # Table already exists, skip creation
        return
    
    # Create licenses table
    op.create_table(
        'licenses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('license_key_hash', sa.String(length=64), nullable=False),
        sa.Column('license_data', sa.Text(), nullable=False),
        sa.Column('customer_name', sa.Text(), nullable=False),
        sa.Column('license_type', sa.String(length=50), nullable=False),
        sa.Column('subscription_period', sa.String(length=50), nullable=False),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_validated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create indexes
    op.create_index('ix_licenses_id', 'licenses', ['id'], unique=False)
    op.create_index('ix_licenses_license_key_hash', 'licenses', ['license_key_hash'], unique=True)
    op.create_index('idx_licenses_active', 'licenses', ['is_active'], unique=False)


def downgrade() -> None:
    # Drop indexes
    op.drop_index('idx_licenses_active', table_name='licenses')
    op.drop_index('ix_licenses_license_key_hash', table_name='licenses')
    op.drop_index('ix_licenses_id', table_name='licenses')
    
    # Drop table
    op.drop_table('licenses')

