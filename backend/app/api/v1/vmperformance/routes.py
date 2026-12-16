import secrets
import asyncio
import os
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status, Request, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from typing import List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, get_current_admin
from app.core.database import get_db
from app.core.config import settings
from app.models.user import User
from app.core.logging import get_logger
from app.services.vcenter_service import VCenterService
from app.services.prometheus_vmware_config_service import (
    PrometheusVMwareConfigService,
    purge_datacop_configured_vcenter_tsdb,
    prometheus_datacop_catalog_instant_query,
)

logger = get_logger(__name__)

router = APIRouter()


class VMwareDashboardResponse(BaseModel):
    dashboard_url: Optional[str] = None
    iframe_url: Optional[str] = None
    error_message: Optional[str] = None


class VCenterCatalogDiagnostics(BaseModel):
    prometheus_url: str
    db_active_environment_names: List[str]
    prometheus_vcenter_names: List[str]
    aligned: bool
    issues: List[str]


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
        
        # Değişkenleri URL'e ekleme: var-*= boş string Grafana'da bazen ilk seçeneği seçtirir.
        # Dashboard JSON'daki boş current + skipUrlSync ile yükleme tercih edilir.
        base_params = [
            "orgId=1",
            "theme=dark",
            "from=now-1h",
            "to=now",
            "timezone=browser",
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


def _prometheus_query_vcenter_names(prometheus_url: str) -> List[str]:
    """Instant query — Grafana vCenter değişkeni ile aynı seçici (datacop_catalog_rev)."""
    q = prometheus_datacop_catalog_instant_query()
    with httpx.Client(timeout=20.0) as client:
        r = client.get(
            f"{prometheus_url.rstrip('/')}/api/v1/query",
            params={"query": q},
        )
        r.raise_for_status()
        payload = r.json()
        if payload.get("status") != "success":
            raise RuntimeError(f"Prometheus query failed: {payload}")
        names: set[str] = set()
        for item in payload.get("data", {}).get("result", []):
            vn = (item.get("metric") or {}).get("vcenter_name")
            if vn:
                names.add(str(vn))
        return sorted(names)


@router.get("/diagnostics/vcenter-catalog", response_model=VCenterCatalogDiagnostics)
async def diagnostics_vcenter_catalog(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """
    DB'deki aktif vCenter environment_name ile Prometheus'taki datacop_configured_vcenter etiketlerini karşılaştırır.
    curl ile count(...) yerine bu endpoint veya scripts/verify_prometheus_vcenter_catalog.py kullanın.
    """
    prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
    vcenter_service = VCenterService(db)
    active = vcenter_service.get_all_vcenters(include_inactive=False)
    db_names = sorted(
        {(vc.environment_name or "").strip() for vc in active if (vc.environment_name or "").strip()}
    )
    issues: List[str] = []
    try:
        pr_names = _prometheus_query_vcenter_names(prometheus_url)
    except Exception as e:
        issues.append(f"prometheus_query_failed: {e}")
        pr_names = []
    aligned = db_names == pr_names and not issues
    if db_names != pr_names:
        only_db = sorted(set(db_names) - set(pr_names))
        only_pr = sorted(set(pr_names) - set(db_names))
        if only_db:
            issues.append(f"only_in_db: {only_db}")
        if only_pr:
            issues.append(f"only_in_prometheus: {only_pr}")
    return VCenterCatalogDiagnostics(
        prometheus_url=prometheus_url,
        db_active_environment_names=db_names,
        prometheus_vcenter_names=pr_names,
        aligned=aligned,
        issues=issues,
    )


def _escape_prometheus_label_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", "")


@router.get("/internal/vcenter-metrics")
async def prometheus_datacop_vcenter_catalog(
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """
    Prometheus text exposition: aktif vCenter'ların environment_name değerleri (Grafana'daki vcenter_name ile aynı).
    prometheus-vmware bu endpoint'i INTERNAL_API_TOKEN ile scrape eder — stale vmware_* serilerinden bağımsız liste.
    """
    expected_token = settings.resolved_internal_api_token
    if not token or not expected_token or not secrets.compare_digest(token.encode(), expected_token.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    # Her scrape öncesi TSDB'deki eski serileri sil; isim değişince biriken vcenter_name hayaletleri kalmasın.
    await asyncio.to_thread(purge_datacop_configured_vcenter_tsdb)

    vcenter_service = VCenterService(db)
    active = vcenter_service.get_all_vcenters(include_inactive=False)

    lines = [
        "# HELP datacop_configured_vcenter Active vCenters from Datacop database (environment_name).",
        "# TYPE datacop_configured_vcenter gauge",
    ]
    for vc in active:
        raw = (vc.environment_name or "").strip()
        esc = _escape_prometheus_label_value(raw)
        lines.append(f'datacop_configured_vcenter{{vcenter_name="{esc}"}} 1')

    body = "\n".join(lines) + "\n"
    return PlainTextResponse(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")


def _find_init_grafana_vmware_script() -> Path:
    start = Path(__file__).resolve()
    for anc in start.parents:
        cand = anc / "scripts" / "init_grafana_vmware.py"
        if cand.is_file():
            return cand
    raise FileNotFoundError("scripts/init_grafana_vmware.py bulunamadı (backend kökü yanlış mı?)")


def _run_init_grafana_vmware_subprocess() -> None:
    script = _find_init_grafana_vmware_script()
    workdir = str(script.parent.parent)
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=180,
        env=os.environ.copy(),
    )
    if proc.returncode != 0:
        tail_out = (proc.stdout or "")[-800:]
        tail_err = (proc.stderr or "")[-800:]
        logger.error(
            "init_grafana_vmware.py failed: rc=%s stdout_tail=%s stderr_tail=%s",
            proc.returncode,
            tail_out,
            tail_err,
        )
        raise RuntimeError(
            f"init_grafana_vmware.py çıkış kodu {proc.returncode}. "
            f"stderr: {tail_err or '(boş)'} stdout: {tail_out or '(boş)'}"
        )
    logger.info("init_grafana_vmware.py completed successfully (stdout tail): %s", (proc.stdout or "")[-400:])


def _purge_prometheus_tsdb_for_vm_performance_refresh(db: Session) -> None:
    """
    vCenter environment_name değişiminde Grafana vCenter değişkeninde kalan çift kayıtları giderir.
    datacop-vcenter-catalog scrape'inde yapılan purge ile aynı TSDB adımları (yenile butonunda anında).
    """
    svc = PrometheusVMwareConfigService(db)
    active_names = {
        (vc.environment_name or "").strip()
        for vc in svc.vcenter_service.get_all_vcenters(include_inactive=False)
        if (vc.environment_name or "").strip()
    }
    svc.purge_tsdb_stale_vcenter_name_labels(active_names)
    svc.purge_datacop_vcenter_catalog_series()


@router.post("/sync-grafana-dashboard")
async def sync_grafana_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """
    Prometheus-vmware TSDB'de eski vcenter_name / katalog serilerini temizler (vCenter yeniden adlandırma),
    ardından Grafana VMware datasource + VMware dashboard JSON'unu yeniden içe aktarır.
    VM Performance yenile butonundan tetiklenir.
    """
    try:
        try:
            await asyncio.to_thread(_purge_prometheus_tsdb_for_vm_performance_refresh, db)
            logger.info("VM Performance refresh: Prometheus TSDB purge (stale vcenter_name + catalog) completed")
        except Exception as purge_exc:
            logger.warning(
                "VM Performance refresh: Prometheus TSDB purge skipped or failed (Grafana sync devam ediyor): %s",
                purge_exc,
                exc_info=True,
            )
        await asyncio.to_thread(_run_init_grafana_vmware_subprocess)
        return {"status": "success", "message": "Grafana VMware dashboard senkronize edildi"}
    except FileNotFoundError as e:
        logger.error("Grafana sync script not found: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
    except subprocess.TimeoutExpired:
        logger.error("init_grafana_vmware.py timed out after 180s")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Grafana senkronizasyonu zaman aşımına uğradı (180s)",
        )
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
    except Exception as e:
        logger.error("sync_grafana_dashboard failed: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Grafana senkronizasyonu başarısız: {str(e)}",
        )


