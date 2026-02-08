from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


class VMwareDashboardResponse(BaseModel):
    dashboard_url: Optional[str] = None
    iframe_url: Optional[str] = None
    error_message: Optional[str] = None


@router.get("/dashboard", response_model=VMwareDashboardResponse)
async def get_vmware_dashboard(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """VMware Grafana dashboard URL'i (tüm VM'ler için)"""
    try:
        # Grafana-VMware URL'ini al
        # ÖNEMLİ: Hem IP hem FQDN ile çalışabilmesi için, URL'yi
        # isteğin geldiği host'a göre dinamik üretiyoruz.
        # Örn:
        #  - https://192.168.1.64/grafana-vmware
        #  - https://datacop.datatem.local/grafana-vmware
        #
        # Ortam değişkeni yerine her zaman gelen isteği baz alıyoruz;
        # aksi halde sabit IP kullanıldığında FQDN ile erişimde iframe
        # içinde host uyuşmazlığı ve redirect sorunları yaşanıyor.
        host = request.headers.get("X-Forwarded-Host") or request.headers.get("host") or request.url.hostname
        if not host:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Host bilgisi alınamadı, Grafana URL oluşturulamadı."
            )
        grafana_vmware_url = f"https://{host}/grafana-vmware"
        
        # VMware vSphere Overview Dashboard UID
        dashboard_uid = "q1yCDNbWz"
        dashboard_slug = "vmware-stats"  # Correct slug from Grafana API
        
        # Dashboard variables (tüm vCenter bileşenlerini göster)
        variables = [
            "var-dc=$__all",      # Datacenter
            "var-host=$__all",    # ESXi Hosts
            "var-vm=$__all",      # Virtual Machines
            "var-ds=$__all",      # Datastores
        ]
        
        # Base URL parameters
        base_params = [
            "orgId=1",
            # Dark tema zorlanıyor (UI'da açık tema geçmesin diye)
            "theme=dark",
            "from=now-1h",
            "to=now",
            "timezone=browser",
        ]
        
        # Combine parameters
        all_params = base_params + variables
        
        # Dashboard URL (normal view)
        dashboard_params = all_params + ["refresh=30s"]
        dashboard_url = f"{grafana_vmware_url}/d/{dashboard_uid}/{dashboard_slug}?{'&'.join(dashboard_params)}"
        
        # Iframe URL (kiosk mode)
        iframe_params = all_params + ["kiosk=tv", "refresh=30s"]
        iframe_url = f"{grafana_vmware_url}/d/{dashboard_uid}/{dashboard_slug}?{'&'.join(iframe_params)}"
        
        return VMwareDashboardResponse(
            dashboard_url=dashboard_url,
            iframe_url=iframe_url,
        )
    except Exception as e:
        logger.error(f"VMware Grafana dashboard URL oluşturulurken hata: {e}")
        return VMwareDashboardResponse(
            error_message=f"Grafana dashboard yüklenemedi: {str(e)}",
        )


