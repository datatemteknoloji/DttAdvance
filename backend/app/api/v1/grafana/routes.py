import secrets
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.services.vm_service import VMService
from app.services.prometheus_service import PrometheusService
from app.services.prometheus_vmware_config_service import PrometheusVMwareConfigService
from app.core.config import settings
from app.core.dependencies import get_current_admin
from app.core.logging import get_logger
import httpx
import os

logger = get_logger(__name__)

router = APIRouter()


class AddPrometheusTargetRequest(BaseModel):
    ip_address: str
    hostname: str
    vm_id: Optional[str] = None
    vm_name: Optional[str] = None


@router.post("/update-prometheus-targets")
async def update_prometheus_targets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Prometheus hedeflerini güncelle (Admin only)"""
    try:
        prometheus_service = PrometheusService(db)
        success = prometheus_service.update_prometheus_targets()
        
        if success:
            count = prometheus_service.get_targets_count()
            return {
                "status": "success",
                "message": f"Prometheus hedefleri güncellendi",
                "targets_count": count,
            }
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Prometheus hedefleri güncellenemedi",
            )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prometheus hedefleri güncellenemedi: {str(e)}",
        )


@router.post("/update-prometheus-targets-internal")
async def update_prometheus_targets_internal(
    request: Request,
    db: Session = Depends(get_db),
):
    """Prometheus hedeflerini güncelle (Internal; X-Internal-Token ile korunur)"""
    # Check internal token
    internal_token = request.headers.get("X-Internal-Token")
    expected_token = settings.resolved_internal_api_token
    if not expected_token or not internal_token or not secrets.compare_digest(internal_token.encode(), expected_token.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal API token",
        )
    
    try:
        from app.services.prometheus_service import PrometheusService
        prometheus_service = PrometheusService(db)
        success = await prometheus_service.update_prometheus_targets_async()
        
        if success:
            count = prometheus_service.get_targets_count()
            logger.info(f"Prometheus targets updated via internal endpoint: {count} targets")
            return {
                "status": "success",
                "message": f"Prometheus hedefleri güncellendi",
                "targets_count": count,
            }
        else:
            logger.error("Failed to update Prometheus targets via internal endpoint")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Prometheus hedefleri güncellenemedi",
            )
    except Exception as e:
        logger.error(f"Error updating Prometheus targets via internal endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prometheus hedefleri güncellenemedi: {str(e)}",
        )


@router.post("/add-prometheus-target-internal")
async def add_prometheus_target_internal(
    target_data: AddPrometheusTargetRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Tek bir VM target'ı Prometheus vms.json dosyasına ekle (Internal; X-Internal-Token ile korunur)"""
    # Check internal token
    internal_token = request.headers.get("X-Internal-Token")
    expected_token = settings.resolved_internal_api_token
    if not expected_token or not internal_token or not secrets.compare_digest(internal_token.encode(), expected_token.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal API token",
        )
    
    try:
        from app.services.prometheus_service import PrometheusService
        from app.services.vm_service import VMService
        
        logger.info(f"Received request to add Prometheus target: IP={target_data.ip_address}, hostname={target_data.hostname}, vm_name={target_data.vm_name}")
        
        prometheus_service = PrometheusService(db)
        vm_service = VMService(db)
        
        # Try to find VM by IP address to get correct vm_id and vm_name
        vm = None
        if target_data.ip_address:
            # Get all VMs and find by IP
            all_vms = vm_service.get_all_vms()
            logger.debug(f"Searching for VM with IP {target_data.ip_address} in {len(all_vms)} VMs")
            for v in all_vms:
                if v.ip_address and v.ip_address.strip() == target_data.ip_address.strip():
                    vm = v
                    logger.info(f"Found VM in database: ID={v.id}, Name={v.name}, IP={v.ip_address}")
                    break
        
        # Use VM info if found, otherwise use provided values
        vm_id = str(vm.id) if vm else (target_data.vm_id or "0")
        vm_name = vm.name if vm else (target_data.vm_name or target_data.hostname)
        hostname = target_data.hostname or vm_name
        
        logger.info(f"Adding Prometheus target: IP={target_data.ip_address}, hostname={hostname}, vm_id={vm_id}, vm_name={vm_name}")
        
        success = prometheus_service.add_vm_target(
            ip_address=target_data.ip_address,
            hostname=hostname,
            vm_id=vm_id,
            vm_name=vm_name
        )
        
        if success:
            logger.info(f"Successfully added Prometheus target via internal endpoint: {hostname} ({target_data.ip_address}) - VM ID: {vm_id}")
            return {
                "status": "success",
                "message": f"Prometheus target eklendi: {hostname} ({target_data.ip_address})",
                "vm_id": vm_id,
                "vm_name": vm_name,
                "ip_address": target_data.ip_address,
                "hostname": hostname,
            }
        else:
            logger.error(f"Failed to add Prometheus target via internal endpoint: {hostname} ({target_data.ip_address})")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Prometheus target eklenemedi: {hostname} ({target_data.ip_address})",
            )
    except Exception as e:
        logger.error(f"Error adding Prometheus target via internal endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prometheus target eklenemedi: {str(e)}",
        )


@router.post("/reload-prometheus-internal")
async def reload_prometheus_internal(
    request: Request,
    db: Session = Depends(get_db),
):
    """Prometheus konfigürasyonunu reload et (Internal; X-Internal-Token ile korunur)"""
    # Check internal token
    internal_token = request.headers.get("X-Internal-Token")
    expected_token = settings.resolved_internal_api_token
    if not expected_token or not internal_token or not secrets.compare_digest(internal_token.encode(), expected_token.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal API token",
        )
    
    try:
        import os
        import httpx
        prometheus_url = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
        reload_url = f"{prometheus_url}/-/reload"
        
        async with httpx.AsyncClient(timeout=10.0) as client:
            reload_response = await client.post(reload_url)
            if reload_response.status_code in [200, 204]:
                logger.info("Prometheus configuration reloaded successfully via internal endpoint")
                return {
                    "status": "success",
                    "message": "Prometheus konfigürasyonu reload edildi",
                }
            else:
                logger.warning(f"Prometheus reload returned status {reload_response.status_code}")
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Prometheus reload failed with status {reload_response.status_code}",
                )
    except httpx.TimeoutException:
        logger.error("Prometheus reload timeout")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Prometheus reload timeout",
        )
    except Exception as e:
        logger.error(f"Error reloading Prometheus via internal endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prometheus reload failed: {str(e)}",
        )


@router.post("/update-prometheus-vmware-config")
async def update_prometheus_vmware_config(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Prometheus VMware konfigürasyonunu database'den güncelle (Admin only)"""
    try:
        config_service = PrometheusVMwareConfigService(db)
        success = config_service.update_and_reload()
        
        if success:
            return {
                "status": "success",
                "message": "Prometheus VMware konfigürasyonu güncellendi ve reload edildi",
            }
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Prometheus VMware konfigürasyonu güncellenemedi",
            )
    except Exception as e:
        logger.error(f"Error updating Prometheus VMware config: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prometheus VMware konfigürasyonu güncellenemedi: {str(e)}",
        )


@router.post("/update-vmware-exporter-config")
async def update_vmware_exporter_config(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """VMware Exporter config'ini manuel güncelle (Admin only)
    
    Bu endpoint mevcut aktif vCenter'lar için exporter config'ini günceller.
    Normalde vCenter CRUD işlemlerinde otomatik çağrılır, ancak manuel güncelleme
    gerekirse bu endpoint kullanılabilir.
    """
    try:
        from app.services.vmware_exporter_service import VMwareExporterService
        
        exporter_service = VMwareExporterService(db)
        success = exporter_service.update_exporter_config()
        
        if success:
            return {
                "status": "success",
                "message": "VMware Exporter config updated successfully",
            }
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to update VMware Exporter config"
            )
    except Exception as e:
        logger.error(f"Failed to update VMware Exporter config: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error updating exporter config: {str(e)}"
        )
