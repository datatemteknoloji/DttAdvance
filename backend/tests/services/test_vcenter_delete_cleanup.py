"""vCenter silme akışı: bağlantı/session temizliği, VM cache, stale döngü koruması."""
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.api.v1.vcenter import routes as vc_routes
from app.services import cache_service
from app.services import vcenter_connection_pool as pool_mod
from app.services import vcenter_session_manager as sess_mod
from app.services.vcenter_service import VCenterService


class _Q:
    def __init__(self, row):
        self._row = row

    def filter(self, *a, **k):
        return self

    def first(self):
        return self._row


class _FakeDB:
    def __init__(self, existing_ids):
        self.existing = set(existing_ids)
        self._last = None

    def query(self, col):
        return self

    def filter(self, expr):
        # SQLAlchemy ifadesinden id değerini al
        self._last = expr.right.value
        return self

    def first(self):
        return (self._last,) if self._last in self.existing else None

    def rollback(self):
        pass


def test_vcenter_still_exists_true_and_false():
    svc = VCenterService.__new__(VCenterService)
    svc.db = _FakeDB({1})
    assert svc._vcenter_still_exists(1) is True
    assert svc._vcenter_still_exists(3) is False


def test_vcenter_still_exists_fail_open_on_db_error():
    svc = VCenterService.__new__(VCenterService)
    db = MagicMock()
    db.query.side_effect = RuntimeError("db down")
    svc.db = db
    assert svc._vcenter_still_exists(1) is True  # eski davranış korunur


def test_connection_status_loop_skips_deleted_vcenter(monkeypatch):
    svc = VCenterService.__new__(VCenterService)
    svc.db = _FakeDB({1})
    svc._active_vcenters_cache = None
    vcs = [SimpleNamespace(id=1, environment_name="a", hostname="h1"),
           SimpleNamespace(id=3, environment_name="t", hostname="h3")]
    monkeypatch.setattr(svc, "get_all_vcenters", lambda include_inactive=False: vcs)
    touched = []

    def fake_adapter(vc, use_cache=True):
        touched.append(vc.id)
        a = MagicMock()
        a.service_instance = object()
        a.get_connection_status.return_value = {"connected": True}
        return a

    monkeypatch.setattr(svc, "get_adapter", fake_adapter)
    statuses = svc.get_connection_statuses()
    assert touched == [1]  # silinen ID 3'e hiç bağlanılmadı
    assert [s["vcenter_id"] for s in statuses] == [1]


def test_delete_route_invalidates_pool_session_and_vm_cache(monkeypatch):
    calls = []

    class FakeService:
        def __init__(self, db):
            pass

        def get_vcenter_by_id(self, i):
            return SimpleNamespace(id=i, environment_name="env")

        def delete_vcenter(self, i):
            calls.append(("db_delete", i))

    monkeypatch.setattr(vc_routes, "VCenterService", FakeService)
    monkeypatch.setattr(vc_routes, "AuditService", lambda: MagicMock())

    async def fake_inv_session(self, vcenter_id):
        calls.append(("session", vcenter_id))

    monkeypatch.setattr(sess_mod.VCenterSessionManager, "invalidate_session", fake_inv_session)
    monkeypatch.setattr(
        pool_mod.VCenterConnectionPool, "invalidate_connection",
        lambda self, vcenter_id: calls.append(("pool", vcenter_id)),
    )
    monkeypatch.setattr(cache_service, "invalidate_vm_list_cache", lambda: calls.append(("vm_cache",)))
    monkeypatch.setattr(cache_service, "delete_json_cache", lambda k: None)
    # arka plan görevleri (Prometheus/exporter) gerçek servisleri çağırmasın
    monkeypatch.setattr(vc_routes, "PrometheusVMwareConfigService", MagicMock())
    monkeypatch.setattr(vc_routes, "VMwareExporterService", MagicMock())

    async def run():
        await vc_routes.delete_vcenter(
            vcenter_id=3, db=MagicMock(), current_user=SimpleNamespace(id=1)
        )
        await asyncio.sleep(0)

    asyncio.run(run())
    names = [c[0] for c in calls]
    assert ("db_delete", 3) in calls
    assert ("session", 3) in calls
    assert ("pool", 3) in calls
    assert ("vm_cache",) in calls
    # DB silme, bağlantı temizliğinden önce yapılmalı (yeni refresh'ler silineni görmesin)
    assert names.index("db_delete") < names.index("pool")
