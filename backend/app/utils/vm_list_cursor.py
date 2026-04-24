"""Opaque cursor for GET /vms keyset pagination (PostgreSQL)."""

from __future__ import annotations

import base64
import json
from typing import Any, Dict, Optional

CURSOR_VERSION = 1


def encode_vm_list_cursor(payload: Dict[str, Any]) -> str:
    body = json.dumps({"v": CURSOR_VERSION, **payload}, separators=(",", ":"), sort_keys=True)
    return base64.urlsafe_b64encode(body.encode("utf-8")).decode("ascii").rstrip("=")


def decode_vm_list_cursor(token: str) -> Dict[str, Any]:
    pad = "=" * (-len(token) % 4)
    raw = base64.urlsafe_b64decode((token + pad).encode("ascii"))
    data = json.loads(raw.decode("utf-8"))
    if data.get("v") != CURSOR_VERSION:
        raise ValueError("unsupported_cursor_version")
    return data


def validate_cursor_matches_request(
    cursor: Dict[str, Any],
    sort_field: str,
    sort_order: str,
    search_term: Optional[str],
    search_type: Optional[str],
    show_all: bool,
) -> None:
    if cursor.get("sf") != sort_field or cursor.get("so") != sort_order:
        raise ValueError("cursor_sort_mismatch")
    if cursor.get("st") != (search_type or "name_or_ip"):
        raise ValueError("cursor_search_type_mismatch")
    if cursor.get("sh") != bool(show_all):
        raise ValueError("cursor_show_all_mismatch")
    c_term = cursor.get("term")
    if (c_term or "") != (search_term or ""):
        raise ValueError("cursor_search_term_mismatch")


def cursor_from_last_row(
    *,
    sort_field: str,
    sort_order: str,
    search_term: Optional[str],
    search_type: Optional[str],
    show_all: bool,
    vm_id: int,
    sort_value: Any,
) -> str:
    return encode_vm_list_cursor(
        {
            "sf": sort_field,
            "so": sort_order,
            "st": search_type or "name_or_ip",
            "sh": bool(show_all),
            "term": search_term or "",
            "id": vm_id,
            "k": sort_value,
        }
    )
