"""Add denormalized VM search/sort columns and supporting indexes.

Revision ID: 20260424_vm_denorm
Revises: 20260423_purge_grace
"""

from alembic import op
import sqlalchemy as sa


revision = "20260424_vm_denorm"
down_revision = "20260423_purge_grace"
branch_labels = None
depends_on = None


def _has_column(insp: sa.Inspector, table: str, col: str) -> bool:
    try:
        return any(c["name"] == col for c in insp.get_columns(table))
    except Exception:
        return False


def _has_index(insp: sa.Inspector, table: str, name: str) -> bool:
    try:
        return any(i.get("name") == name for i in insp.get_indexes(table))
    except Exception:
        return False


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "vms" not in insp.get_table_names():
        return

    if not _has_column(insp, "vms", "tags_search_text"):
        op.add_column("vms", sa.Column("tags_search_text", sa.Text(), nullable=True))
    if not _has_column(insp, "vms", "disk_total_gb_cached"):
        op.add_column("vms", sa.Column("disk_total_gb_cached", sa.Float(), nullable=True))
    if not _has_column(insp, "vms", "vm_tools_version_cached"):
        op.add_column("vms", sa.Column("vm_tools_version_cached", sa.String(length=512), nullable=True))

    # Backfill from JSON (PostgreSQL)
    try:
        op.execute(
            sa.text(
                """
                UPDATE vms SET disk_total_gb_cached = NULLIF(
                    regexp_replace(COALESCE(vm_metadata->>'disk_total_gb', ''), '[^0-9eE.+-]', '', 'g'),
                    ''
                )::double precision
                WHERE vm_metadata IS NOT NULL AND vm_metadata ? 'disk_total_gb'
                """
            )
        )
    except Exception:
        pass
    try:
        op.execute(
            sa.text(
                """
                UPDATE vms SET vm_tools_version_cached = LEFT(
                    NULLIF(trim(vm_metadata->>'vm_tools_version'), ''),
                    512
                )
                WHERE vm_metadata IS NOT NULL AND vm_metadata ? 'vm_tools_version'
                """
            )
        )
    except Exception:
        pass
    try:
        op.execute(
            sa.text(
                """
                UPDATE vms SET tags_search_text = sub.q
                FROM (
                    SELECT v.id AS vid,
                           NULLIF(trim(lower(string_agg(
                               COALESCE(e->>'value', e->>'tag_value', '') || ' ' ||
                               COALESCE(e->>'key', e->>'tag_name', ''),
                               ' '
                           ))), '') AS q
                    FROM vms v
                    LEFT JOIN LATERAL jsonb_array_elements(COALESCE(v.tags::jsonb, '[]'::jsonb)) AS e ON true
                    WHERE v.tags IS NOT NULL
                    GROUP BY v.id
                ) AS sub
                WHERE vms.id = sub.vid AND sub.q IS NOT NULL
                """
            )
        )
    except Exception:
        pass

    try:
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    except Exception:
        pass

    insp = sa.inspect(bind)
    if not _has_index(insp, "vms", "idx_vms_tags_search_trgm"):
        try:
            op.execute(
                sa.text(
                    "CREATE INDEX idx_vms_tags_search_trgm ON vms USING gin (tags_search_text gin_trgm_ops)"
                )
            )
        except Exception:
            pass
    if not _has_index(insp, "vms", "idx_vms_name_trgm"):
        try:
            op.execute(
                sa.text(
                    "CREATE INDEX idx_vms_name_trgm ON vms USING gin (lower(name) gin_trgm_ops)"
                )
            )
        except Exception:
            pass
    if not _has_index(insp, "vms", "idx_vms_os_version_trgm"):
        try:
            op.execute(
                sa.text(
                    "CREATE INDEX idx_vms_os_version_trgm ON vms USING gin (lower(COALESCE(os_version, '')) gin_trgm_ops)"
                )
            )
        except Exception:
            pass
    if not _has_index(insp, "vms", "idx_vms_disk_total_gb_cached"):
        try:
            op.create_index(
                "idx_vms_disk_total_gb_cached",
                "vms",
                ["disk_total_gb_cached"],
                unique=False,
            )
        except Exception:
            pass
    if not _has_index(insp, "vms", "idx_vms_vm_tools_version_cached"):
        try:
            op.create_index(
                "idx_vms_vm_tools_version_cached",
                "vms",
                ["vm_tools_version_cached"],
                unique=False,
            )
        except Exception:
            pass


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "vms" not in insp.get_table_names():
        return

    for idx in (
        "idx_vms_vm_tools_version_cached",
        "idx_vms_disk_total_gb_cached",
        "idx_vms_os_version_trgm",
        "idx_vms_name_trgm",
        "idx_vms_tags_search_trgm",
    ):
        if _has_index(insp, "vms", idx):
            try:
                op.drop_index(idx, table_name="vms")
            except Exception:
                pass
        insp = sa.inspect(bind)

    if _has_column(insp, "vms", "vm_tools_version_cached"):
        try:
            op.drop_column("vms", "vm_tools_version_cached")
        except Exception:
            pass
    if _has_column(insp, "vms", "disk_total_gb_cached"):
        try:
            op.drop_column("vms", "disk_total_gb_cached")
        except Exception:
            pass
    if _has_column(insp, "vms", "tags_search_text"):
        try:
            op.drop_column("vms", "tags_search_text")
        except Exception:
            pass
