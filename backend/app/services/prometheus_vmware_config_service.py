"""Service for managing Prometheus VMware configuration dynamically"""
import re
from sqlalchemy.orm import Session
from typing import List, Set
from app.models.vcenter import VCenter
from app.services.vcenter_service import VCenterService
from app.services.vmware_exporter_service import VMwareExporterService
from app.core.security import decrypt_secret
from app.core.config import settings
from app.core.logging import get_logger
import yaml
import os
import subprocess

logger = get_logger(__name__)

# vmware-{id}-{environment_slug} — datacop-vcenter-catalog ve prometheus-vmware hariç
_VMWARE_VCENTER_JOB_RE = re.compile(r"^vmware-\d+-.+")

# Katalog scrape'ine metric_relabel ile eklenir (datacop_catalog_rev).
DATACOP_CATALOG_REV_LABEL = "datacop_catalog_rev"
DATACOP_CATALOG_REV_VALUE = "1"


def grafana_vcenter_variable_query() -> str:
    """
    Grafana vCenter şablon değişkeni — query_result() ile /api/v1/query (instant).

    - label_values(...): label index'te hayalet vcenter_name bırakabilir.
    - Düz metric seçici string: Grafana bazı sürümlerde yine label/index yoluna düşebilir.
    - Series query tipinde sum by(...) kullanılamaz (/api/v1/series yalnızca seçici alır).
    query_result(inner) Grafana makrosu; inner PromQL'i Prometheus instant olarak çalıştırır.
    """
    inner = (
        f'datacop_configured_vcenter{{{DATACOP_CATALOG_REV_LABEL}="{DATACOP_CATALOG_REV_VALUE}"}}'
    )
    return f"query_result({inner})"


def grafana_vcenter_variable_regex() -> str:
    """query_result satırından vcenter_name (ilk yakalama grubu = değer)."""
    return '/vcenter_name="([^"]+)"/'


def prometheus_datacop_catalog_instant_query() -> str:
    """Instant query / doğrulama — Grafana ile aynı seçici."""
    return f'datacop_configured_vcenter{{{DATACOP_CATALOG_REV_LABEL}="{DATACOP_CATALOG_REV_VALUE}"}}'


def purge_datacop_configured_vcenter_tsdb() -> bool:
    """
    TSDB'deki tüm datacop_configured_vcenter serilerini siler.
    İsim değişiminde eski vcenter_name etiketi birikmesini önlemek için exposition'dan hemen önce çağrılır (her scrape).
    Prometheus --web.enable-admin-api gerekir.
    """
    try:
        import httpx

        prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
        delete_url = f"{prometheus_url}/api/v1/admin/tsdb/delete_series"
        with httpx.Client(timeout=30.0) as client:
            r = client.post(delete_url, params={"match[]": "datacop_configured_vcenter"})
            if r.status_code not in (200, 204):
                logger.error(
                    "TSDB delete_series returned %s for datacop_configured_vcenter (admin API kapalı veya URL yanlış olabilir): %s",
                    r.status_code,
                    (r.text or "")[:400],
                )
                return False
            try:
                clean_r = client.post(f"{prometheus_url}/api/v1/admin/tsdb/clean_tombstones", timeout=30.0)
                if clean_r.status_code not in (200, 204):
                    logger.debug("clean_tombstones status: %s", clean_r.status_code)
            except Exception as ce:
                logger.debug("clean_tombstones skipped: %s", ce)
        logger.debug("Purged TSDB datacop_configured_vcenter before catalog exposition")
        return True
    except Exception as e:
        logger.warning("purge_datacop_configured_vcenter_tsdb failed: %s", e, exc_info=True)
        return False


class PrometheusVMwareConfigService:
    """Service for dynamically updating Prometheus VMware configuration"""
    
    def __init__(self, db: Session):
        self.db = db
        self.vcenter_service = VCenterService(db)
        self.exporter_service = VMwareExporterService(db)
        # Prometheus config file path
        # Docker compose'da backend container'a mount edilen path: /tmp/prometheus-vmware-config.yml
        # Bu path host'taki ./docker/prometheus-vmware/prometheus-vmware.yml dosyasına mount edilmiş
        # Prometheus container da aynı host dosyasını /etc/prometheus/prometheus.yml path'inden okur
        # Backend container içinde mount edilen path'i kullanmalıyız
        default_config_path = "/tmp/prometheus-vmware-config.yml"
        self.config_path = os.getenv("PROMETHEUS_VMWARE_CONFIG_PATH", default_config_path)
        # Docker compose file path for updating exporter env vars - use resolved base dir from config
        docker_compose_path_env = os.getenv("DOCKER_COMPOSE_PATH")
        if docker_compose_path_env:
            self.docker_compose_path = docker_compose_path_env
        else:
            # Default: use base dir + docker-compose.yml
            self.docker_compose_path = f"{settings.APP_BASE_DIR}/docker/docker-compose.yml"
        self._removed_vmware_jobs_after_write: Set[str] = set()

    @staticmethod
    def _vmware_vcenter_job_names_from_scrape_configs(scrape_configs: List) -> Set[str]:
        names: Set[str] = set()
        for sc in scrape_configs or []:
            jn = (sc.get("job_name") or "") if isinstance(sc, dict) else ""
            if _VMWARE_VCENTER_JOB_RE.match(jn):
                names.add(jn)
        return names

    def _read_vmware_vcenter_job_names_from_file(self) -> Set[str]:
        if not os.path.exists(self.config_path):
            return set()
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            return self._vmware_vcenter_job_names_from_scrape_configs(
                (data or {}).get("scrape_configs") or []
            )
        except Exception as e:
            logger.warning("Existing Prometheus config okunamadı (job diff atlanır): %s", e)
            return set()

    def purge_tsdb_for_removed_vmware_jobs(self, job_names: Set[str]) -> None:
        """
        Config'ten düşen vmware-*-* scrape job'ları için TSDB'deki serileri siler.
        İsim değişince eski job adı (ör. vmware-1-center01) kalıcı olarak kaybolur — delete_series tek başına yetmezdi çünkü scrape sürekli yazardı.
        """
        if not job_names:
            return
        try:
            import httpx

            prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
            delete_url = f"{prometheus_url}/api/v1/admin/tsdb/delete_series"
            with httpx.Client(timeout=45.0) as client:
                for job in sorted(job_names):
                    selector = f'{{job="{job}"}}'
                    r = client.post(delete_url, params={"match[]": selector})
                    if r.status_code not in (200, 204):
                        logger.warning(
                            "TSDB delete_series job=%s → %s %s",
                            job,
                            r.status_code,
                            (r.text or "")[:300],
                        )
                    else:
                        logger.info("TSDB purged series for removed VMware scrape job: %s", job)
                cr = client.post(f"{prometheus_url}/api/v1/admin/tsdb/clean_tombstones", timeout=30.0)
                if cr.status_code not in (200, 204):
                    logger.debug("clean_tombstones after vmware job purge: %s", cr.status_code)
        except Exception as e:
            logger.warning("purge_tsdb_for_removed_vmware_jobs failed: %s", e, exc_info=True)

    @staticmethod
    def _promql_escape_label_value(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')

    def _discover_vcenter_names_from_label_values_api(self, client, prometheus_url: str) -> Set[str]:
        """İndeks kaynaklı eski değerleri bulmak için (temizlenecek adaylar)."""
        names: Set[str] = set()
        label_values_url = f"{prometheus_url}/api/v1/label/vcenter_name/values"
        matchers = [
            'up{job=~"vmware-[0-9]+-.+"}',
            "datacop_configured_vcenter",
        ]
        for m in matchers:
            try:
                r = client.get(label_values_url, params={"match[]": m})
                if r.status_code != 200 or r.json().get("status") != "success":
                    continue
                for v in r.json().get("data") or []:
                    if v is not None and str(v).strip():
                        names.add(str(v).strip())
            except Exception as ie:
                logger.warning("label/vcenter_name/values match=%s: %s", m, ie)
        return names

    def _discover_vcenter_names_via_instant_queries(self, client, prometheus_url: str) -> Set[str]:
        """
        Anlık vektör — canlı serilerde görünen vcenter_name (indeks hayaletlerini içermez).
        """
        names: Set[str] = set()
        q_vmware = 'count by (vcenter_name) (up{job=~"vmware-[0-9]+-.+"})'
        r1 = client.get(f"{prometheus_url}/api/v1/query", params={"query": q_vmware})
        if r1.status_code == 200 and r1.json().get("status") == "success":
            for item in r1.json().get("data", {}).get("result") or []:
                vn = (item.get("metric") or {}).get("vcenter_name")
                if vn:
                    names.add(str(vn).strip())

        q_dc = prometheus_datacop_catalog_instant_query()
        r2 = client.get(f"{prometheus_url}/api/v1/query", params={"query": q_dc})
        if r2.status_code == 200 and r2.json().get("status") == "success":
            for item in r2.json().get("data", {}).get("result") or []:
                vn = (item.get("metric") or {}).get("vcenter_name")
                if vn:
                    names.add(str(vn).strip())
        return names

    def purge_tsdb_stale_vcenter_name_labels(self, active_environment_names: Set[str]) -> None:
        """
        DB'de artık olmayan environment_name değerleri için TSDB'deki tüm serileri siler.
        İsim değişimi (örn. vcenter-test → test-vcenter) sonrası eski etiket Grafana'da iki satır gösterir;
        yalnızca eski job'u silmek yetmez çünkü aynı isim başka scrape kalıntılarında da görünebilir.
        """
        active = {(n or "").strip() for n in active_environment_names if (n or "").strip()}
        if not active:
            return
        try:
            import httpx

            prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
            delete_url = f"{prometheus_url}/api/v1/admin/tsdb/delete_series"

            with httpx.Client(timeout=45.0) as client:
                live = self._discover_vcenter_names_via_instant_queries(client, prometheus_url)
                from_index = self._discover_vcenter_names_from_label_values_api(client, prometheus_url)
                discovered = live | from_index
                stale = discovered - active
                if not stale:
                    logger.debug(
                        "TSDB vcenter_name live=%s index_candidates=%s active=%s — silinecek hayalet yok",
                        sorted(live),
                        sorted(from_index),
                        sorted(active),
                    )
                    return

                logger.info(
                    "TSDB'de DB'de olmayan vcenter_name etiketleri temizleniyor: %s (live=%s, index_union=%s, active=%s)",
                    sorted(stale),
                    sorted(live),
                    sorted(discovered),
                    sorted(active),
                )
                for name in sorted(stale):
                    esc = self._promql_escape_label_value(name)
                    selector = f'{{vcenter_name="{esc}"}}'
                    dr = client.post(delete_url, params={"match[]": selector})
                    if dr.status_code not in (200, 204):
                        logger.warning(
                            "delete_series vcenter_name=%s → %s %s",
                            name,
                            dr.status_code,
                            (dr.text or "")[:300],
                        )
                    else:
                        logger.info('TSDB purged series with stale vcenter_name="%s"', name)
                cr = client.post(f"{prometheus_url}/api/v1/admin/tsdb/clean_tombstones", timeout=30.0)
                if cr.status_code not in (200, 204):
                    logger.debug("clean_tombstones after vcenter_name purge: %s", cr.status_code)
        except Exception as e:
            logger.warning("purge_tsdb_stale_vcenter_name_labels failed: %s", e, exc_info=True)

    def update_prometheus_config(self) -> bool:
        """Update Prometheus VMware configuration from database vCenters"""
        try:
            self._removed_vmware_jobs_after_write = set()
            old_vmware_jobs = self._read_vmware_vcenter_job_names_from_file()

            # Get all active vCenters from database
            vcenters = self.vcenter_service.get_all_vcenters()
            active_vcenters = [vc for vc in vcenters if vc.is_active]
            
            logger.info(f"Found {len(vcenters)} total vCenter(s), {len(active_vcenters)} active vCenter(s)")
            for vc in active_vcenters:
                logger.debug(f"Active vCenter: ID={vc.id}, name={vc.environment_name}, hostname={vc.hostname}")
            
            if not active_vcenters:
                logger.warning("No active vCenters found in database, Prometheus config will have no vCenter targets")
                # Create minimal config
                config = self._create_minimal_config()
            else:
                logger.info(f"Updating Prometheus config with {len(active_vcenters)} active vCenter(s)")
                
                # Update VMware Exporter config.yml file with all active vCenters
                # This ensures exporter has all vCenter sections in config file
                exporter_updated = self.exporter_service.update_exporter_config()
                if not exporter_updated:
                    logger.warning("Failed to update VMware Exporter config.yml, but continuing with Prometheus config update")
                
                # Create Prometheus config with all vCenters (config file mode supports multiple)
                config = self._create_config_with_vcenters(active_vcenters)

            self._append_datacop_vcenter_catalog_scrape(config)

            new_vmware_jobs = self._vmware_vcenter_job_names_from_scrape_configs(
                config.get("scrape_configs") or []
            )
            self._removed_vmware_jobs_after_write = old_vmware_jobs - new_vmware_jobs
            if self._removed_vmware_jobs_after_write:
                logger.info(
                    "Prometheus VMware job diff — TSDB purge after reload: removed=%s",
                    sorted(self._removed_vmware_jobs_after_write),
                )

            # Write config to file
            # Config dosyası host path'e yazılır, Prometheus container mount ile otomatik olarak okur
            # Backend container'ında Prometheus container path'i (/etc/prometheus/prometheus.yml) yok,
            # bu yüzden sadece host path'e yazıyoruz
            try:
                # Ensure directory exists
                os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
                
                with open(self.config_path, 'w') as f:
                    yaml.dump(config, f, default_flow_style=False, sort_keys=False)
                
                logger.info(f"Prometheus config updated successfully: {self.config_path}")
                logger.info(f"Config contains {len(config.get('scrape_configs', []))} scrape config(s)")
                
                # Verify config file was written correctly
                if os.path.exists(self.config_path):
                    file_size = os.path.getsize(self.config_path)
                    logger.debug(f"Config file size: {file_size} bytes")
                else:
                    logger.error(f"Config file was not created: {self.config_path}")
                    return False
                
                return True
            except (IOError, PermissionError) as e:
                logger.error(f"Failed to write Prometheus config to {self.config_path}: {e}", exc_info=True)
                return False
            
        except Exception as e:
            logger.error(f"Failed to update Prometheus config: {e}", exc_info=True)
            return False
    
    def _create_minimal_config(self) -> dict:
        """Create minimal Prometheus config (no vCenter targets)"""
        return {
            "global": {
                "scrape_interval": "60s",
                "evaluation_interval": "60s",
                "scrape_timeout": "55s",
                "external_labels": {
                    "monitor": "datacop-vmware-monitor",
                    "environment": "production"
                }
            },
            "scrape_configs": [
                {
                    "job_name": "prometheus-vmware",
                    "static_configs": [
                        {
                            "targets": ["localhost:9090"],
                            "labels": {
                                "alias": "prometheus-vmware"
                            }
                        }
                    ]
                }
            ]
        }
    
    def _create_config_with_vcenters(self, vcenters: List[VCenter]) -> dict:
        """Create Prometheus config with vCenter targets"""
        config = {
            "global": {
                "scrape_interval": "60s",
                "evaluation_interval": "60s",
                "scrape_timeout": "55s",
                "external_labels": {
                    "monitor": "datacop-vmware-monitor",
                    "environment": "production"
                }
            },
            "scrape_configs": [
                {
                    "job_name": "prometheus-vmware",
                    "static_configs": [
                        {
                            "targets": ["localhost:9090"],
                            "labels": {
                                "alias": "prometheus-vmware"
                            }
                        }
                    ]
                }
            ]
        }
        
        # Add scrape config for VMware Exporter (config file mode - supports multiple vCenters)
        # Each vCenter has its own section in config.yml (vcenter_{id})
        # Prometheus queries exporter with section parameter to get specific vCenter metrics
        for vcenter in vcenters:
            try:
                section_name = f"vcenter_{vcenter.id}"
                
                # Create scrape config for this vCenter with section parameter
                scrape_config = {
                    "job_name": f"vmware-{vcenter.id}-{vcenter.environment_name.lower().replace(' ', '-')}",
                    "metrics_path": "/metrics",
                    "params": {
                        "section": [section_name]  # Config file section name
                    },
                    "static_configs": [
                        {
                            "targets": [section_name],  # Placeholder target (will be relabeled)
                            "labels": {
                                "vcenter_id": str(vcenter.id),
                                "vcenter_name": vcenter.environment_name,
                                "vcenter_hostname": vcenter.hostname
                            }
                        }
                    ],
                    "relabel_configs": [
                        {
                            # Use section name as __param_section
                            "source_labels": ["__address__"],
                            "target_label": "__param_section"
                        },
                        {
                            # Replace target with exporter address
                            "target_label": "__address__",
                            "replacement": "vmware-exporter:9272"
                        }
                    ],
                    "metric_relabel_configs": [
                        {
                            # Add vcenter_id label to all scraped metrics
                            "target_label": "vcenter_id",
                            "replacement": str(vcenter.id)
                        },
                        {
                            # Add vcenter_name label to all scraped metrics
                            "target_label": "vcenter_name",
                            "replacement": vcenter.environment_name
                        },
                        {
                            # Add vcenter_hostname label to all scraped metrics
                            "target_label": "vcenter_hostname",
                            "replacement": vcenter.hostname
                        }
                    ],
                    "scrape_interval": "120s",  # vCenter için daha uzun interval (2 dakika)
                    "scrape_timeout": "110s"
                }
                
                config["scrape_configs"].append(scrape_config)
                logger.info(f"Added Prometheus scrape config for vCenter: {vcenter.environment_name} ({vcenter.hostname}) with section '{section_name}'")
                
            except Exception as e:
                logger.error(f"Failed to add vCenter {vcenter.environment_name} to Prometheus config: {e}", exc_info=True)
                continue
        
        return config

    def _append_datacop_vcenter_catalog_scrape(self, config: dict) -> None:
        """
        Grafana vCenter şablonu için DB ile uyumlu liste: FastAPI'den Prometheus text formatında metrik scrape et.
        Stale vmware_* / up serilerinden bağımsızdır.
        """
        token = settings.resolved_internal_api_token
        scrape = {
            "job_name": "datacop-vcenter-catalog",
            "metrics_path": "/api/v1/vmperformance/internal/vcenter-metrics",
            "scheme": "http",
            "params": {"token": [token]},
            "static_configs": [{"targets": ["fastapi-backend:8000"]}],
            "scrape_interval": "60s",
            "scrape_timeout": "15s",
            "metric_relabel_configs": [
                {
                    "target_label": DATACOP_CATALOG_REV_LABEL,
                    "replacement": DATACOP_CATALOG_REV_VALUE,
                },
            ],
        }
        config.setdefault("scrape_configs", []).append(scrape)
        logger.info("Added datacop-vcenter-catalog scrape job (DB-backed vCenter list for Grafana)")

    
    def reload_prometheus(self) -> bool:
        """Reload Prometheus configuration via API"""
        try:
            import httpx
            prometheus_url = os.getenv("PROMETHEUS_VMWARE_URL", "http://prometheus-vmware:9090")
            reload_url = f"{prometheus_url}/-/reload"
            
            # Use sync httpx for simplicity (or async if needed)
            import asyncio
            async def reload():
                async with httpx.AsyncClient(timeout=10.0) as client:
                    response = await client.post(reload_url)
                    return response.status_code in [200, 204]
            
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # If loop is already running, we need to use a different approach
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor() as executor:
                        future = executor.submit(asyncio.run, reload())
                        success = future.result()
                else:
                    success = asyncio.run(reload())
            except RuntimeError:
                # No event loop, create one
                success = asyncio.run(reload())
            
            if success:
                logger.info("Prometheus configuration reloaded successfully")
            else:
                logger.warning("Prometheus reload returned non-200 status")
            
            return success
            
        except Exception as e:
            logger.error(f"Failed to reload Prometheus: {e}", exc_info=True)
            return False

    def purge_datacop_vcenter_catalog_series(self) -> bool:
        """
        vCenter CRUD / config güncellemesi sonrası TSDB temizliği (isim değişince eski etiket kalmasın).
        """
        ok = purge_datacop_configured_vcenter_tsdb()
        if ok:
            logger.info(
                "Purged Prometheus TSDB series match[]=datacop_configured_vcenter (stale vcenter_name cleared)"
            )
        return ok
    
    def update_and_reload(self) -> bool:
        """Update Prometheus config, reload, purge removed jobs + stale vcenter_name labels, then catalog metric."""
        if not self.update_prometheus_config():
            return False
        if not self.reload_prometheus():
            return False
        active_names = {
            (vc.environment_name or "").strip()
            for vc in self.vcenter_service.get_all_vcenters(include_inactive=False)
            if (vc.environment_name or "").strip()
        }
        removed = getattr(self, "_removed_vmware_jobs_after_write", set()) or set()
        self.purge_tsdb_for_removed_vmware_jobs(removed)
        self.purge_tsdb_stale_vcenter_name_labels(active_names)
        self.purge_datacop_vcenter_catalog_series()
        return True

