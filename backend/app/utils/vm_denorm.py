"""Denormalized VM fields for search/sort (tags text, disk, vm tools)."""
from __future__ import annotations

import ipaddress
from typing import Any, Dict, List, Optional, Tuple


def compute_vm_denormalized(
    tags: Any,
    vm_metadata: Any,
) -> Tuple[Optional[str], Optional[float], Optional[str]]:
    """
    Returns (tags_search_text, disk_total_gb_cached, vm_tools_version_cached).
    tags_search_text: lowercase tokens joined by space for ILIKE/trgm search.
    """
    parts: List[str] = []
    if isinstance(tags, list):
        for t in tags:
            if not isinstance(t, dict):
                continue
            k = (t.get("key") or t.get("tag_name") or "").strip()
            v = (t.get("value") or t.get("tag_value") or "").strip()
            if k:
                parts.append(k.lower())
            if v:
                parts.append(v.lower())
    tags_search_text = " ".join(parts) if parts else None

    disk: Optional[float] = None
    tools: Optional[str] = None
    if isinstance(vm_metadata, dict):
        raw = vm_metadata.get("disk_total_gb")
        if raw is not None:
            try:
                disk = float(raw)
            except (TypeError, ValueError):
                disk = None
        tv = vm_metadata.get("vm_tools_version")
        if tv is not None:
            s = str(tv).strip()
            if s:
                tools = s[:512]

    return tags_search_text, disk, tools


def compute_ip_denormalized(plain_ip: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Plaintext IP (or host string) from vCenter → indexed search + lexicographic sort key."""
    raw = (plain_ip or "").strip()
    if not raw:
        return None, None
    lower = raw.lower()
    try:
        parsed = ipaddress.ip_address(raw)
        sort_key = f"{parsed.version}:{int(parsed):039d}"
    except ValueError:
        sort_key = lower
    return lower, sort_key


def apply_denorm_to_vm_dict(row: Dict[str, Any]) -> None:
    """Mutates a bulk_insert_mappings row dict in place."""
    tags = row.get("tags")
    meta = row.get("vm_metadata")
    t, d, v = compute_vm_denormalized(tags, meta)
    row["tags_search_text"] = t
    row["disk_total_gb_cached"] = d
    row["vm_tools_version_cached"] = v
