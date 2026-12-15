"""Service for managing VMware Exporter config.yml file (multi-vCenter support)"""
from sqlalchemy.orm import Session
from typing import List
from app.models.vcenter import VCenter
from app.services.vcenter_service import VCenterService
from app.core.security import decrypt_secret
from app.core.logging import get_logger
from app.core.config import settings
from app.core.hostname_resolver import is_ip_address, resolve_dns_first
import yaml
import os

logger = get_logger(__name__)


class VMwareExporterConfigFileService:
    """Service for creating/updating VMware Exporter config.yml file"""
    
    def __init__(self, db: Session):
        self.db = db
        self.vcenter_service = VCenterService(db)
        # Config file path - backend container'da oluşturulacak
        # Docker compose'da mount edilecek
        self.config_path = os.getenv(
            "VMWARE_EXPORTER_CONFIG_PATH",
            f"{settings.APP_BASE_DIR}/docker/prometheus-vmware/vmware-exporter-config.yml"
        )
    
    def _previous_hosts(self) -> dict:
        """Mevcut config dosyasındaki bölüm -> vsphere_host eşlemesi."""
        try:
            data = yaml.safe_load(self._read_existing()) or {}
            return {
                name: sec.get("vsphere_host")
                for name, sec in data.items()
                if isinstance(sec, dict) and sec.get("vsphere_host")
            }
        except Exception:
            return {}

    def _resolve_vsphere_host(self, hostname: str, previous: str | None = None) -> str:
        """vsphere_host değerini belirle: önce DNS, olmazsa hosts dosyası -> IP.

        Exporter (Alpine) DNS düşünce vCenter adını çözemez. Burada çözümlenen IP
        yazılırsa DNS sonradan düşse bile exporter çalışmaya devam eder.
        Hiçbiri çözemezse: önceden sabitlenmiş IP varsa o korunur, yoksa hostname
        aynen bırakılır (eski davranış).
        """
        try:
            ip = resolve_dns_first(hostname)
        except Exception as e:  # pragma: no cover - savunmacı
            logger.warning(f"vsphere_host çözümlenemedi ({hostname}): {e}")
            ip = None
        if ip:
            return ip
        if previous and is_ip_address(previous):
            logger.warning(f"{hostname} çözümlenemedi; önceki IP korunuyor: {previous}")
            return previous
        return hostname

    def _build_section(self, vcenter: VCenter, previous: str | None = None) -> dict:
        return {
            "vsphere_host": self._resolve_vsphere_host(vcenter.hostname, previous),
            "vsphere_user": vcenter.username,
            "vsphere_password": decrypt_secret(vcenter.encrypted_password),
            "vsphere_port": vcenter.port or 443,
            "ignore_ssl": True,
            "collect_vms": True,
            "collect_vmguests": True,
            "collect_datastores": True,
            "collect_hosts": True,
            "collect_snapshots": True,
            "collect_only": {
                "vms": True,
                "vmguests": True,
                "datastores": True,
                "hosts": True,
                "snapshots": True,
            },
            "specs_size": 1000,  # VM specs cache size
            "fetch_custom_attributes": False,
            "fetch_tags": False,
            "fetch_alarms": False,
        }

    def build_config(self) -> dict:
        """DB'deki aktif vCenter'lardan exporter config sözlüğünü üret."""
        vcenters = self.vcenter_service.get_all_vcenters()
        active_vcenters = [vc for vc in vcenters if vc.is_active]

        if not active_vcenters:
            logger.warning("No active vCenters found, VMware Exporter config.yml will be empty")
            return {}

        logger.info(f"Creating/updating VMware Exporter config.yml with {len(active_vcenters)} active vCenter(s)")
        previous = self._previous_hosts()
        sections: dict = {}
        for vcenter in active_vcenters:
            try:
                section_name = f"vcenter_{vcenter.id}"
                sections[section_name] = self._build_section(vcenter, previous.get(section_name))
                logger.info(f"Added section '{section_name}' for vCenter: {vcenter.environment_name} ({vcenter.hostname})")
            except Exception as e:
                logger.error(f"Failed to add vCenter {vcenter.environment_name} to config.yml: {e}", exc_info=True)
                continue

        config: dict = {}
        # pryorda/vmware_exporter 'default' bölümü ister: ilk başarılı aktif vCenter
        if sections:
            config["default"] = dict(next(iter(sections.values())))
        config.update(sections)
        return config

    @staticmethod
    def _dump(config: dict) -> str:
        return yaml.dump(config, default_flow_style=False, sort_keys=False)

    def _read_existing(self) -> str:
        try:
            with open(self.config_path, "r") as f:
                return f.read()
        except FileNotFoundError:
            return ""
        except Exception as e:
            logger.warning(f"Existing exporter config could not be read: {e}")
            return ""

    def create_or_update_config_yml(self) -> bool:
        """Create/update config.yml file with all active vCenters"""
        try:
            content = self._dump(self.build_config())
            os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
            with open(self.config_path, 'w') as f:
                f.write(content)
            logger.info(f"VMware Exporter config.yml updated successfully: {self.config_path}")
            return True
        except Exception as e:
            logger.error(f"Failed to create/update VMware Exporter config.yml: {e}", exc_info=True)
            return False

    def is_config_stale(self) -> bool:
        """Çözümlenen IP'ler / DB değişmişse mevcut dosya eskidir (yazmaz)."""
        try:
            return self._dump(self.build_config()) != self._read_existing()
        except Exception as e:
            logger.error(f"Exporter config staleness check failed: {e}", exc_info=True)
            return False

    def get_config_path(self) -> str:
        """Get config file path"""
        return self.config_path

