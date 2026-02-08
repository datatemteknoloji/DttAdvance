"""Service for checking and managing node-exporter on VMs - REMOVED

This service has been removed as the node-exporter feature is no longer supported.
All methods are kept as stubs for backward compatibility but do nothing.
"""
from sqlalchemy.orm import Session
from typing import List, Dict, Optional
from app.models.vm import VM, PowerState
from app.services.vm_service import VMService
from app.core.logging import get_logger

logger = get_logger(__name__)


class NodeExporterService:
    """Service for node-exporter management - REMOVED
    
    This service has been removed. All methods are stubs that return empty/false values.
    """
    
    def __init__(self, db: Session):
        self.db = db
        self.vm_service = VMService(db)
        logger.warning("NodeExporterService is deprecated - node-exporter feature has been removed")
    
    async def check_node_exporter(self, vm: VM, timeout: int = 5) -> bool:
        """Check if node-exporter is running on VM - REMOVED"""
        logger.debug(f"Node-exporter check called but feature is removed for VM {vm.id} ({vm.name})")
        return False
    
    async def check_multiple_vms(self, vm_ids: Optional[List[int]] = None, user=None) -> Dict[int, bool]:
        """Check node-exporter status for multiple VMs - REMOVED"""
        logger.debug(f"Node-exporter check_multiple_vms called but feature is removed")
        return {}
    
    def get_vms_without_node_exporter(self, check_results: Dict[int, bool]) -> List[int]:
        """Get list of VM IDs that don't have node-exporter - REMOVED"""
        return []
    
    async def check_node_exporter_status(self, ip_address: str, timeout: int = 5) -> bool:
        """Check if node-exporter is running on a specific IP address - REMOVED"""
        logger.debug(f"Node-exporter check_node_exporter_status called but feature is removed for IP {ip_address}")
        return False
