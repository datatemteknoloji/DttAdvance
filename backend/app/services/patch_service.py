from sqlalchemy.orm import Session
from typing import List, Optional
from app.models.vm import VM
from app.services.vm_service import VMService
from app.repositories.vm_repository import VMRepository
from app.core.logging import get_logger
from datetime import datetime

logger = get_logger(__name__)


class PatchService:
    def __init__(self, db: Session):
        self.db = db
        self.vm_service = VMService(db)
        self.vm_repo = VMRepository(db)
    
    async def patch_vms(
        self,
        vm_ids: List[int],
        snapshot_name_prefix: str = "pre-patch",
    ) -> dict:
        """OS patch automation workflow"""
        results = {
            "snapshots": {},
            "patches": {},
            "reboot_required": [],
        }
        
        # 1. Snapshot oluştur
        for vm_id in vm_ids:
            vm = self.vm_repo.get_by_id(vm_id)
            if not vm:
                continue
            
            snapshot_name = f"{snapshot_name_prefix}-{vm.name}-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}"
            snapshot_id = self.vm_service.create_snapshot(vm_id, snapshot_name, "Pre-patch snapshot")
            
            if snapshot_id:
                results["snapshots"][vm_id] = {"status": "success", "snapshot_id": snapshot_id}
            else:
                results["snapshots"][vm_id] = {"status": "failed"}
                continue  # Snapshot başarısızsa patch yapma
        
        # 2. Patch çalıştır (sadece snapshot başarılı olanlar için)
        # Ansible execution removed - patch functionality disabled
        successful_snapshots = [vm_id for vm_id, data in results["snapshots"].items() if data.get("status") == "success"]
        
        # Patch functionality disabled - Ansible removed
        for vm_id in successful_snapshots:
            results["patches"][vm_id] = {
                "status": "error",
                "error": "Ansible execution özelliği kaldırıldı. Patch automation artık desteklenmiyor."
            }
        
        return results
    
    async def reboot_vm(self, vm_id: int) -> bool:
        """VM'yi reboot et (patch sonrası) - DEPRECATED: Ansible removed"""
        # Ansible execution removed - use VMService.reboot_vm instead
        logger.warning("PatchService.reboot_vm is deprecated. Use VMService.reboot_vm instead.")
        return False




