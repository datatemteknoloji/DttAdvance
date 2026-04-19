from fastapi import APIRouter, Depends, HTTPException, status, Request
from pydantic import BaseModel
from typing import Optional, Tuple
from app.core.dependencies import get_current_user
from app.models.user import User
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


class VMwareDashboardResponse(BaseModel):
    dashboard_url: Optional[str] = None
    iframe_url: Optional[str] = None
    error_message: Optional[str] = None


def _public_origin_for_grafana_iframe(request: Request) -> Tuple[str, str]:
    """
    Browser'da iframe URL'si için şema + host.
    React container :3000 üzerinden açıldığında Host genelde 'ip:3000' olur; Grafana ise
    Nginx üzerinde 443'te /grafana-vmware altında. ':3000' bırakılırsa iframe yanlış porta gider.
    """
    raw_host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.hostname
        or ""
    )
    host = raw_host.split(",")[0].strip()
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()

    # Bilinen frontend/dev portlarını kırp (Grafana bu portlarda değil)
    for suffix in (":3000", ":8080", ":5173", ":4200"):
        if host.endswith(suffix):
            host = host[: -len(suffix)]
            break

    if not proto:
        # Doğrudan :3000 vb. ile gelen isteklerde X-Forwarded-Proto yok; Nginx arkasında https varsayılır
        proto = "https" if host and host not in ("localhost", "127.0.0.1") else "http"

    if host in ("localhost", "127.0.0.1") and proto == "https":
        proto = "http"

    return proto, host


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
        scheme, host = _public_origin_for_grafana_iframe(request)
        if not host:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Host bilgisi alınamadı, Grafana URL oluşturulamadı."
            )
        grafana_vmware_url = f"{scheme}://{host}/grafana-vmware"
        
        # VMware vSphere Overview Dashboard UID
        dashboard_uid = "q1yCDNbWz"
        dashboard_slug = "vmware-stats"  # Correct slug from Grafana API
        
        # Base URL parameters — template vars boş; dashboard JSON'da includeAll:false ile "All" kalkar (JSON yeniden import gerekir)
        base_params = [
            "orgId=1",
            "theme=dark",
            "from=now-1h",
            "to=now",
            "timezone=browser",
            "var-vcenter=",
            "var-dc=",
            "var-host=",
            "var-vm=",
            "var-ds=",
        ]
        all_params = base_params
        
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


