"""Celery task for vCenter VM synchronization"""
from app.core.database import SessionLocal
from app.services.vcenter_service import VCenterService
from app.services.vm_service import VMService
from app.core.logging import get_logger
import concurrent.futures

logger = get_logger(__name__)


def sync_all_vcenters():
    """Tüm vCenter'lardan VM'leri senkronize et
    
    CRITICAL: Her vCenter için ayrı try-catch ile izole edilmiş.
    Bir vCenter hatası diğerlerini etkilememeli.
    """
    db = SessionLocal()
    try:
        vcenter_service = VCenterService(db)
        vm_service = VMService(db)
        
        try:
            vcenters = vcenter_service.get_all_vcenters()
        except Exception as e:
            # DB query hatası - log'la ve çık
            logger.error(f"get_all_vcenters failed in sync_all_vcenters: {e}", exc_info=True)
            return

        if not vcenters:
            logger.info("No vCenters to sync")
            return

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
                # CRITICAL: Bir vCenter sync hatası diğerlerini etkilememeli
                logger.error(
                    "vcenter_sync_failed",
                    vcenter_id=vc.id,
                    error=str(e),
                    exc_info=True,
                )
                return False

        # Çoklu vCenter senkronizasyonunu paralel çalıştır
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(vcenters) or 1)) as executor:
                futures = [executor.submit(sync_single, vc) for vc in vcenters]
                concurrent.futures.wait(futures)
        except Exception as e:
            # Thread pool hatası - log'la ama devam et
            logger.error(f"ThreadPoolExecutor error in sync_all_vcenters: {e}", exc_info=True)
    except Exception as e:
        # Genel exception - log'la
        logger.error(f"sync_all_vcenters general error: {e}", exc_info=True)
    finally:
        db.close()


if __name__ == "__main__":
    sync_all_vcenters()










