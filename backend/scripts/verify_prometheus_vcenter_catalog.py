#!/usr/bin/env python3
"""
Datacop aktif vCenter environment_name ile Prometheus datacop_configured_vcenter örneklerini karşılaştırır.

Kullanım (container içinden):
  docker exec fastapi-backend python scripts/verify_prometheus_vcenter_catalog.py

Çıkış kodu: 0 = eşleşme, 1 = uyumsuzluk veya hata.

Not: count(datacop_configured_vcenter) anlık sorguda boş dönebilir (staleness); bu script
/api/v1/query?query=datacop_configured_vcenter sonucunu kullanır.
"""
from __future__ import annotations

import os
import sys

import httpx

_backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _backend_root)

from app.core.database import SessionLocal
from app.models.vcenter import VCenter
from app.services.prometheus_vmware_config_service import prometheus_datacop_catalog_instant_query


def _db_active_names() -> list[str]:
    db = SessionLocal()
    try:
        rows = db.query(VCenter).filter(VCenter.is_active.is_(True)).all()
        names = {(vc.environment_name or "").strip() for vc in rows if (vc.environment_name or "").strip()}
        return sorted(names)
    finally:
        db.close()


def _prometheus_vcenter_names(prometheus_url: str) -> list[str]:
    with httpx.Client(timeout=20.0) as client:
        r = client.get(
            f"{prometheus_url.rstrip('/')}/api/v1/query",
            params={"query": prometheus_datacop_catalog_instant_query()},
        )
        r.raise_for_status()
        payload = r.json()
        if payload.get("status") != "success":
            raise RuntimeError(f"Prometheus query failed: {payload}")
        result = payload.get("data", {}).get("result", [])
        names: set[str] = set()
        for item in result:
            m = item.get("metric") or {}
            vn = m.get("vcenter_name")
            if vn:
                names.add(str(vn))
        return sorted(names)


def main() -> int:
    prometheus_url = os.environ.get("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
    try:
        db_names = _db_active_names()
        pr_names = _prometheus_vcenter_names(prometheus_url)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print(f"DB active names (environment_name): {db_names}")
    print(f"Prometheus datacop_configured_vcenter: {pr_names}")

    if db_names == pr_names:
        print("OK — lists match.")
        return 0

    only_db = sorted(set(db_names) - set(pr_names))
    only_pr = sorted(set(pr_names) - set(db_names))
    if only_db:
        print(f"Only in DB: {only_db}")
    if only_pr:
        print(f"Only in Prometheus: {only_pr}")
    print("FAIL — mismatch.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
