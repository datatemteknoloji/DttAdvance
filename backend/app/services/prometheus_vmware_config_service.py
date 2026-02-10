"""Service for managing Prometheus VMware configuration dynamically"""
from sqlalchemy.orm import Session
from typing import List
from app.models.vcenter import VCenter
from app.services.vcenter_service import VCenterService
from app.services.vmware_exporter_service import VMwareExporterService
from app.core.security import decrypt_secret
from app.core.logging import get_logger
import yaml
import os
import subprocess

logger = get_logger(__name__)


class PrometheusVMwareConfigService:
    """Service for dynamically updating Prometheus VMware configuration"""
    
    def __init__(self, db: Session):
        self.db = db
        self.vcenter_service = VCenterService(db)
        self.exporter_service = VMwareExporterService(db)
        # Prometheus config file path
        # Use APP_BASE_DIR from settings to get the correct path
        from app.core.config import settings
        # Config dosyası kalıcı dizine yazılır (/datacop/docker/prometheus-vmware/prometheus-vmware.yml)
        # Bu path host'taki /datacop/docker/prometheus-vmware/prometheus-vmware.yml dosyasına mount edilmiş
        # Prometheus container da aynı host dosyasını mount ile okur
        # NOT: /tmp geçici dosyalar için kullanılır, kalıcı config dosyaları için uygun değil
        default_config_path = f"{settings.APP_BASE_DIR}/docker/prometheus-vmware/prometheus-vmware.yml"
        self.config_path = os.getenv("PROMETHEUS_VMWARE_CONFIG_PATH", default_config_path)
        # Docker compose file path for updating exporter env vars - use resolved base dir from config
        docker_compose_path_env = os.getenv("DOCKER_COMPOSE_PATH")
        if docker_compose_path_env:
            self.docker_compose_path = docker_compose_path_env
        else:
            # Default: use base dir + docker-compose.yml
            self.docker_compose_path = f"{settings.APP_BASE_DIR}/docker/docker-compose.yml"
    
    def update_prometheus_config(self) -> bool:
        """Update Prometheus VMware configuration from database vCenters"""
        try:
            # Get all active vCenters from database
            vcenters = self.vcenter_service.get_all_vcenters()
            active_vcenters = [vc for vc in vcenters if vc.is_active]
            
            logger.info(f"Found {len(vcenters)} total vCenter(s), {len(active_vcenters)} active vCenter(s)")
            for vc in active_vcenters:
                logger.debug(f"Active vCenter: ID={vc.id}, name={vc.environment_name}, hostname={vc.hostname}")
            
            if not active_vcenters:
                logger.warning("No active vCenters found in database, Prometheus config will have no vCenter targets")
                # Create minimal config
                config = self._create_minimal_config()
            else:
                logger.info(f"Updating Prometheus config with {len(active_vcenters)} active vCenter(s)")
                
                # Update VMware Exporter config.yml file with all active vCenters
                # This ensures exporter has all vCenter sections in config file
                exporter_updated = self.exporter_service.update_exporter_config()
                if not exporter_updated:
                    logger.warning("Failed to update VMware Exporter config.yml, but continuing with Prometheus config update")
                
                # Create Prometheus config with all vCenters (config file mode supports multiple)
                config = self._create_config_with_vcenters(active_vcenters)
            
            # Write config to file
            # Config dosyası host path'e yazılır, Prometheus container mount ile otomatik olarak okur
            # Backend container'ında Prometheus container path'i (/etc/prometheus/prometheus.yml) yok,
            # bu yüzden sadece host path'e yazıyoruz
            try:
                # Ensure directory exists
                os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
                
                with open(self.config_path, 'w') as f:
                    yaml.dump(config, f, default_flow_style=False, sort_keys=False)
                
                logger.info(f"Prometheus config updated successfully: {self.config_path}")
                logger.info(f"Config contains {len(config.get('scrape_configs', []))} scrape config(s)")
                
                # Verify config file was written correctly
                if os.path.exists(self.config_path):
                    file_size = os.path.getsize(self.config_path)
                    logger.debug(f"Config file size: {file_size} bytes")
                else:
                    logger.error(f"Config file was not created: {self.config_path}")
                    return False
                
                return True
            except (IOError, PermissionError) as e:
                logger.error(f"Failed to write Prometheus config to {self.config_path}: {e}", exc_info=True)
                return False
            
        except Exception as e:
            logger.error(f"Failed to update Prometheus config: {e}", exc_info=True)
            return False
    
    def _create_minimal_config(self) -> dict:
        """Create minimal Prometheus config (no vCenter targets)"""
        return {
            "global": {
                "scrape_interval": "60s",
                "evaluation_interval": "60s",
                "scrape_timeout": "55s",
                "external_labels": {
                    "monitor": "datacop-vmware-monitor",
                    "environment": "production"
                }
            },
            "scrape_configs": [
                {
                    "job_name": "prometheus-vmware",
                    "static_configs": [
                        {
                            "targets": ["localhost:9090"],
                            "labels": {
                                "alias": "prometheus-vmware"
                            }
                        }
                    ]
                }
            ]
        }
    
    def _create_config_with_vcenters(self, vcenters: List[VCenter]) -> dict:
        """Create Prometheus config with vCenter targets"""
        config = {
            "global": {
                "scrape_interval": "60s",
                "evaluation_interval": "60s",
                "scrape_timeout": "55s",
                "external_labels": {
                    "monitor": "datacop-vmware-monitor",
                    "environment": "production"
                }
            },
            "scrape_configs": [
                {
                    "job_name": "prometheus-vmware",
                    "static_configs": [
                        {
                            "targets": ["localhost:9090"],
                            "labels": {
                                "alias": "prometheus-vmware"
                            }
                        }
                    ]
                }
            ]
        }
        
        # Add scrape config for VMware Exporter (config file mode - supports multiple vCenters)
        # Each vCenter has its own section in config.yml (vcenter_{id})
        # Prometheus queries exporter with section parameter to get specific vCenter metrics
        for vcenter in vcenters:
            try:
                section_name = f"vcenter_{vcenter.id}"
                
                # Create scrape config for this vCenter with section parameter
                scrape_config = {
                    "job_name": f"vmware-{vcenter.id}-{vcenter.environment_name.lower().replace(' ', '-')}",
                    "metrics_path": "/metrics",
                    "params": {
                        "section": [section_name]  # Config file section name
                    },
                    "static_configs": [
                        {
                            "targets": [section_name],  # Placeholder target (will be relabeled)
                            "labels": {
                                "vcenter_id": str(vcenter.id),
                                "vcenter_name": vcenter.environment_name,
                                "vcenter_hostname": vcenter.hostname
                            }
                        }
                    ],
                    "relabel_configs": [
                        {
                            # Use section name as __param_section
                            "source_labels": ["__address__"],
                            "target_label": "__param_section"
                        },
                        {
                            # Replace target with exporter address
                            "target_label": "__address__",
                            "replacement": "vmware-exporter:9272"
                        }
                    ],
                    "metric_relabel_configs": [
                        {
                            # Add vcenter_id label to all scraped metrics
                            "target_label": "vcenter_id",
                            "replacement": str(vcenter.id)
                        },
                        {
                            # Add vcenter_name label to all scraped metrics
                            "target_label": "vcenter_name",
                            "replacement": vcenter.environment_name
                        },
                        {
                            # Add vcenter_hostname label to all scraped metrics
                            "target_label": "vcenter_hostname",
                            "replacement": vcenter.hostname
                        }
                    ],
                    "scrape_interval": "120s",  # vCenter için daha uzun interval (2 dakika)
                    "scrape_timeout": "110s"
                }
                
                config["scrape_configs"].append(scrape_config)
                logger.info(f"Added Prometheus scrape config for vCenter: {vcenter.environment_name} ({vcenter.hostname}) with section '{section_name}'")
                
            except Exception as e:
                logger.error(f"Failed to add vCenter {vcenter.environment_name} to Prometheus config: {e}", exc_info=True)
                continue
        
        return config
    
    
    def reload_prometheus(self) -> bool:
        """Reload Prometheus configuration via API"""
        try:
            import httpx
            prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
            reload_url = f"{prometheus_url}/-/reload"
            
            # Use sync httpx for simplicity (or async if needed)
            import asyncio
            async def reload():
                async with httpx.AsyncClient(timeout=10.0) as client:
                    response = await client.post(reload_url)
                    return response.status_code in [200, 204]
            
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # If loop is already running, we need to use a different approach
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor() as executor:
                        future = executor.submit(asyncio.run, reload())
                        success = future.result()
                else:
                    success = asyncio.run(reload())
            except RuntimeError:
                # No event loop, create one
                success = asyncio.run(reload())
            
            if success:
                logger.info("Prometheus configuration reloaded successfully")
            else:
                logger.warning("Prometheus reload returned non-200 status")
            
            return success
            
        except Exception as e:
            logger.error(f"Failed to reload Prometheus: {e}", exc_info=True)
            return False
    
    def update_and_reload(self) -> bool:
        """Update Prometheus config and reload"""
        if self.update_prometheus_config():
            return self.reload_prometheus()
        return False

