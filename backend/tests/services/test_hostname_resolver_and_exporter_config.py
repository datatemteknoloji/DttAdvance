"""DNS-önce/hosts-yedek çözümleme ve vmware-exporter config üretimi testleri."""
from types import SimpleNamespace

import pytest
import yaml

from app.core import hostname_resolver as hr
from app.services import vmware_exporter_config_file_service as cfg_mod
from app.services.vmware_exporter_config_file_service import VMwareExporterConfigFileService


# ---------------------------------------------------------------- resolver
def _hosts(tmp_path, content: str):
    p = tmp_path / "hosts"
    p.write_text(content)
    return [str(p)]


def test_ip_literal_returned_as_is(monkeypatch):
    monkeypatch.setattr(hr, "resolve_via_dns", lambda *a, **k: pytest.fail("DNS çağrılmamalı"))
    assert hr.resolve_dns_first("192.168.1.102") == "192.168.1.102"


def test_dns_has_priority_over_hosts(monkeypatch, tmp_path):
    files = _hosts(tmp_path, "10.0.0.9 vc.example.local\n")
    monkeypatch.setattr(hr, "resolve_via_dns", lambda *a, **k: "192.168.1.50")
    assert hr.resolve_dns_first("vc.example.local", hosts_files=files) == "192.168.1.50"


def test_falls_back_to_hosts_when_dns_fails(monkeypatch, tmp_path):
    files = _hosts(
        tmp_path,
        "127.0.0.1 localhost\n# yorum\n192.168.1.102 vcenter.datatem.local vcenter  # inline\n",
    )
    monkeypatch.setattr(hr, "resolve_via_dns", lambda *a, **k: None)
    assert hr.resolve_dns_first("VCenter.Datatem.Local", hosts_files=files) == "192.168.1.102"


def test_loopback_entries_ignored(monkeypatch, tmp_path):
    files = _hosts(tmp_path, "127.0.0.1 vc.local\n")
    monkeypatch.setattr(hr, "resolve_via_dns", lambda *a, **k: None)
    assert hr.resolve_dns_first("vc.local", hosts_files=files) is None


def test_unresolvable_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(hr, "resolve_via_dns", lambda *a, **k: None)
    assert hr.resolve_dns_first("nope.local", hosts_files=_hosts(tmp_path, "")) is None


def test_missing_hosts_file_is_ok(monkeypatch):
    monkeypatch.setattr(hr, "resolve_via_dns", lambda *a, **k: None)
    assert hr.resolve_dns_first("x.local", hosts_files=["/nonexistent/hosts"]) is None


def test_resolve_via_dns_swallows_errors(monkeypatch):
    # Çözülemeyen ad -> exception yerine None
    assert hr.resolve_via_dns("this-host-does-not-exist.invalid", timeout=1.0) is None


# ------------------------------------------------------- exporter config
class _FakeVCenterService:
    def __init__(self, vcs):
        self._vcs = vcs

    def get_all_vcenters(self, include_inactive=False):
        return self._vcs


def _vc(id_, host, active=True):
    return SimpleNamespace(
        id=id_,
        environment_name=f"env{id_}",
        hostname=host,
        username="administrator@x.local",
        encrypted_password="enc",
        port=443,
        is_active=active,
    )


@pytest.fixture
def svc(monkeypatch, tmp_path):
    monkeypatch.setattr(cfg_mod, "decrypt_secret", lambda v: "pw")
    monkeypatch.setattr(cfg_mod, "VCenterService", lambda db: _FakeVCenterService([]))
    monkeypatch.setenv("VMWARE_EXPORTER_CONFIG_PATH", str(tmp_path / "cfg.yml"))
    s = VMwareExporterConfigFileService(db=None)
    s.vcenter_service = _FakeVCenterService(
        [_vc(1, "vcenter.datatem.local"), _vc(2, "off.local", active=False)]
    )
    return s


def test_config_pins_resolved_ip_and_default_matches_first(monkeypatch, svc):
    monkeypatch.setattr(cfg_mod, "resolve_dns_first", lambda h: "192.168.1.102")
    assert svc.create_or_update_config_yml() is True
    data = yaml.safe_load(open(svc.config_path))
    assert set(data) == {"default", "vcenter_1"}  # pasif vCenter yok
    assert data["vcenter_1"]["vsphere_host"] == "192.168.1.102"
    assert data["default"]["vsphere_host"] == "192.168.1.102"
    assert data["vcenter_1"]["vsphere_password"] == "pw"


def test_config_keeps_hostname_when_unresolvable_and_no_previous(monkeypatch, svc):
    monkeypatch.setattr(cfg_mod, "resolve_dns_first", lambda h: None)
    svc.create_or_update_config_yml()
    data = yaml.safe_load(open(svc.config_path))
    assert data["vcenter_1"]["vsphere_host"] == "vcenter.datatem.local"


def test_config_keeps_previous_ip_during_dns_outage(monkeypatch, svc):
    monkeypatch.setattr(cfg_mod, "resolve_dns_first", lambda h: "192.168.1.102")
    svc.create_or_update_config_yml()
    # DNS + hosts düştü: sabitlenmiş IP hostname'e geri dönmemeli
    monkeypatch.setattr(cfg_mod, "resolve_dns_first", lambda h: None)
    svc.create_or_update_config_yml()
    data = yaml.safe_load(open(svc.config_path))
    assert data["vcenter_1"]["vsphere_host"] == "192.168.1.102"
    assert svc.is_config_stale() is False


def test_stale_detection_when_ip_changes(monkeypatch, svc):
    monkeypatch.setattr(cfg_mod, "resolve_dns_first", lambda h: "192.168.1.102")
    svc.create_or_update_config_yml()
    assert svc.is_config_stale() is False
    monkeypatch.setattr(cfg_mod, "resolve_dns_first", lambda h: "192.168.1.200")
    assert svc.is_config_stale() is True


def test_no_active_vcenters_gives_empty_config(monkeypatch, svc):
    svc.vcenter_service = _FakeVCenterService([])
    svc.create_or_update_config_yml()
    assert yaml.safe_load(open(svc.config_path)) == {}
