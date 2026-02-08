"""Celery task for vCenter VM synchronization"""
from app.core.database import SessionLocal
from app.services.vcenter_service import VCenterService
from app.services.vm_service import VMService
from app.core.logging import get_logger
import concurrent.futures

logger = get_logger(__name__)


def sync_all_vcenters():
    """Tüm vCenter'lardan VM'leri senkronize et"""
    db = SessionLocal()
    try:
        vcenter_service = VCenterService(db)
        vm_service = VMService(db)
        
        vcenters = vcenter_service.get_all_vcenters()

        def sync_single(vc):
            try:
                count = vm_service.sync_vms_from_vcenter(vc.id)
                logger.info(
                    "vcenter_sync_completed",
                    vcenter_id=vc.id,
                    environment=vc.environment_name,
                    vm_count=count,
                )
                return True
            except Exception as e:
                logger.error(
                    "vcenter_sync_failed",
                    vcenter_id=vc.id,
                    error=str(e),
                )
                return False

        # Çoklu vCenter senkronizasyonunu paralel çalıştır
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(vcenters) or 1)) as executor:
            futures = [executor.submit(sync_single, vc) for vc in vcenters]
            concurrent.futures.wait(futures)
    finally:
        db.close()


if __name__ == "__main__":
    sync_all_vcenters()










