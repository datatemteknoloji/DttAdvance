"""VM Monitoring endpoints (admin panel only)."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
import asyncio
import httpx
import os
import logging

from app.core.database import get_db
from app.core.config import settings
from app.core.dependencies import get_current_admin
from app.models.user import User
from app.services.vm_service import VMService
from app.core.logging import get_logger
from app.api.v1.vm.routes_monitoring_helpers import (
    fetch_vm_metric_series,
    get_metric_unit,
    prometheus_health_check,
)

logging.getLogger("httpx").setLevel(logging.WARNING)

router = APIRouter()
logger = get_logger(__name__)

FILTER_LABEL_CAP = 500


def _normalize_host_name(name: str) -> str:
    n = (name or "").strip().lower()
    if not n:
        return ""
    # host01.domain.local -> host01 (shortname match tolerance)
    return n.split(".")[0]


def _hosts_intersect_prometheus_catalog_and_inventory(
    prom_host_names: List[str],
    inventory_host_names: List[str],
) -> List[str]:
    """Inventory (DB summary) host adları ile Prometheus label değerlerini eşleştir (FQDN/kısa ad toleransı)."""
    if not prom_host_names or not inventory_host_names:
        return []
    inv_norm = {_normalize_host_name(h) for h in inventory_host_names if h and str(h).strip()}
    inv_lower = {str(h).strip().lower() for h in inventory_host_names if h and str(h).strip()}
    out: List[str] = []
    for ph in prom_host_names:
        if not ph or not str(ph).strip():
            continue
        s = str(ph).strip()
        sl = s.lower()
        sn = _normalize_host_name(s)
        if sl in inv_lower or sn in inv_norm:
            out.append(s)
            continue
        for inv in inventory_host_names:
            if not inv or not str(inv).strip():
                continue
            il = str(inv).strip().lower()
            inorm = _normalize_host_name(inv)
            if il == sl or inorm == sn:
                out.append(s)
                break
            if il.startswith(sl + ".") or il.startswith(sn + "."):
                out.append(s)
                break
    return out


def _escape_promql_label_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


async def fetch_vm_names_for_esxi_host(prometheus_url: str, host_name: str) -> List[str]:
    """Prometheus VM metriklerinden host_name ile eşleşen vm_name değerleri (exporter sürümüne göre metrik değişebilir)."""
    esc = _escape_promql_label_value(host_name.strip())
    base = prometheus_url.rstrip("/")
    async with httpx.AsyncClient(timeout=12.0) as client:
        for metric in ("vmware_vm_power_state", "vmware_vm_cpu_usage_average"):
            matcher = f'{metric}{{host_name="{esc}"}}'
            resp = await client.get(
                f"{base}/api/v1/label/vm_name/values",
                params=[("match[]", matcher)],
            )
            if resp.status_code != 200:
                logger.warning("Prometheus vm_name/values for host (%s): HTTP %s", metric, resp.status_code)
                continue
            data = resp.json()
            if data.get("status") != "success":
                continue
            names = list(data.get("data") or [])
            if names:
                return names
    return []


async def fetch_label_values_by_matchers(
    prometheus_url: str,
    label: str,
    metric: str,
    matcher_label: str,
    matcher_values: List[str],
) -> List[str]:
    """Fetch Prometheus label values by multiple exact-match selectors (union)."""
    values: set = set()
    base = prometheus_url.rstrip("/")
    async with httpx.AsyncClient(timeout=12.0) as client:
        for mv in matcher_values:
            esc = _escape_promql_label_value((mv or "").strip())
            if not esc:
                continue
            matcher = f'{metric}{{{matcher_label}="{esc}"}}'
            resp = await client.get(
                f"{base}/api/v1/label/{label}/values",
                params=[("match[]", matcher)],
            )
            if resp.status_code != 200:
                logger.warning(
                    "Prometheus %s values by matcher failed: HTTP %s (%s)",
                    label,
                    resp.status_code,
                    matcher,
                )
                continue
            data = resp.json()
            if data.get("status") != "success":
                continue
            for item in (data.get("data") or []):
                if item:
                    values.add(str(item).strip())
    return sorted(values)


@router.get("/monitoring/vcenters")
async def get_authorized_vcenters_for_monitoring(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Admin: yetkili VM'lerden türetilen vCenter listesi."""
    try:
        vm_service = VMService(db)
        return {"vcenters": vm_service.get_monitoring_vcenters(user=current_user)}
    except Exception as e:
        logger.error(f"Yetkili vCenter listesi alınırken hata: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/monitoring/authorized-vms")
async def get_authorized_vms_for_monitoring(
    vcenter_ids: Optional[str] = Query(None, description="Filter by vCenter IDs (comma-separated)"),
    power_state: Optional[str] = Query(None, description="Filter by power state"),
    host: Optional[str] = Query(None, description="Single ESXi host name (Prometheus host_name)"),
    hosts: Optional[str] = Query(None, description="Comma-separated ESXi host names (union of VMs on these hosts)"),
    page: int = Query(1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(50, ge=1, le=200, description="Page size"),
    q: Optional[str] = Query(None, description="VM name search (case-insensitive contains)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Admin: sayfalı VM listesi + toplam sayı."""
    try:
        host_tokens: List[str] = []
        if hosts and hosts.strip():
            host_tokens = [x.strip() for x in hosts.split(",") if x.strip()]
        elif host and host.strip():
            host_tokens = [host.strip()]
        # ESXi host seçilmeden VM listelenmez (admin VM Monitoring akışı).
        if not host_tokens:
            return {"total": 0, "page": page, "page_size": page_size, "vms": []}

        from app.models.vm import PowerState

        vm_service = VMService(db)

        vcenter_id_list: Optional[List[int]] = None
        if vcenter_ids:
            try:
                parsed = [int(x.strip()) for x in vcenter_ids.split(",") if x.strip()]
                if parsed:
                    vcenter_id_list = parsed
            except ValueError:
                pass

        target_state: Optional[PowerState] = None
        if power_state:
            try:
                target_state = PowerState(power_state)
            except ValueError:
                pass

        prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
        allowed: set = set()
        for hn in host_tokens:
            try:
                prom_vm_names = await fetch_vm_names_for_esxi_host(prometheus_url, hn)
                for n in prom_vm_names:
                    if n:
                        allowed.add(n.lower())
            except Exception as e:
                logger.warning("Host filter Prometheus error (%s): %s", hn, e)
        vm_names_filter = sorted(allowed) if allowed else []
        if not vm_names_filter:
            return {"total": 0, "page": page, "page_size": page_size, "vms": []}

        page_vms, total = vm_service.get_monitoring_vms_paginated(
            user=current_user,
            page=page,
            page_size=page_size,
            vcenter_ids=vcenter_id_list,
            power_state=target_state,
            vm_names=vm_names_filter,
            query_text=q,
        )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "vms": [
                {
                    "id": vm.id,
                    "name": vm.name,
                    "vcenter_id": vm.vcenter.id if vm.vcenter else None,
                    "vcenter_name": vm.vcenter.vcenter_name
                    if vm.vcenter and vm.vcenter.vcenter_name
                    else (vm.vcenter.environment_name if vm.vcenter else None),
                    "power_state": vm.power_state.value if vm.power_state else None,
                }
                for vm in page_vms
            ],
        }
    except Exception as e:
        logger.error(f"Yetkili VM listesi alınırken hata: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/monitoring/filters")
async def get_monitoring_filters(
    vcenter_ids: Optional[str] = Query(
        None, description="Comma-separated vCenter IDs — host listesi VM inventory'den süzülür"
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Datacenter, Host, Datastore listeleri. vcenter_ids verilirse host'lar bu vCenter'lardaki VM'lerden türetilir."""
    prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
    vcenter_id_list: Optional[List[int]] = None
    if vcenter_ids and vcenter_ids.strip():
        try:
            vcenter_id_list = [int(x.strip()) for x in vcenter_ids.split(",") if x.strip()]
        except ValueError:
            vcenter_id_list = None

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            datacenters: List[str] = []
            hosts: List[str] = []
            datastores: List[str] = []

            for label, target in [
                ("dc_name", "datacenters"),
                ("host_name", "hosts"),
                ("ds_name", "datastores"),
            ]:
                try:
                    resp = await client.get(f"{prometheus_url}/api/v1/label/{label}/values")
                    if resp.status_code == 200:
                        jd = resp.json()
                        if jd.get("status") == "success":
                            data = jd.get("data", [])
                            if target == "datacenters":
                                datacenters = data
                            elif target == "hosts":
                                hosts = data
                            else:
                                datastores = data
                except httpx.ConnectError:
                    logger.warning(f"Prometheus label {label}: connect error")
                except Exception as e:
                    logger.warning(f"Prometheus label {label}: {e}")

            def cap_sorted(lst: List[str]) -> List[str]:
                s = sorted(set(lst))
                return s[:FILTER_LABEL_CAP]

            # Tüm Prometheus host_name değerleri (vcenter süzümünden önce saklanır)
            prom_catalog_hosts: List[str] = list(hosts) if hosts else []

            if vcenter_id_list:
                vm_service = VMService(db)
                scoped_hosts = vm_service.get_monitoring_host_names_for_vcenters(
                    user=current_user,
                    vcenter_ids=vcenter_id_list,
                    cap=FILTER_LABEL_CAP,
                )

                # Prefer direct Prometheus host_name filtering by selected vCenter labels.
                vcenter_label_candidates = set(
                    vm_service.get_monitoring_vcenter_label_candidates(
                        user=current_user,
                        vcenter_ids=vcenter_id_list,
                    )
                )

                prom_scoped_hosts: List[str] = []
                # vcenter_id: UI seçimi ile birebir; metric_relabel ile tutarlı. Bazı ortamlarda host
                # metrikleri farklı isimde olabilir — sırayla dene.
                id_matchers = [str(vid) for vid in vcenter_id_list]
                for metric_name in (
                    "vmware_host_connection_state",
                    "vmware_vm_power_state",
                    "vmware_vm_cpu_usage_average",
                ):
                    try:
                        prom_scoped_hosts = await fetch_label_values_by_matchers(
                            prometheus_url=prometheus_url,
                            label="host_name",
                            metric=metric_name,
                            matcher_label="vcenter_id",
                            matcher_values=id_matchers,
                        )
                    except Exception as e:
                        logger.warning(
                            "Prometheus scoped host by vcenter_id (%s): %s",
                            metric_name,
                            e,
                        )
                        prom_scoped_hosts = []
                    if prom_scoped_hosts:
                        break

                if not prom_scoped_hosts and vcenter_label_candidates:
                    cand = sorted(vcenter_label_candidates)
                    for metric_name in (
                        "vmware_host_connection_state",
                        "vmware_vm_power_state",
                        "vmware_vm_cpu_usage_average",
                    ):
                        try:
                            prom_scoped_hosts = await fetch_label_values_by_matchers(
                                prometheus_url=prometheus_url,
                                label="host_name",
                                metric=metric_name,
                                matcher_label="vcenter_name",
                                matcher_values=cand,
                            )
                        except Exception as e:
                            logger.warning(
                                "Prometheus scoped host by vcenter_name (%s): %s",
                                metric_name,
                                e,
                            )
                            prom_scoped_hosts = []
                        if prom_scoped_hosts:
                            break

                if prom_scoped_hosts:
                    hosts = cap_sorted(prom_scoped_hosts)
                else:
                    # Prom erişilemiyor veya etiket eşleşmiyor: katalog ∩ envanter; yoksa summary host'ları.
                    intersected = (
                        _hosts_intersect_prometheus_catalog_and_inventory(
                            prom_catalog_hosts,
                            scoped_hosts,
                        )
                        if prom_catalog_hosts and scoped_hosts
                        else []
                    )
                    if intersected:
                        hosts = cap_sorted(intersected)
                    elif scoped_hosts:
                        hosts = cap_sorted(scoped_hosts)
                    else:
                        hosts = []

            return {
                "datacenters": cap_sorted(datacenters),
                "hosts": cap_sorted(hosts),
                "datastores": cap_sorted(datastores),
            }
    except httpx.ConnectError as e:
        logger.error(f"Prometheus filters: {e}")
        return {"datacenters": [], "hosts": [], "datastores": []}
    except Exception as e:
        logger.error(f"Filter listesi: {e}", exc_info=True)
        return {"datacenters": [], "hosts": [], "datastores": []}


@router.get("/monitoring/metrics/{vm_name}")
async def get_vm_metrics_for_monitoring(
    vm_name: str,
    metric_type: str = Query(..., description="Metric type"),
    time_range: str = Query("1h"),
    datastores: Optional[str] = Query(None),
    vcenter_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Tek VM tek metrik (geriye dönük uyumluluk)."""
    vm_service = VMService(db)
    vm = vm_service.get_authorized_vm_by_name_for_monitoring(
        user=current_user,
        vm_name=vm_name,
        vcenter_id=vcenter_id,
    )
    if not vm:
        raise HTTPException(status_code=404, detail="VM bulunamadı veya erişim yetkiniz yok")

    if vcenter_id is not None and (not vm.vcenter or vm.vcenter.id != vcenter_id):
        raise HTTPException(
            status_code=400,
            detail=f"VM seçilen vCenter'a ({vcenter_id}) ait değil.",
        )

    prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
    try:
        await prometheus_health_check(prometheus_url)
    except ConnectionError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except httpx.ConnectError as e:
        raise HTTPException(status_code=503, detail=f"Prometheus-vmware bağlanamadı: {e}")
    except httpx.TimeoutException:
        raise HTTPException(status_code=503, detail="Prometheus-vmware health timeout")

    async with httpx.AsyncClient(timeout=15.0) as client:
        result = await fetch_vm_metric_series(vm, metric_type, time_range, datastores, client, prometheus_url)
    if result.get("error") == "invalid_metric_type":
        raise HTTPException(status_code=400, detail=f"Geçersiz metrik tipi: {metric_type}")
    return result


class MetricsBatchRequest(BaseModel):
    vm_names: List[str] = Field(..., min_length=1, max_length=32)
    metric_types: List[str] = Field(..., min_length=1, max_length=24)
    time_range: str = "1h"
    datastores: Optional[str] = None


@router.post("/monitoring/metrics/batch")
async def post_vm_metrics_batch(
    body: MetricsBatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Birden fazla VM ve metrik tipi için tek istekte sonuçlar."""
    vm_service = VMService(db)
    authorized_vms = vm_service.get_authorized_vms_by_names_for_monitoring(
        user=current_user,
        vm_names=body.vm_names,
    )
    by_name = {v.name.lower(): v for v in authorized_vms if v.name}

    prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
    try:
        await prometheus_health_check(prometheus_url)
    except ConnectionError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except httpx.ConnectError as e:
        raise HTTPException(status_code=503, detail=f"Prometheus-vmware bağlanamadı: {e}")
    except httpx.TimeoutException:
        raise HTTPException(status_code=503, detail="Prometheus-vmware health timeout")

    max_concurrency = max(1, min(settings.PROMETHEUS_QUERY_MAX_CONCURRENCY, 32))
    chunk_size = max(1, max_concurrency * 2)
    semaphore = asyncio.Semaphore(max_concurrency)

    async def run_batch(client: httpx.AsyncClient):
        async def one(vm_name: str, mtype: str):
            vm = by_name.get(vm_name.strip().lower())
            if not vm:
                return (vm_name, mtype, None)
            async with semaphore:
                r = await fetch_vm_metric_series(
                    vm, mtype, body.time_range, body.datastores, client, prometheus_url
                )
            return (vm_name, mtype, r)

        tasks = [one(vn.strip(), mt) for vn in body.vm_names for mt in body.metric_types]
        results: List[Any] = []
        for idx in range(0, len(tasks), chunk_size):
            chunk = tasks[idx : idx + chunk_size]
            results.extend(await asyncio.gather(*chunk))
        return results

    async with httpx.AsyncClient(timeout=20.0) as client:
        results = await run_batch(client)

    out: Dict[str, Dict[str, Any]] = {}
    for vm_name, mtype, payload in results:
        if mtype not in out:
            out[mtype] = {"unit": get_metric_unit(mtype), "series": []}
        if payload and payload.get("values"):
            out[mtype]["series"].append(
                {
                    "vm_name": payload.get("vm_name", vm_name),
                    "timestamps": payload.get("timestamps", []),
                    "values": payload.get("values", []),
                }
            )
        elif payload and not out[mtype].get("unit"):
            out[mtype]["unit"] = payload.get("unit", get_metric_unit(mtype))

    return {"metrics": out, "time_range": body.time_range}
