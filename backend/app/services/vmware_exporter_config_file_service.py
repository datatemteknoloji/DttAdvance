"""Service for managing VMware Exporter config.yml file (multi-vCenter support)"""
from sqlalchemy.orm import Session
from typing import List
from app.models.vcenter import VCenter
from app.services.vcenter_service import VCenterService
from app.core.security import decrypt_secret
from app.core.logging import get_logger
from app.core.config import settings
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
    
    def create_or_update_config_yml(self) -> bool:
        """Create/update config.yml file with all active vCenters"""
        try:
            # Get all active vCenters from database
            vcenters = self.vcenter_service.get_all_vcenters()
            active_vcenters = [vc for vc in vcenters if vc.is_active]
            
            if not active_vcenters:
                logger.warning("No active vCenters found, VMware Exporter config.yml will be empty")
                # Create minimal config (empty sections)
                config = {}
            else:
                logger.info(f"Creating/updating VMware Exporter config.yml with {len(active_vcenters)} active vCenter(s)")
                # pryorda/vmware_exporter requires a 'default' section
                # Use first active vCenter as default
                config = {
                    "default": {
                        "vsphere_host": active_vcenters[0].hostname,
                        "vsphere_user": active_vcenters[0].username,
                        "vsphere_password": decrypt_secret(active_vcenters[0].encrypted_password),
                        "vsphere_port": active_vcenters[0].port or 443,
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
                        "fetch_custom_attributes": False,  # Fetch custom attributes
                        "fetch_tags": False,  # Fetch tags
                        "fetch_alarms": False  # Fetch alarms
                    }
                }
                
                for vcenter in active_vcenters:
                    try:
                        password = decrypt_secret(vcenter.encrypted_password)
                        section_name = f"vcenter_{vcenter.id}"
                        
                        config[section_name] = {
                            "vsphere_host": vcenter.hostname,
                            "vsphere_user": vcenter.username,
                            "vsphere_password": password,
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
                            "fetch_custom_attributes": False,  # Fetch custom attributes
                            "fetch_tags": False,  # Fetch tags
                            "fetch_alarms": False  # Fetch alarms
                        }
                        
                        logger.info(f"Added section '{section_name}' for vCenter: {vcenter.environment_name} ({vcenter.hostname})")
                        
                    except Exception as e:
                        logger.error(f"Failed to add vCenter {vcenter.environment_name} to config.yml: {e}", exc_info=True)
                        continue
            
            # Ensure directory exists
            os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
            
            # Write config.yml file
            with open(self.config_path, 'w') as f:
                yaml.dump(config, f, default_flow_style=False, sort_keys=False)
            
            logger.info(f"VMware Exporter config.yml updated successfully: {self.config_path}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to create/update VMware Exporter config.yml: {e}", exc_info=True)
            return False
    
    def get_config_path(self) -> str:
        """Get config file path"""
        return self.config_path

