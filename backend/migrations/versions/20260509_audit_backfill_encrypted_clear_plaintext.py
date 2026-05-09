"""Backfill audit encrypted_* from legacy plaintext; clear plaintext at rest

Revision ID: 20260509_audit_backfill
Revises: 20260509_drop_scheduled_jobs
Create Date: 2026-05-09

Yeni yazımlar zaten şifreli alanlara gider; bu migration kalan legacy satırları
şifreler ve `details` / `ip_address` / `user_agent` düz metnini temizler.
Downgrade: düz metin geri yüklenmez (şifre çözümü gerekir).
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Optional

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))

revision = "20260509_audit_backfill"
down_revision = "20260509_drop_scheduled_jobs"
branch_labels = None
depends_on = None

_AUDIT_TABLES = ("admin_audit_logs", "customer_audit_logs", "audit_logs")


def _nonempty_blob(value: Any) -> bool:
    return bool(value is not None and str(value).strip())


def _encrypt_details_row(details: Any, encrypt_json) -> Optional[str]:
    if details in (None, {}):
        return None
    try:
        if isinstance(details, dict):
            blob = encrypt_json(details)
        elif isinstance(details, str):
            blob = encrypt_json(json.loads(details))
        else:
            return None
        return blob if _nonempty_blob(blob) else None
    except Exception:
        return None


def _upgrade_table(connection: sa.Connection, table: str) -> None:
    from app.core.security import encrypt_json, encrypt_secret

    result = connection.execute(
        text(
            f"""
            SELECT id, details, ip_address, user_agent,
                   encrypted_details, encrypted_ip_address, encrypted_user_agent
            FROM {table}
            WHERE details IS NOT NULL
               OR ip_address IS NOT NULL
               OR user_agent IS NOT NULL
            """
        )
    )
    rows = result.fetchall()

    for row in rows:
        log_id = row[0]
        plain_details, plain_ip, plain_ua = row[1], row[2], row[3]
        cur_ed, cur_eip, cur_eua = row[4], row[5], row[6]

        new_ed = _encrypt_details_row(plain_details, encrypt_json) if not _nonempty_blob(cur_ed) else None

        new_eip = None
        if not _nonempty_blob(cur_eip) and plain_ip:
            try:
                cand = encrypt_secret(str(plain_ip))
                new_eip = cand if _nonempty_blob(cand) else None
            except Exception:
                new_eip = None

        new_eua = None
        if not _nonempty_blob(cur_eua) and plain_ua:
            try:
                cand = encrypt_secret(str(plain_ua))
                new_eua = cand if _nonempty_blob(cand) else None
            except Exception:
                new_eua = None

        merged_ed_ok = _nonempty_blob(cur_ed) or _nonempty_blob(new_ed)
        merged_eip_ok = _nonempty_blob(cur_eip) or _nonempty_blob(new_eip)
        merged_eua_ok = _nonempty_blob(cur_eua) or _nonempty_blob(new_eua)

        clear_d = plain_details is not None and merged_ed_ok
        clear_ip = plain_ip is not None and merged_eip_ok
        clear_ua = plain_ua is not None and merged_eua_ok

        update_needed = (
            new_ed is not None
            or new_eip is not None
            or new_eua is not None
            or clear_d
            or clear_ip
            or clear_ua
        )
        if not update_needed:
            continue

        connection.execute(
            text(
                f"""
                UPDATE {table}
                SET encrypted_details = COALESCE(:new_ed, encrypted_details),
                    encrypted_ip_address = COALESCE(:new_eip, encrypted_ip_address),
                    encrypted_user_agent = COALESCE(:new_eua, encrypted_user_agent),
                    details = CASE WHEN :clear_d THEN NULL ELSE details END,
                    ip_address = CASE WHEN :clear_ip THEN NULL ELSE ip_address END,
                    user_agent = CASE WHEN :clear_ua THEN NULL ELSE user_agent END
                WHERE id = :id
                """
            ),
            {
                "new_ed": new_ed,
                "new_eip": new_eip,
                "new_eua": new_eua,
                "clear_d": clear_d,
                "clear_ip": clear_ip,
                "clear_ua": clear_ua,
                "id": log_id,
            },
        )


def _purge_plain_where_encrypted(connection: sa.Connection, table: str) -> None:
    connection.execute(
        text(
            f"""
            UPDATE {table}
            SET details = NULL
            WHERE encrypted_details IS NOT NULL AND encrypted_details <> ''
            """
        )
    )
    connection.execute(
        text(
            f"""
            UPDATE {table}
            SET ip_address = NULL
            WHERE encrypted_ip_address IS NOT NULL AND encrypted_ip_address <> ''
            """
        )
    )
    connection.execute(
        text(
            f"""
            UPDATE {table}
            SET user_agent = NULL
            WHERE encrypted_user_agent IS NOT NULL AND encrypted_user_agent <> ''
            """
        )
    )


def upgrade() -> None:
    connection = op.get_bind()
    inspector = inspect(connection)

    for table in _AUDIT_TABLES:
        if not inspector.has_table(table):
            continue
        _upgrade_table(connection, table)
        _purge_plain_where_encrypted(connection, table)


def downgrade() -> None:
    pass
