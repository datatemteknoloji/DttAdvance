"""add vm list performance indexes

Revision ID: 20260420_vm_list_idx
Revises: 20260419_hosts_inv
"""
from alembic import op
import sqlalchemy as sa

revision = "20260420_vm_list_idx"
down_revision = "20260419_hosts_inv"
branch_labels = None
depends_on = None


def _has_index(insp: sa.Inspector, table_name: str, index_name: str) -> bool:
    try:
        return any(idx.get("name") == index_name for idx in insp.get_indexes(table_name))
    except Exception:
        return False


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "vms" not in insp.get_table_names():
        return

    if not _has_index(insp, "vms", "idx_vm_vcenter_power_state"):
        op.create_index(
            "idx_vm_vcenter_power_state",
            "vms",
            ["vcenter_id", "power_state"],
            unique=False,
        )

    if not _has_index(insp, "vms", "idx_vm_vcenter_name"):
        op.create_index(
            "idx_vm_vcenter_name",
            "vms",
            ["vcenter_id", "name"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "vms" not in insp.get_table_names():
        return

    if _has_index(insp, "vms", "idx_vm_vcenter_name"):
        op.drop_index("idx_vm_vcenter_name", table_name="vms")
    if _has_index(insp, "vms", "idx_vm_vcenter_power_state"):
        op.drop_index("idx_vm_vcenter_power_state", table_name="vms")
