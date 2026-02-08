"""Service for managing VMware Exporter configuration dynamically"""
from sqlalchemy.orm import Session
from typing import List, Optional
from app.models.vcenter import VCenter
from app.services.vcenter_service import VCenterService
from app.services.vmware_exporter_config_file_service import VMwareExporterConfigFileService
from app.core.security import decrypt_secret
from app.core.logging import get_logger
from app.core.config import settings
import os
import subprocess

# Docker client - optional import (may not be available in all environments)
try:
    import docker
    from functools import lru_cache
    
    DOCKER_AVAILABLE = True
    
    @lru_cache(maxsize=1)
    def get_docker_client():
        """Get Docker client singleton (cached for performance)"""
        try:
            client = docker.from_env()
            client.ping()  # Test connection
            return client
        except Exception as e:
            logger.error(f"Failed to initialize Docker client: {e}")
            raise
except ImportError:
    DOCKER_AVAILABLE = False
    docker = None
    
    def get_docker_client():
        raise ImportError("Docker SDK not available")

logger = get_logger(__name__)


class VMwareExporterService:
    """Service for dynamically updating VMware Exporter configuration"""
    
    def __init__(self, db: Session):
        self.db = db
        self.vcenter_service = VCenterService(db)
        self.config_file_service = VMwareExporterConfigFileService(db)
        # Docker container name
        self.exporter_container = "vmware-exporter"
        # Config file path (for container mount)
        self.config_file_path = self.config_file_service.get_config_path()
    
    def update_exporter_config(self) -> bool:
        """Update VMware Exporter config.yml file from database vCenters and restart container"""
        try:
            # First, create/update config.yml file with all active vCenters
            config_updated = self.config_file_service.create_or_update_config_yml()
            if not config_updated:
                logger.error("Failed to create/update VMware Exporter config.yml file")
                return False
            
            # Use Docker Python client to restart container
            if not DOCKER_AVAILABLE:
                logger.warning("Docker Python client not available. Cannot automatically restart VMware Exporter.")
                logger.info(f"VMware Exporter config.yml updated at: {self.config_file_path}")
                logger.info("Please restart VMware Exporter container manually to apply changes.")
                return False
            
            try:
                client = get_docker_client()
                
                # Check if container exists (may be managed by docker-compose)
                try:
                    existing_container = client.containers.get(self.exporter_container)
                    # Restart existing container (may be managed by docker-compose)
                    existing_container.restart(timeout=10)
                    logger.info(f"VMware Exporter container restarted successfully (may be managed by docker-compose)")
                    logger.info(f"Config file: {self.config_file_path}")
                    return True
                except docker.errors.NotFound:
                    # Container not found, try to create it (fallback for non-docker-compose setups)
                    logger.warning(f"VMware Exporter container not found, attempting to create it")
                    logger.info("Note: For docker-compose setups, ensure vmware-exporter service is defined in docker-compose.yml")
                    
                    # Get network name from environment or use default
                    network_name = os.getenv("DOCKER_NETWORK", "datacop_datacop-network")
                    
                    # Config file path: /datacop/docker/prometheus-vmware/vmware-exporter-config.yml (backend container)
                    # Host path: /datacop/docker/prometheus-vmware/vmware-exporter-config.yml (same path on host)
                    config_file_host_path = self.config_file_path
                    
                    container = client.containers.run(
                        "pryorda/vmware_exporter:latest",
                        name=self.exporter_container,
                        network=network_name,
                        restart_policy={"Name": "unless-stopped"},
                        volumes={
                            config_file_host_path: {
                                "bind": "/config.yml",
                                "mode": "ro"
                            }
                        },
                        command=["-c", "/config.yml"],  # Config file mode (-c CONFIG_FILE)
                        ports={"9272/tcp": 9272},
                        detach=True
                    )
                    
                    logger.info(f"VMware Exporter container created successfully (Container ID: {container.id[:12]})")
                    logger.info(f"Config file: {self.config_file_path}")
                    return True
                    
            except docker.errors.APIError as e:
                logger.error(f"Docker API error while managing VMware Exporter container: {e}")
                return False
            except Exception as e:
                logger.error(f"Failed to manage VMware Exporter container: {e}", exc_info=True)
                return False
            
        except Exception as e:
            logger.error(f"Failed to update VMware Exporter config: {e}", exc_info=True)
            return False
    
    def restart_exporter(self) -> bool:
        """Restart VMware Exporter container (with updated config)"""
        return self.update_exporter_config()

