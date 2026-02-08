"""VM Monitoring endpoints for Customer Panel"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.services.vm_service import VMService
from app.core.logging import get_logger
from datetime import datetime, timedelta
import httpx
import os
import re
import logging

# Disable httpx HTTP request logging (too verbose)
logging.getLogger("httpx").setLevel(logging.WARNING)

router = APIRouter()
logger = get_logger(__name__)


@router.get("/monitoring/vcenters")
async def get_authorized_vcenters_for_monitoring(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Customer'ın yetkili olduğu vCenter listesini döndür"""
    try:
        vm_service = VMService(db)
        authorized_vms = vm_service.get_all_vms(user=current_user)
        
        # VM'lerden unique vCenter'ları çıkar
        vcenters = {}
        for vm in authorized_vms:
            if vm.vcenter:
                vcenter_id = vm.vcenter.id
                vcenter_name = vm.vcenter.vcenter_name if vm.vcenter.vcenter_name else vm.vcenter.environment_name
                if vcenter_id not in vcenters:
                    vcenters[vcenter_id] = {
                        "id": vcenter_id,
                        "name": vcenter_name,
                        "environment_name": vm.vcenter.environment_name,
                    }
        
        return {
            "vcenters": list(vcenters.values())
        }
    except Exception as e:
        logger.error(f"Yetkili vCenter listesi alınırken hata: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/monitoring/authorized-vms")
async def get_authorized_vms_for_monitoring(
    vcenter_ids: Optional[str] = Query(None, description="Filter by vCenter IDs (comma-separated)"),
    power_state: Optional[str] = Query(None, description="Filter by power state (poweredOn, poweredOff, etc.). Default: only poweredOn"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Customer'ın yetkili olduğu VM listesini döndür (opsiyonel vCenter ve power state filtresi ile)"""
    try:
        from app.models.vm import PowerState
        
        vm_service = VMService(db)
        authorized_vms = vm_service.get_all_vms(user=current_user)
        
        # vCenter filtresi uygula
        if vcenter_ids:
            try:
                vcenter_id_list = [int(id.strip()) for id in vcenter_ids.split(',') if id.strip()]
                if vcenter_id_list:
                    authorized_vms = [vm for vm in authorized_vms if vm.vcenter and vm.vcenter.id in vcenter_id_list]
            except ValueError:
                # Geçersiz format, filtreleme yapma
                pass
        
        # Power state filtresi uygula (sadece parametre gönderildiğinde)
        # NOT: Default filtreleme yok, frontend'den power_state parametresi gönderilmediğinde tüm VM'ler döner
        if power_state:
            try:
                # Kullanıcı belirli bir power state istedi
                target_state = PowerState(power_state)
                authorized_vms = [vm for vm in authorized_vms if vm.power_state == target_state]
            except ValueError:
                # Geçersiz power state, filtreleme yapma
                pass
        
        return {
            "vms": [
                {
                    "id": vm.id,
                    "name": vm.name,
                    "vcenter_id": vm.vcenter.id if vm.vcenter else None,
                    "vcenter_name": vm.vcenter.vcenter_name if vm.vcenter and vm.vcenter.vcenter_name else (vm.vcenter.environment_name if vm.vcenter else None),
                    "power_state": vm.power_state.value if vm.power_state else None,
                }
                for vm in authorized_vms
                if vm.name
            ]
        }
    except Exception as e:
        logger.error(f"Yetkili VM listesi alınırken hata: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/monitoring/filters")
async def get_monitoring_filters(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Datacenter, Host, Datastore listesini döndür (Prometheus'tan)"""
    try:
        # VMware Prometheus container'ına bağlan
        prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
        
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                # Datacenter listesi - Prometheus label values endpoint kullan
                datacenters = []
                try:
                    dc_response = await client.get(
                        f"{prometheus_url}/api/v1/label/dc_name/values"
                    )
                    if dc_response.status_code == 200:
                        dc_data = dc_response.json()
                        if dc_data.get("status") == "success":
                            datacenters = dc_data.get("data", [])
                        else:
                            logger.warning(f"Datacenter listesi alınamadı: {dc_data.get('error', 'Bilinmeyen hata')}")
                except httpx.ConnectError:
                    logger.warning(f"Prometheus'a bağlanılamadı (datacenter): {prometheus_url}")
                except Exception as e:
                    logger.warning(f"Datacenter listesi alınamadı: {e}")
                
                # Host listesi
                hosts = []
                try:
                    host_response = await client.get(
                        f"{prometheus_url}/api/v1/label/host_name/values"
                    )
                    if host_response.status_code == 200:
                        host_data = host_response.json()
                        if host_data.get("status") == "success":
                            hosts = host_data.get("data", [])
                        else:
                            logger.warning(f"Host listesi alınamadı: {host_data.get('error', 'Bilinmeyen hata')}")
                except httpx.ConnectError:
                    logger.warning(f"Prometheus'a bağlanılamadı (host): {prometheus_url}")
                except Exception as e:
                    logger.warning(f"Host listesi alınamadı: {e}")
                
                # Datastore listesi
                datastores = []
                try:
                    ds_response = await client.get(
                        f"{prometheus_url}/api/v1/label/ds_name/values"
                    )
                    if ds_response.status_code == 200:
                        ds_data = ds_response.json()
                        if ds_data.get("status") == "success":
                            datastores = ds_data.get("data", [])
                        else:
                            logger.warning(f"Datastore listesi alınamadı: {ds_data.get('error', 'Bilinmeyen hata')}")
                except httpx.ConnectError:
                    logger.warning(f"Prometheus'a bağlanılamadı (datastore): {prometheus_url}")
                except Exception as e:
                    logger.warning(f"Datastore listesi alınamadı: {e}")
                
                return {
                    "datacenters": sorted(list(set(datacenters))),
                    "hosts": sorted(list(set(hosts))),
                    "datastores": sorted(list(set(datastores))),
                }
        except httpx.ConnectError as e:
            logger.error(f"Prometheus'a bağlanılamadı: {prometheus_url}, Hata: {e}")
            return {
                "datacenters": [],
                "hosts": [],
                "datastores": [],
            }
    except Exception as e:
        logger.error(f"Filter listesi alınırken hata: {e}", exc_info=True)
        return {
            "datacenters": [],
            "hosts": [],
            "datastores": [],
        }


@router.get("/monitoring/metrics/{vm_name}")
async def get_vm_metrics_for_monitoring(
    vm_name: str,
    metric_type: str = Query(..., description="Metric type: cpu_usage, memory_usage, etc."),
    time_range: str = Query("1h", description="Time range: 5m, 15m, 30m, 1h, 3h, 6h, 12h, 24h, 2d, 7d"),
    datastores: Optional[str] = Query(None, description="Filter by datastores (comma-separated)"),
    vcenter_id: Optional[int] = Query(None, description="Filter by vCenter ID (optional)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """VM metriklerini Prometheus'tan çek ve JSON formatında döndür"""
    try:
        # 1. VM yetkisi kontrolü
        vm_service = VMService(db)
        authorized_vms = vm_service.get_all_vms(user=current_user)
        logger.debug(f"VM metrics request: user={current_user.username}, vm_name={vm_name}, vcenter_id={vcenter_id}, authorized_vms_count={len(authorized_vms)}")
        
        # VM name eşleşmesi (case-insensitive)
        vm = next((v for v in authorized_vms if v.name.lower() == vm_name.lower()), None)
        
        if not vm:
            # Debug: Yetkili VM isimlerini logla
            authorized_vm_names = [v.name for v in authorized_vms[:10]]  # İlk 10'unu göster
            logger.warning(f"VM not found or no access: user={current_user.username}, vm_name={vm_name}, authorized_vms_sample={authorized_vm_names}")
            raise HTTPException(
                status_code=404,
                detail="VM bulunamadı veya erişim yetkiniz yok"
            )
        
        # VM name'i Prometheus için kullan (exact match yerine case-insensitive veya regex kullanabiliriz)
        # Prometheus'ta VM name'in nasıl saklandığını kontrol etmek için önce exact match deneyelim
        prometheus_vm_name = vm.name  # DB'deki exact name'i kullan
        logger.debug(f"VM name mapping: DB name='{vm.name}', Requested name='{vm_name}', Using for Prometheus='{prometheus_vm_name}'")
        
        # 2. vCenter ID kontrolü (eğer parametre gönderilmişse)
        if vcenter_id is not None:
            if not vm.vcenter:
                logger.warning(f"VM has no vCenter: vm_name={vm_name}, vm_id={vm.id}, requested_vcenter_id={vcenter_id}")
                raise HTTPException(
                    status_code=400,
                    detail="VM'nin vCenter bilgisi bulunamadı"
                )
            
            if vm.vcenter.id != vcenter_id:
                logger.warning(f"VM vCenter mismatch: vm_name={vm_name}, vm_id={vm.id}, vm_vcenter_id={vm.vcenter.id}, requested_vcenter_id={vcenter_id}")
                raise HTTPException(
                    status_code=400,
                    detail=f"VM seçilen vCenter'a ({vcenter_id}) ait değil. VM'nin vCenter ID'si: {vm.vcenter.id}"
                )
        
        logger.debug(f"VM found: {vm.name} (ID: {vm.id}, vCenter ID: {vm.vcenter.id if vm.vcenter else None}), proceeding with metrics query")
        
        # VM name'i Prometheus için kullan (exact match yerine case-insensitive veya regex kullanabiliriz)
        # Prometheus'ta VM name'in nasıl saklandığını kontrol etmek için önce exact match deneyelim
        prometheus_vm_name = vm.name  # DB'deki exact name'i kullan
        logger.debug(f"VM name mapping: DB name='{vm.name}', Requested name='{vm_name}', Using for Prometheus='{prometheus_vm_name}'")
        
        # 2. Zaman aralığını hesapla
        time_ranges = {
            "5m": timedelta(minutes=5),
            "15m": timedelta(minutes=15),
            "30m": timedelta(minutes=30),
            "1h": timedelta(hours=1),
            "3h": timedelta(hours=3),
            "6h": timedelta(hours=6),
            "12h": timedelta(hours=12),
            "24h": timedelta(hours=24),
            "2d": timedelta(days=2),
            "7d": timedelta(days=7),
        }
        delta = time_ranges.get(time_range, timedelta(hours=1))
        end_time = datetime.now()
        start_time = end_time - delta
        
        # Step hesapla (zaman aralığına göre)
        if delta.total_seconds() <= 1800:  # 30 dakika veya daha az
            step = "15s"
        elif delta.total_seconds() <= 3600:  # 1 saat veya daha az
            step = "30s"
        elif delta.total_seconds() <= 21600:  # 6 saat veya daha az
            step = "1m"
        elif delta.total_seconds() <= 86400:  # 24 saat veya daha az
            step = "5m"
        else:  # 24 saatten fazla
            step = "15m"
        
        # 3. Prometheus query'leri - Grafana'daki tüm metrikler
        # Label filtreleri - VM name'i DB'den alınan exact name ile kullan
        # Prometheus'ta case-sensitive olabilir, bu yüzden exact name kullanıyoruz
        base_label_filters = [f'vm_name="{prometheus_vm_name}"']
        
        # vCenter ID label filtresi ekle (Prometheus scrape config'inde her vCenter için vcenter_id label'ı var)
        if vm.vcenter and vm.vcenter.id:
            base_label_filters.append(f'vcenter_id="{vm.vcenter.id}"')
            logger.debug(f"Adding vCenter ID filter: vcenter_id={vm.vcenter.id}")
        
        logger.debug(f"Prometheus base label filter: {base_label_filters}")
        
        # Datastore filtresi sadece disk metrikleri için geçerlidir (disk metriklerinde ds_name label'ı var)
        # CPU, Memory, Network metriklerinde ds_name label'ı yok, bu yüzden bu metriklerde filtre kullanılmamalı
        label_filter_str = "{" + ",".join(base_label_filters) + "}"
        
        # Disk metrikleri için datastore filtresi ekle
        disk_label_filters = base_label_filters.copy()
        if datastores:
            try:
                datastore_list = [ds.strip() for ds in datastores.split(',') if ds.strip()]
                if datastore_list:
                    # Prometheus'ta OR koşulu için regex kullan
                    ds_regex = '|'.join([f'^{re.escape(ds)}$' for ds in datastore_list])
                    disk_label_filters.append(f'ds_name=~"{ds_regex}"')
                    logger.debug(f"Adding datastore filter for disk metrics: {datastore_list}")
            except Exception as e:
                logger.warning(f"Datastore filtresi uygulanamadı: {e}")
        
        disk_label_filter_str = "{" + ",".join(disk_label_filters) + "}"
        
        queries = {
            # CPU Metrikleri
            "cpu_usage": f'avg(vmware_vm_cpu_usage_average{label_filter_str})',
            "cpu_usage_percent": f'avg(vmware_vm_cpu_usage_average{label_filter_str})',  # CPU usage zaten yüzde olarak geliyor
            "cpu_usage_mhz": f'avg(vmware_vm_cpu_usagemhz_average{label_filter_str})',
            "cpu_ready": f'avg(vmware_vm_cpu_ready_summation{label_filter_str})',
            "cpu_scheduler_ready": f'avg(vmware_vm_cpu_ready_summation{label_filter_str})',
            "cpu_scheduler_costop": f'avg(vmware_vm_cpu_costop_summation{label_filter_str})',
            "cpu_scheduler_limited": f'avg(vmware_vm_cpu_maxlimited_summation{label_filter_str})',
            
            # Memory Metrikleri
            "memory_usage": f'avg(vmware_vm_mem_consumed_average{label_filter_str})',
            "memory_usage_percent": f'avg(vmware_vm_mem_usage_average{label_filter_str})',
            "swap_usage": f'avg(vmware_vm_mem_swapped_average{label_filter_str})',
            
            # Disk Metrikleri (datastore filtresi dahil)
            "disk_latency_max": f'max(vmware_vm_disk_maxTotalLatency_latest{disk_label_filter_str})',
            "disk_throughput_read": f'avg(vmware_vm_disk_read_average{disk_label_filter_str})',
            "disk_throughput_write": f'avg(vmware_vm_disk_write_average{disk_label_filter_str})',
            "disk_capacity": f'avg(vmware_vm_guest_disk_capacity{disk_label_filter_str})',
            "disk_free": f'avg(vmware_vm_guest_disk_free{disk_label_filter_str})',
            
            # Network Metrikleri
            "network_broadcast": f'sum(vmware_vm_net_broadcastRx_summation{label_filter_str}) + sum(vmware_vm_net_broadcastTx_summation{label_filter_str})',
            "network_multicast": f'sum(vmware_vm_net_multicastRx_summation{label_filter_str}) + sum(vmware_vm_net_multicastTx_summation{label_filter_str})',
            "network_in": f'avg(vmware_vm_net_received_average{label_filter_str})',
            "network_out": f'avg(vmware_vm_net_transmitted_average{label_filter_str})',
        }
        
        query = queries.get(metric_type)
        if not query:
            raise HTTPException(
                status_code=400,
                detail=f"Geçersiz metrik tipi: {metric_type}"
            )
        
        # 4. Prometheus'tan metrikleri çek (VMware Prometheus)
        prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
        
        # Debug: Query bilgilerini logla (sadece debug seviyesinde, normal operasyon için gereksiz)
        logger.debug(f"Prometheus query başlatılıyor: VM={vm_name}, Metric={metric_type}, Query={query}, URL={prometheus_url}, TimeRange={time_range}")
        
        # Önce Prometheus bağlantısını test et
        try:
            async with httpx.AsyncClient(timeout=5.0) as test_client:
                health_response = await test_client.get(f"{prometheus_url}/-/healthy")
                if health_response.status_code != 200:
                    logger.error(f"Prometheus-vmware health check failed: {health_response.status_code}")
                    raise HTTPException(
                        status_code=503,
                        detail=f"Prometheus-vmware servisi sağlıksız (status: {health_response.status_code})"
                    )
        except httpx.ConnectError as e:
            logger.error(f"Prometheus-vmware'a bağlanılamadı: {prometheus_url}, Hata: {e}")
            raise HTTPException(
                status_code=503,
                detail=f"Prometheus-vmware servisine bağlanılamadı: {prometheus_url}. Container'ın çalıştığından emin olun."
            )
        except httpx.TimeoutException as e:
            logger.error(f"Prometheus-vmware health check timeout: {prometheus_url}")
            raise HTTPException(
                status_code=503,
                detail=f"Prometheus-vmware servisi yanıt vermiyor: {prometheus_url}. Container'ın çalıştığından ve erişilebilir olduğundan emin olun."
            )
        except Exception as e:
            logger.warning(f"Prometheus-vmware health check hatası (devam ediliyor): {e}")
        
        try:
            # Timeout'u 15 saniye olarak azalt (Prometheus yavaşsa daha hızlı hata döner)
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{prometheus_url}/api/v1/query_range",
                    params={
                        "query": query,
                        "start": start_time.timestamp(),
                        "end": end_time.timestamp(),
                        "step": step
                    }
                )
                
                # HTTP status kontrolü
                if response.status_code != 200:
                    logger.error(f"Prometheus HTTP hatası: {response.status_code}, Response: {response.text[:500]}")
                    raise HTTPException(
                        status_code=500,
                        detail=f"Prometheus HTTP hatası: {response.status_code}"
                    )
                
                data = response.json()
                
                # Prometheus response status kontrolü
                if data.get("status") != "success":
                    error_type = data.get("errorType", "unknown")
                    error_msg = data.get("error", "Bilinmeyen hata")
                    logger.error(f"Prometheus query hatası: {error_type} - {error_msg}, Query: {query}, VM: {vm_name}")
                    raise HTTPException(
                        status_code=500,
                        detail=f"Prometheus query hatası: {error_type} - {error_msg}"
                    )
                
                # 5. Plotly için formatla
                result = data.get("data", {}).get("result", [])
                
                # Debug: Sonuç bilgilerini logla (sadece debug seviyesinde, normal operasyon için gereksiz)
                logger.debug(f"Prometheus query sonucu: VM={vm_name}, Metric={metric_type}, ResultCount={len(result)}")
                
                if not result:
                    logger.warning(f"Prometheus'tan veri dönmedi: VM={vm_name} (Prometheus name: {prometheus_vm_name}), Metric={metric_type}, Query={query}, LabelFilter={label_filter_str}, TimeRange={time_range}")
                    # Debug: Prometheus'ta bu VM name ile metrik var mı kontrol et
                    try:
                        async with httpx.AsyncClient(timeout=10.0) as debug_client:
                            # 1. VM name label values'ları kontrol et
                            vm_names_response = await debug_client.get(
                                f"{prometheus_url}/api/v1/label/vm_name/values"
                            )
                            if vm_names_response.status_code == 200:
                                vm_names_data = vm_names_response.json()
                                if vm_names_data.get("status") == "success":
                                    available_vm_names = vm_names_data.get("data", [])
                                    # VM name'e benzer isimleri bul
                                    similar_names = [name for name in available_vm_names if prometheus_vm_name.lower() in name.lower() or name.lower() in prometheus_vm_name.lower()]
                                    if similar_names:
                                        logger.info(f"Prometheus'ta benzer VM isimleri bulundu: {similar_names[:5]}")
                                    else:
                                        logger.warning(f"Prometheus'ta VM name '{prometheus_vm_name}' bulunamadı. Mevcut VM isimleri (ilk 10): {available_vm_names[:10]}")
                            
                            # 2. vcenter_id label values'ları kontrol et
                            if vm.vcenter and vm.vcenter.id:
                                vcenter_id_response = await debug_client.get(
                                    f"{prometheus_url}/api/v1/label/vcenter_id/values"
                                )
                                if vcenter_id_response.status_code == 200:
                                    vcenter_id_data = vcenter_id_response.json()
                                    if vcenter_id_data.get("status") == "success":
                                        available_vcenter_ids = vcenter_id_data.get("data", [])
                                        logger.info(f"Prometheus'ta mevcut vcenter_id'ler: {available_vcenter_ids}")
                                        if str(vm.vcenter.id) not in available_vcenter_ids:
                                            logger.warning(f"Prometheus'ta vcenter_id '{vm.vcenter.id}' bulunamadı. Mevcut vcenter_id'ler: {available_vcenter_ids}")
                            
                            # 3. Metrik var mı kontrol et (label filtresi olmadan)
                            test_metric_name = metric_type.split('_')[0] if '_' in metric_type else metric_type
                            test_query = f'{{vm_name="{prometheus_vm_name}"}}'
                            test_response = await debug_client.get(
                                f"{prometheus_url}/api/v1/label/__name__/values",
                                params={"match[]": f"vmware_vm_{test_metric_name}*"}
                            )
                            if test_response.status_code == 200:
                                test_data = test_response.json()
                                if test_data.get("status") == "success":
                                    available_metrics = test_data.get("data", [])
                                    logger.info(f"Prometheus'ta '{test_metric_name}' ile başlayan metrikler (ilk 20): {available_metrics[:20]}")
                            
                            # 4. Basit bir query ile metrik var mı kontrol et
                            simple_query = f'vmware_vm_cpu_usage_average{{vm_name="{prometheus_vm_name}"}}'
                            simple_response = await debug_client.get(
                                f"{prometheus_url}/api/v1/query",
                                params={"query": simple_query}
                            )
                            if simple_response.status_code == 200:
                                simple_data = simple_response.json()
                                if simple_data.get("status") == "success":
                                    simple_result = simple_data.get("data", {}).get("result", [])
                                    if simple_result:
                                        logger.info(f"Basit query ile metrik bulundu: {simple_query}, Sonuç sayısı: {len(simple_result)}")
                                        logger.info(f"İlk sonuç labels: {simple_result[0].get('metric', {})}")
                                    else:
                                        logger.warning(f"Basit query ile metrik bulunamadı: {simple_query}")
                    except Exception as debug_e:
                        logger.warning(f"Prometheus debug kontrolü başarısız: {debug_e}", exc_info=True)
                    
                    return {
                        "metric_type": metric_type,
                        "vm_name": vm_name,
                        "timestamps": [],
                        "values": [],
                        "unit": get_metric_unit(metric_type)
                    }
                
                # Debug: İlk seri bilgilerini logla
                if result:
                    first_series = result[0]
                    labels = first_series.get("metric", {})
                    values_count = len(first_series.get("values", []))
                    logger.debug(f"İlk seri: Labels={labels}, ValuesCount={values_count}")
                
                # Tüm serileri birleştir (birden fazla seri olabilir)
                all_timestamps = []
                all_values = []
                
                for series in result:
                    values = series.get("values", [])
                    for ts, val in values:
                        timestamp = int(float(ts)) * 1000  # JavaScript timestamp (ms)
                        value = float(val) if val != "NaN" else None
                        if value is not None:
                            all_timestamps.append(timestamp)
                            all_values.append(value)
                
                # Zaman sırasına göre sırala
                sorted_data = sorted(zip(all_timestamps, all_values))
                timestamps = [ts for ts, _ in sorted_data]
                values = [val for _, val in sorted_data]
                
                return {
                    "metric_type": metric_type,
                    "vm_name": vm_name,
                    "timestamps": timestamps,
                    "values": values,
                    "unit": get_metric_unit(metric_type),
                    "time_range": time_range,
                }
                
        except httpx.ConnectError as e:
            logger.error(f"Prometheus-vmware'a bağlanılamadı: {prometheus_url}, Hata: {e}")
            raise HTTPException(
                status_code=503,
                detail=f"Prometheus-vmware servisine bağlanılamadı: {prometheus_url}. Container'ın çalıştığından emin olun. (docker ps | grep prometheus-vmware)"
            )
        except httpx.TimeoutException as e:
            logger.warning(f"Prometheus-vmware query timeout: {prometheus_url}, Query: {query}, VM: {vm_name}, Metric: {metric_type}")
            # Timeout durumunda boş veri döndür (hata fırlatma, frontend hata yönetimi yapacak)
            return {
                "metric_type": metric_type,
                "vm_name": vm_name,
                "timestamps": [],
                "values": [],
                "unit": get_metric_unit(metric_type),
                "error": "Prometheus-vmware query timeout - servis yanıt vermiyor"
            }
        except httpx.HTTPStatusError as e:
            logger.error(f"Prometheus HTTP hatası: {e.response.status_code}, Response: {e.response.text[:500]}")
            raise HTTPException(
                status_code=500,
                detail=f"Prometheus HTTP hatası: {e.response.status_code}"
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"VM metrikleri alınırken beklenmeyen hata: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Metrikler alınamadı: {str(e)}"
        )


def get_metric_unit(metric_type: str) -> str:
    """Metrik tipine göre birim döndür"""
    units = {
        "cpu_usage": "%",
        "cpu_usage_percent": "%",
        "cpu_usage_mhz": "MHz",
        "cpu_ready": "ms",
        "cpu_scheduler_ready": "",
        "cpu_scheduler_costop": "",
        "cpu_scheduler_limited": "",
        "memory_usage": "MB",
        "memory_usage_percent": "%",
        "swap_usage": "MB",
        "disk_latency_max": "ms",
        "disk_throughput_read": "KB/s",
        "disk_throughput_write": "KB/s",
        "disk_capacity": "GB",
        "disk_free": "GB",
        "network_broadcast": "packets/s",
        "network_multicast": "packets/s",
        "network_in": "KB/s",
        "network_out": "KB/s",
    }
    return units.get(metric_type, "")

