"""vCenter environment_name trgm index; VM ip_search_text / ip_sort_key + indexes.

Revision ID: 20260425_ip_search
Revises: 20260424_vm_denorm
"""

from __future__ import annotations

import ipaddress

from alembic import op
import sqlalchemy as sa


revision = "20260425_ip_search"
down_revision = "20260424_vm_denorm"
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


def _exec_savepoint(conn, stmt: sa.TextClause) -> None:
    conn.execute(sa.text("SAVEPOINT alembic_ip_search_sp"))
    try:
        conn.execute(stmt)
        conn.execute(sa.text("RELEASE SAVEPOINT alembic_ip_search_sp"))
    except Exception:
        conn.execute(sa.text("ROLLBACK TO SAVEPOINT alembic_ip_search_sp"))


def _ip_sort_key(raw: str) -> str | None:
    raw_ip = (raw or "").strip()
    if not raw_ip:
        return None
    try:
        parsed = ipaddress.ip_address(raw_ip)
        return f"{parsed.version}:{int(parsed):039d}"
    except ValueError:
        return raw_ip.lower()


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    _exec_savepoint(bind, sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))

    if "vcenters" in insp.get_table_names():
        insp = sa.inspect(bind)
        if not _has_index(insp, "vcenters", "idx_vcenters_environment_name_trgm"):
            _exec_savepoint(
                bind,
                sa.text(
                    "CREATE INDEX IF NOT EXISTS idx_vcenters_environment_name_trgm "
                    "ON vcenters USING gin (lower(environment_name) gin_trgm_ops)"
                ),
            )
        if not _has_index(insp, "vcenters", "idx_vcenters_environment_name_lower"):
            _exec_savepoint(
                bind,
                sa.text(
                    "CREATE INDEX IF NOT EXISTS idx_vcenters_environment_name_lower "
                    "ON vcenters (lower(environment_name))"
                ),
            )

    if "vms" not in insp.get_table_names():
        return

    insp = sa.inspect(bind)
    if not _has_column(insp, "vms", "ip_search_text"):
        op.add_column("vms", sa.Column("ip_search_text", sa.Text(), nullable=True))
    if not _has_column(insp, "vms", "ip_sort_key"):
        op.add_column("vms", sa.Column("ip_sort_key", sa.Text(), nullable=True))

    conn = bind
    _exec_savepoint(
        conn,
        sa.text(
            """
            UPDATE vms
            SET ip_search_text = lower(trim(ip_address))
            WHERE ip_address IS NOT NULL AND trim(ip_address) <> ''
            """
        ),
    )

    rows = conn.execute(
        sa.text(
            "SELECT id, ip_address FROM vms WHERE ip_address IS NOT NULL AND trim(ip_address) <> ''"
        )
    ).fetchall()
    for row in rows:
        vid, ipa = row[0], row[1]
        sk = _ip_sort_key(str(ipa))
        conn.execute(
            sa.text("UPDATE vms SET ip_sort_key = :sk WHERE id = :id"),
            {"sk": sk, "id": vid},
        )

    insp = sa.inspect(bind)
    if not _has_index(insp, "vms", "idx_vms_ip_search_trgm"):
        _exec_savepoint(
            conn,
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_vms_ip_search_trgm "
                "ON vms USING gin (ip_search_text gin_trgm_ops) "
                "WHERE ip_search_text IS NOT NULL"
            ),
        )
    if not _has_index(insp, "vms", "idx_vms_ip_sort_key"):
        _exec_savepoint(
            conn,
            sa.text(
                "CREATE INDEX IF NOT EXISTS idx_vms_ip_sort_key ON vms (ip_sort_key) "
                "WHERE ip_sort_key IS NOT NULL AND ip_sort_key <> ''"
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "vms" in insp.get_table_names():
        for idx in ("idx_vms_ip_sort_key", "idx_vms_ip_search_trgm"):
            if _has_index(insp, "vms", idx):
                try:
                    op.drop_index(idx, table_name="vms")
                except Exception:
                    pass
            insp = sa.inspect(bind)
        if _has_column(insp, "vms", "ip_sort_key"):
            try:
                op.drop_column("vms", "ip_sort_key")
            except Exception:
                pass
        if _has_column(insp, "vms", "ip_search_text"):
            try:
                op.drop_column("vms", "ip_search_text")
            except Exception:
                pass

    if "vcenters" in insp.get_table_names():
        insp = sa.inspect(bind)
        for idx in (
            "idx_vcenters_environment_name_lower",
            "idx_vcenters_environment_name_trgm",
        ):
            if _has_index(insp, "vcenters", idx):
                try:
                    op.drop_index(idx, table_name="vcenters")
                except Exception:
                    pass
            insp = sa.inspect(bind)
