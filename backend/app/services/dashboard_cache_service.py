import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional, List

from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.core.logging import get_logger
from app.core.json_file_settings_defaults import DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES
from app.services.cache_service import get_json_cache, set_json_cache, try_set_lock, delete_json_cache
from app.services.vcenter_service import VCenterService
from app.models.dashboard import VCenterSummary, VCenterAlarmCount, VMPerformanceMetric, VMTopTalker
from app.models.vcenter import VCenter
from app.models.vm import VM

logger = get_logger(__name__)

DASHBOARD_CACHE_MIN_TTL_SECONDS = 300  # 5 minutes minimum


def _get_dashboard_refresh_interval_seconds() -> int:
    """Dashboard refresh interval in seconds (from settings file). TTL should be >= this to avoid empty cache before next refresh."""
    try:
        from app.api.v1.settings.routes import load_settings
        settings = load_settings()
        return int(
            settings.get(
                "dashboard_refresh_interval_minutes",
                DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES,
            )
            * 60
        )
    except Exception:
        return DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES * 60


def _get_dashboard_cache_ttl_seconds() -> int:
    """Keep cache TTL at least as long as dashboard refresh interval."""
    return max(DASHBOARD_CACHE_MIN_TTL_SECONDS, _get_dashboard_refresh_interval_seconds())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _perf_key(hours: int) -> str:
    return f"dashboard:performance:{hours}h"


class DashboardCacheService:
    """Builds and serves cached dashboard data so UI doesn't hit vCenter each time."""

    KEY_TOP_TALKERS = "dashboard:top_talkers"
    KEY_CRITICAL_ALARMS = "dashboard:critical_alarms"
    KEY_SUMMARIES_DB = "dashboard:summaries:db"
    KEY_ALARMS_DB = "dashboard:alarms:db"
    KEY_CONNECTION_STATUSES_DB = "dashboard:connection_statuses:db"

    def __init__(self, db: Session):
        self.db = db
        self.vcenter_service = VCenterService(db)

    def _wrap(self, data: Any) -> Dict[str, Any]:
        return {"generated_at": _now_iso(), "data": data}

    @staticmethod
    def _performance_hours() -> List[int]:
        return [1, 24, 168]

    @staticmethod
    def _common_limits() -> List[int]:
        return [5, 10, 20, 50]

    def invalidate_dashboard_read_caches(
        self,
        include_connection_statuses: bool = True,
        include_materialized_variants: bool = True,
    ) -> None:
        """Delete dashboard Redis keys after sync/update events."""
        keys_to_delete = [
            self.KEY_TOP_TALKERS,
            self.KEY_CRITICAL_ALARMS,
            self.KEY_SUMMARIES_DB,
            self.KEY_ALARMS_DB,
        ]
        keys_to_delete.extend(_perf_key(hours) for hours in self._performance_hours())

        if include_connection_statuses:
            keys_to_delete.append(self.KEY_CONNECTION_STATUSES_DB)

        if include_materialized_variants:
            keys_to_delete.extend(
                f"dashboard:top_talkers:db:{limit}" for limit in self._common_limits()
            )
            keys_to_delete.extend(
                f"dashboard:performance:db:{hours}h:{limit}"
                for hours in self._performance_hours()
                for limit in self._common_limits()
            )

        for key in keys_to_delete:
            delete_json_cache(key)

    def _trigger_async_refresh_once(self, lock_key: str, target) -> bool:
        """Trigger background refresh once using a short cache lock."""
        if not try_set_lock(lock_key, "1", 60):
            return False

        def _run() -> None:
            from app.core.database import SessionLocal
            db = SessionLocal()
            try:
                target(db)
            except Exception as e:
                logger.error(f"Async dashboard refresh failed ({lock_key}): {e}", exc_info=True)
            finally:
                db.close()

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()
        return True

    # Top Talkers (Top 10)
    def refresh_top_talkers(self, limit: int = 10) -> Dict[str, Any]:
        payload = self._wrap(self.vcenter_service.get_top_talkers(limit=limit))
        set_json_cache(self.KEY_TOP_TALKERS, payload, ttl_seconds=_get_dashboard_cache_ttl_seconds())
        return payload

    def get_top_talkers_cached(self, limit: int = 10) -> Dict[str, Any]:
        cached = get_json_cache(self.KEY_TOP_TALKERS)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer data boş array ise refresh et
            if isinstance(data, list) and len(data) > 0:
                return cached
        self.trigger_top_talkers_refresh(limit=limit)
        return self._wrap([])

    # Critical Alarms (Top 5)
    def refresh_critical_alarms(self, limit: int = 5) -> Dict[str, Any]:
        payload = self._wrap(self.vcenter_service.get_critical_alarms(limit=limit))
        set_json_cache(self.KEY_CRITICAL_ALARMS, payload, ttl_seconds=_get_dashboard_cache_ttl_seconds())
        return payload

    def get_critical_alarms_cached(self, limit: int = 5) -> Dict[str, Any]:
        cached = get_json_cache(self.KEY_CRITICAL_ALARMS)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            return cached
        self.trigger_critical_alarms_refresh(limit=limit)
        return self._wrap([])

    # Performance metrics (e.g., 1h / 24h)
    def refresh_performance_metrics(self, hours: int = 1, limit: int = 10) -> Dict[str, Any]:
        payload = self._wrap(
            self.vcenter_service.get_vm_performance_metrics(hours=hours, limit=limit)
        )
        set_json_cache(_perf_key(hours), payload, ttl_seconds=_get_dashboard_cache_ttl_seconds())
        return payload

    def get_performance_metrics_cached(self, hours: int = 1, limit: int = 10) -> Dict[str, Any]:
        cached = get_json_cache(_perf_key(hours))
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer data boş array ise refresh et
            if isinstance(data, list) and len(data) > 0:
                return cached
        self.trigger_performance_metrics_refresh(hours=hours, limit=limit)
        return self._wrap([])

    def trigger_summaries_refresh(self) -> bool:
        return self._trigger_async_refresh_once(
            "dashboard:summaries:refresh_lock",
            lambda db: DashboardCacheService(db).refresh_summaries_to_db(),
        )

    def trigger_alarm_counts_refresh(self) -> bool:
        return self._trigger_async_refresh_once(
            "dashboard:alarms:refresh_lock",
            lambda db: DashboardCacheService(db).refresh_alarm_counts_to_db(),
        )

    def trigger_critical_alarms_refresh(self, limit: int = 5) -> bool:
        return self._trigger_async_refresh_once(
            f"dashboard:critical_alarms:refresh_lock:{limit}",
            lambda db: DashboardCacheService(db).refresh_critical_alarms(limit=limit),
        )

    def trigger_top_talkers_refresh(self, limit: int = 10) -> bool:
        return self._trigger_async_refresh_once(
            f"dashboard:top_talkers:refresh_lock:{limit}",
            lambda db: DashboardCacheService(db).refresh_top_talkers_to_db(limit=limit),
        )

    def trigger_performance_metrics_refresh(self, hours: int = 1, limit: int = 10) -> bool:
        return self._trigger_async_refresh_once(
            f"dashboard:performance:refresh_lock:{hours}:{limit}",
            lambda db: DashboardCacheService(db).refresh_performance_metrics_to_db(hours=hours, limit=limit),
        )

    # ========== DB-based methods (for Dashboard) ==========
    
    def refresh_summaries_to_db(self) -> None:
        """vCenter summaries'i vCenter'dan çekip DB'ye yaz
        
        CRITICAL: Her vCenter için ayrı try-catch ile izole edilmiş.
        Bir vCenter'da hata olsa bile diğerleri işlenir.
        """
        try:
            vcenters = self.vcenter_service.get_all_vcenters()
        except Exception as e:
            # DB query hatası - log'la ve devam et
            logger.error(f"get_all_vcenters failed in refresh_summaries_to_db: {e}", exc_info=True)
            return
        
        for vcenter in vcenters:
            if not self.vcenter_service._vcenter_still_exists(vcenter.id):
                continue  # refresh sürerken silinen vCenter
            try:
                summary_data = self.vcenter_service.get_summary(vcenter)
                if summary_data is None:
                    continue
                
                # DB'de var mı kontrol et
                db_summary = self.db.query(VCenterSummary).filter(
                    VCenterSummary.vcenter_id == vcenter.id
                ).first()
                
                if db_summary:
                    # Update existing
                    cpu = summary_data.get("cpu", {})
                    mem = summary_data.get("memory", {})
                    sto = summary_data.get("storage", {})
                    vms = summary_data.get("vms", {})
                    hosts = summary_data.get("hosts", {})
                    
                    db_summary.cpu_total_ghz = cpu.get("total_ghz")
                    db_summary.cpu_used_ghz = cpu.get("used_ghz")
                    db_summary.cpu_free_ghz = cpu.get("free_ghz")
                    db_summary.memory_total_gb = mem.get("total_gb")
                    db_summary.memory_used_gb = mem.get("used_gb")
                    db_summary.memory_free_gb = mem.get("free_gb")
                    db_summary.storage_total_tb = sto.get("total_tb")
                    db_summary.storage_used_tb = sto.get("used_tb")
                    db_summary.storage_free_tb = sto.get("free_tb")
                    db_summary.vms_total = vms.get("total", 0)
                    db_summary.vms_powered_on = vms.get("powered_on", 0)
                    db_summary.vms_powered_off = vms.get("powered_off", 0)
                    db_summary.vms_suspended = vms.get("suspended", 0)
                    db_summary.hosts_total = hosts.get("total", 0)
                    db_summary.hosts_connected = hosts.get("connected", 0)
                    db_summary.hosts_disconnected = hosts.get("disconnected", 0)
                    db_summary.hosts_maintenance = hosts.get("maintenance", 0)
                    db_summary.hosts_inventory = {
                        "powered_on": hosts.get("powered_on"),
                        "powered_off": hosts.get("powered_off"),
                        "standby": hosts.get("standby"),
                        "items": hosts.get("items"),
                    }
                else:
                    # Create new
                    cpu = summary_data.get("cpu", {})
                    mem = summary_data.get("memory", {})
                    sto = summary_data.get("storage", {})
                    vms = summary_data.get("vms", {})
                    hosts = summary_data.get("hosts", {})
                    
                    db_summary = VCenterSummary(
                        vcenter_id=vcenter.id,
                        cpu_total_ghz=cpu.get("total_ghz"),
                        cpu_used_ghz=cpu.get("used_ghz"),
                        cpu_free_ghz=cpu.get("free_ghz"),
                        memory_total_gb=mem.get("total_gb"),
                        memory_used_gb=mem.get("used_gb"),
                        memory_free_gb=mem.get("free_gb"),
                        storage_total_tb=sto.get("total_tb"),
                        storage_used_tb=sto.get("used_tb"),
                        storage_free_tb=sto.get("free_tb"),
                        vms_total=vms.get("total", 0),
                        vms_powered_on=vms.get("powered_on", 0),
                        vms_powered_off=vms.get("powered_off", 0),
                        vms_suspended=vms.get("suspended", 0),
                        hosts_total=hosts.get("total", 0),
                        hosts_connected=hosts.get("connected", 0),
                        hosts_disconnected=hosts.get("disconnected", 0),
                        hosts_maintenance=hosts.get("maintenance", 0),
                        hosts_inventory={
                            "powered_on": hosts.get("powered_on"),
                            "powered_off": hosts.get("powered_off"),
                            "standby": hosts.get("standby"),
                            "items": hosts.get("items"),
                        },
                    )
                    self.db.add(db_summary)
                
                self.db.commit()
            except Exception as e:
                # CRITICAL: Bir vCenter'da hata olsa bile diğerlerine devam et
                logger.error(f"refresh_summaries_to_db failed for vcenter {vcenter.id}: {e}", exc_info=True)
                try:
                    self.db.rollback()
                except Exception as rollback_error:
                    logger.error(f"Rollback failed for vcenter {vcenter.id}: {rollback_error}", exc_info=True)
                # Diğer vCenter'lara devam et
                continue
    
    def get_summaries_from_db(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """DB'den summaries oku (cache ile)"""
        cache_key = self.KEY_SUMMARIES_DB
        
        # Force refresh isteniyorsa cache'i bypass et
        if not force_refresh:
            cached = get_json_cache(cache_key)
            if cached and isinstance(cached, dict) and cached.get("data") is not None:
                data = cached.get("data", [])
                # Cache'de boş array varsa DB'den oku (cache yanlış olabilir)
                if isinstance(data, list) and len(data) > 0:
                    return data
        
        summaries = []
        db_summaries = self.db.query(VCenterSummary).join(VCenter).all()
        
        for db_summary in db_summaries:
            vcenter = db_summary.vcenter
            inv = db_summary.hosts_inventory or {}
            host_block = {
                "total": db_summary.hosts_total,
                "connected": db_summary.hosts_connected,
                "disconnected": db_summary.hosts_disconnected,
                "maintenance": db_summary.hosts_maintenance,
            }
            if inv.get("powered_on") is not None:
                host_block["powered_on"] = inv.get("powered_on")
            if inv.get("powered_off") is not None:
                host_block["powered_off"] = inv.get("powered_off")
            if inv.get("standby") is not None:
                host_block["standby"] = inv.get("standby")
            if inv.get("items"):
                host_block["items"] = inv.get("items")
            summaries.append({
                "id": vcenter.id,
                "environment_name": vcenter.environment_name,
                "hostname": vcenter.hostname,
                "summary": {
                    "cpu": {
                        "total_ghz": db_summary.cpu_total_ghz,
                        "used_ghz": db_summary.cpu_used_ghz,
                        "free_ghz": db_summary.cpu_free_ghz,
                    },
                    "memory": {
                        "total_gb": db_summary.memory_total_gb,
                        "used_gb": db_summary.memory_used_gb,
                        "free_gb": db_summary.memory_free_gb,
                    },
                    "storage": {
                        "total_tb": db_summary.storage_total_tb,
                        "used_tb": db_summary.storage_used_tb,
                        "free_tb": db_summary.storage_free_tb,
                    },
                    "vms": {
                        "total": db_summary.vms_total,
                        "powered_on": db_summary.vms_powered_on,
                        "powered_off": db_summary.vms_powered_off,
                        "suspended": db_summary.vms_suspended,
                    },
                    "hosts": host_block,
                }
            })
        
        # DB'de veri yoksa boş liste döndür
        # Refresh sadece Celery periodic task ile yapılır, API endpoint'te ASLA
        if len(summaries) == 0:
            logger.info("DB'de vCenter summary kaydı yok - Celery task ile doldurulacak")
        
        # Cache'e yaz
        payload = self._wrap(summaries)
        set_json_cache(cache_key, payload, ttl_seconds=_get_dashboard_cache_ttl_seconds())
        
        return summaries
    
    def refresh_alarm_counts_to_db(self) -> None:
        """Alarm sayılarını vCenter'dan çekip DB'ye yaz
        
        CRITICAL: Exception durumunda bile çalışmaya devam etmeli.
        vCenter hatası uygulamayı etkilememeli.
        """
        try:
            alarms = self.vcenter_service.get_all_alarms()
        except Exception as e:
            # get_all_alarms hatası - log'la ve devam et
            logger.error(f"get_all_alarms failed in refresh_alarm_counts_to_db: {e}", exc_info=True)
            return
        
        for alarm_data in alarms:
            try:
                vcenter_id = alarm_data.get("vcenter_id")
                if not vcenter_id:
                    continue
                
                db_alarm = self.db.query(VCenterAlarmCount).filter(
                    VCenterAlarmCount.vcenter_id == vcenter_id
                ).first()
                
                if db_alarm:
                    db_alarm.critical_count = alarm_data.get("critical", 0)
                    db_alarm.warning_count = alarm_data.get("warning", 0)
                    db_alarm.info_count = alarm_data.get("info", 0)
                else:
                    db_alarm = VCenterAlarmCount(
                        vcenter_id=vcenter_id,
                        critical_count=alarm_data.get("critical", 0),
                        warning_count=alarm_data.get("warning", 0),
                        info_count=alarm_data.get("info", 0),
                    )
                    self.db.add(db_alarm)
                
                self.db.commit()
            except Exception as e:
                # CRITICAL: Bir alarm kaydında hata olsa bile diğerlerine devam et
                logger.error(f"refresh_alarm_counts_to_db failed for vcenter {alarm_data.get('vcenter_id')}: {e}", exc_info=True)
                try:
                    self.db.rollback()
                except Exception as rollback_error:
                    logger.error(f"Rollback failed in refresh_alarm_counts_to_db: {rollback_error}", exc_info=True)
                # Diğer alarm kayıtlarına devam et
                continue
    
    def get_alarm_counts_from_db(self) -> List[Dict[str, Any]]:
        """DB'den alarm sayılarını oku (cache ile)
        
        CRITICAL: Cache'deki veriler ne olursa olsun (tüm alarm'lar 0 bile olsa)
        direkt döndür. Refresh sadece Celery periodic task ile yapılır.
        """
        cache_key = self.KEY_ALARMS_DB
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            # Cache ne diyorsa döndür - tüm alarmlar 0 bile olsa
            return cached.get("data", [])
        
        alarms = []
        db_alarms = self.db.query(VCenterAlarmCount).join(VCenter).all()
        
        # DB'de veri yoksa boş liste döndür (otomatik refresh yapılmaz)
        # Refresh sadece Celery periodic task ile yapılır
        if len(db_alarms) == 0:
            logger.info("DB'de alarm sayısı kaydı yok - Celery task ile doldurulacak")
        
        for db_alarm in db_alarms:
            vcenter = db_alarm.vcenter
            alarms.append({
                "vcenter_id": vcenter.id,
                "vcenter_name": vcenter.environment_name or vcenter.hostname,
                "critical": db_alarm.critical_count,
                "warning": db_alarm.warning_count,
                "info": db_alarm.info_count,
            })
        
        # Cache'e yaz
        payload = self._wrap(alarms)
        set_json_cache(cache_key, payload, ttl_seconds=_get_dashboard_cache_ttl_seconds())
        
        return alarms
    
    def refresh_connection_statuses_to_db(self) -> None:
        """Connection statuses'i vCenter'dan çekip DB'ye yaz (aslında DB'ye yazmıyoruz, sadece cache'e)
        
        CRITICAL: Exception durumunda bile çalışmaya devam etmeli.
        vCenter hatası uygulamayı etkilememeli.
        """
        ttl = _get_dashboard_refresh_interval_seconds()  # >= dashboard refresh interval to avoid "Durum bilinmiyor"
        try:
            statuses = self.vcenter_service.get_connection_statuses()
            # Uzun refresh sırasında silinen vCenter'lar cache'e geri yazılmasın
            live_ids = {row[0] for row in self.db.query(VCenter.id).all()}
            statuses = [st for st in (statuses or []) if st.get("vcenter_id") in live_ids]
            cache_key = self.KEY_CONNECTION_STATUSES_DB
            payload = self._wrap(statuses if statuses else [])
            set_json_cache(cache_key, payload, ttl_seconds=ttl)
        except Exception as e:
            # CRITICAL: Exception durumunda bile çalışmaya devam et
            logger.error(f"refresh_connection_statuses_to_db failed: {e}", exc_info=True)
            # Boş liste cache'e yaz - frontend mevcut state'i korur
            try:
                cache_key = self.KEY_CONNECTION_STATUSES_DB
                payload = self._wrap([])
                set_json_cache(cache_key, payload, ttl_seconds=ttl)
            except Exception as cache_error:
                logger.error(f"Failed to write empty connection statuses to cache: {cache_error}", exc_info=True)
    
    def get_connection_statuses_from_db(self) -> List[Dict[str, Any]]:
        """DB'den connection statuses oku (cache'ten)
        
        CRITICAL: Cache'deki veriler ne olursa olsun (tüm vCenter'lar disconnected bile olsa)
        direkt döndür. Yeniden bağlanma denemesi ASLA bu endpoint'te senkron yapılmaz.
        
        Cache boşsa: Fallback döndür + tek seferlik arka planda refresh tetikle (lock ile).
        Böylece ilk açılışta "Durum bilinmiyor" kısa süre sonra veya Retry ile düzelir.
        """
        cache_key = self.KEY_CONNECTION_STATUSES_DB
        lock_key = "dashboard:connection_statuses:refresh_lock"
        lock_ttl_seconds = 60  # Aynı anda birden fazla refresh önlenir

        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            return cached.get("data", [])

        # Cache boş - fallback oluştur ve (lock alınabiliyorsa) arka planda refresh tetikle
        def _refresh_in_background() -> None:
            from app.core.database import SessionLocal
            db = SessionLocal()
            try:
                DashboardCacheService(db).refresh_connection_statuses_to_db()
                logger.info("Connection status cache populated by lazy refresh")
            except Exception as e:
                logger.error(f"Lazy refresh_connection_statuses_to_db failed: {e}", exc_info=True)
            finally:
                db.close()

        if try_set_lock(lock_key, "1", lock_ttl_seconds):
            thread = threading.Thread(target=_refresh_in_background, daemon=True)
            thread.start()

        # Fallback: DB'den vCenter listesi, connected=False, status="Durum bilinmiyor"
        try:
            from app.repositories.vcenter_repository import VCenterRepository
            vcenter_repo = VCenterRepository(self.db)
            vcenters = vcenter_repo.get_all(include_inactive=False)
            statuses = []
            for vc in vcenters:
                statuses.append({
                    "vcenter_id": vc.id,
                    "vcenter_name": vc.environment_name or vc.hostname or "Unknown",
                    "hostname": vc.hostname or "Unknown",
                    "connected": False,
                    "status": "Durum bilinmiyor",
                    "version": None,
                })
            if statuses:
                payload = self._wrap(statuses)
                set_json_cache(cache_key, payload, ttl_seconds=_get_dashboard_refresh_interval_seconds())
            return statuses
        except Exception as e:
            logger.error(f"Failed to get vCenters from DB for fallback statuses: {e}", exc_info=True)
            return []
    
    def refresh_top_talkers_to_db(self, limit: int = 10) -> None:
        """Top talkers'ı vCenter'dan çekip DB'ye yaz
        
        CRITICAL: Exception durumunda bile çalışmaya devam etmeli.
        vCenter hatası uygulamayı etkilememeli.
        """
        try:
            talkers = self.vcenter_service.get_top_talkers(limit=limit * 2)  # Daha fazla al, sonra limit uygula
        except Exception as e:
            # get_top_talkers hatası - log'la ve devam et
            logger.error(f"get_top_talkers failed in refresh_top_talkers_to_db: {e}", exc_info=True)
            return
        
        try:
            # Eski kayıtları sil
            self.db.query(VMTopTalker).delete()
            self.db.commit()
        except Exception as e:
            logger.error(f"Failed to delete old top talkers: {e}", exc_info=True)
            try:
                self.db.rollback()
            except Exception:
                pass
            return
        
        # Yeni kayıtları ekle
        for talker_data in talkers[:limit]:
            try:
                vm_id_str = talker_data.get("vm_id")
                vcenter_id = talker_data.get("vcenter_id")
                if not vm_id_str:
                    continue
                
                # VM ID'yi bul (vm_id string olarak saklanıyor)
                # Çoklu vCenter desteği için vcenter_id ile birlikte filtrele
                if vcenter_id:
                    vm = self.db.query(VM).filter(
                        VM.vm_id == vm_id_str,
                        VM.vcenter_id == vcenter_id
                    ).first()
                else:
                    # Fallback: Eğer vcenter_id yoksa eski yöntem (backward compatibility)
                    vm = self.db.query(VM).filter(VM.vm_id == vm_id_str).first()
                if not vm:
                    continue
                
                db_talker = VMTopTalker(
                    vm_id=vm.id,
                    vcenter_id=talker_data.get("vcenter_id"),
                    cpu_usage_mhz=talker_data.get("cpu_usage_mhz"),
                    cpu_allocated_mhz=talker_data.get("cpu_allocated_mhz"),
                    cpu_percent=talker_data.get("cpu_percent"),
                    memory_usage_mb=talker_data.get("memory_usage_mb"),
                    memory_allocated_mb=talker_data.get("memory_allocated_mb"),
                    memory_percent=talker_data.get("memory_percent"),
                    disk_usage_gb=talker_data.get("disk_usage_gb"),
                    disk_allocated_gb=talker_data.get("disk_allocated_gb"),
                    disk_percent=talker_data.get("disk_percent"),
                    network_received_mbps=talker_data.get("network_received_mbps"),
                    network_transmitted_mbps=talker_data.get("network_transmitted_mbps"),
                    total_score=talker_data.get("total_score"),
                )
                self.db.add(db_talker)
            except Exception as e:
                # CRITICAL: Bir talker kaydında hata olsa bile diğerlerine devam et
                logger.error(f"refresh_top_talkers_to_db failed for talker: {e}", exc_info=True)
                continue
        
        try:
            self.db.commit()
        except Exception as e:
            logger.error(f"Failed to commit top talkers: {e}", exc_info=True)
            try:
                self.db.rollback()
            except Exception:
                pass
    
    def get_top_talkers_from_db(self, limit: int = 10) -> List[Dict[str, Any]]:
        """DB'den top talkers oku (cache ile)"""
        cache_key = f"dashboard:top_talkers:db:{limit}"
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer cache'de veri varsa dön
            if isinstance(data, list) and len(data) > 0:
                return data
        
        talkers = []
        db_talkers = self.db.query(VMTopTalker).join(VM).join(VCenter).order_by(
            desc(VMTopTalker.total_score)
        ).limit(limit).all()
        
        for db_talker in db_talkers:
            vm = db_talker.vm
            vcenter = db_talker.vcenter
            talkers.append({
                "vm_id": vm.vm_id,
                "vm_name": vm.name,
                "vcenter_id": vcenter.id,
                "vcenter_name": vcenter.environment_name or vcenter.hostname,
                "cpu_usage_mhz": db_talker.cpu_usage_mhz,
                "cpu_allocated_mhz": db_talker.cpu_allocated_mhz,
                "cpu_percent": db_talker.cpu_percent,
                "memory_usage_mb": db_talker.memory_usage_mb,
                "memory_allocated_mb": db_talker.memory_allocated_mb,
                "memory_percent": db_talker.memory_percent,
                "disk_usage_gb": db_talker.disk_usage_gb,
                "disk_allocated_gb": db_talker.disk_allocated_gb,
                "disk_percent": db_talker.disk_percent,
                "network_received_mbps": db_talker.network_received_mbps,
                "network_transmitted_mbps": db_talker.network_transmitted_mbps,
                "total_score": db_talker.total_score,
            })
        
        # DB'de veri yoksa boş liste döndür
        # Refresh sadece Celery periodic task ile yapılır, API endpoint'te ASLA
        # Eski mantık: DB boşsa canlı vCenter'dan çek → uygulama kilitleniyor
        if len(talkers) == 0:
            logger.info("DB'de top talkers kaydı yok - Celery task ile doldurulacak")
        
        # Cache'e yaz
        payload = self._wrap(talkers)
        set_json_cache(cache_key, payload, ttl_seconds=_get_dashboard_cache_ttl_seconds())
        
        return talkers
    
    def refresh_performance_metrics_to_db(self, hours: int = 1, limit: int = 10) -> None:
        """Performance metrics'i vCenter'dan çekip DB'ye yaz
        
        CRITICAL: Exception durumunda bile çalışmaya devam etmeli.
        vCenter hatası uygulamayı etkilememeli.
        """
        try:
            metrics = self.vcenter_service.get_vm_performance_metrics(hours=hours, limit=limit * 2)
        except Exception as e:
            # get_vm_performance_metrics hatası - log'la ve devam et
            logger.error(f"get_vm_performance_metrics failed in refresh_performance_metrics_to_db: {e}", exc_info=True)
            return
        
        try:
            # Eski kayıtları sil (aynı hours için)
            self.db.query(VMPerformanceMetric).filter(
                VMPerformanceMetric.hours == hours
            ).delete()
            self.db.commit()
        except Exception as e:
            logger.error(f"Failed to delete old performance metrics: {e}", exc_info=True)
            try:
                self.db.rollback()
            except Exception:
                pass
            return
        
        # Yeni kayıtları ekle
        for metric_data in metrics[:limit]:
            try:
                vm_id_str = metric_data.get("vm_id")
                vcenter_id = metric_data.get("vcenter_id")
                if not vm_id_str:
                    continue
                
                # VM ID'yi bul
                # Çoklu vCenter desteği için vcenter_id ile birlikte filtrele
                if vcenter_id:
                    vm = self.db.query(VM).filter(
                        VM.vm_id == vm_id_str,
                        VM.vcenter_id == vcenter_id
                    ).first()
                else:
                    # Fallback: Eğer vcenter_id yoksa eski yöntem (backward compatibility)
                    vm = self.db.query(VM).filter(VM.vm_id == vm_id_str).first()
                if not vm:
                    continue
                
                db_metric = VMPerformanceMetric(
                    vm_id=vm.id,
                    vcenter_id=metric_data.get("vcenter_id"),
                    hours=hours,
                    cpu_percent=metric_data.get("cpu_percent"),
                    memory_percent=metric_data.get("memory_percent"),
                    network_mbps=metric_data.get("network_mbps"),
                    total_score=metric_data.get("max_usage_percent") or metric_data.get("total_score"),
                )
                self.db.add(db_metric)
            except Exception as e:
                # CRITICAL: Bir metric kaydında hata olsa bile diğerlerine devam et
                logger.error(f"refresh_performance_metrics_to_db failed for metric: {e}", exc_info=True)
                continue
        
        try:
            self.db.commit()
        except Exception as e:
            logger.error(f"Failed to commit performance metrics: {e}", exc_info=True)
            try:
                self.db.rollback()
            except Exception:
                pass
    
    def get_performance_metrics_from_db(self, hours: int = 1, limit: int = 10) -> List[Dict[str, Any]]:
        """DB'den performance metrics oku (cache ile)"""
        cache_key = f"dashboard:performance:db:{hours}h:{limit}"
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer cache'de veri varsa dön
            if isinstance(data, list) and len(data) > 0:
                return data
        
        metrics = []
        db_metrics = self.db.query(VMPerformanceMetric).join(VM).join(VCenter).filter(
            VMPerformanceMetric.hours == hours
        ).order_by(desc(VMPerformanceMetric.total_score)).limit(limit).all()
        
        for db_metric in db_metrics:
            vm = db_metric.vm
            vcenter = db_metric.vcenter
            metrics.append({
                "vm_id": vm.vm_id,
                "vm_name": vm.name,
                "vcenter_id": vcenter.id,
                "vcenter_name": vcenter.environment_name or vcenter.hostname,
                "cpu_percent": db_metric.cpu_percent,
                "memory_percent": db_metric.memory_percent,
                "network_mbps": db_metric.network_mbps,
            })
        
        # DB'de veri yoksa boş liste döndür
        # Refresh sadece Celery periodic task ile yapılır, API endpoint'te ASLA
        if len(metrics) == 0:
            logger.info(f"DB'de performance metrics kaydı yok (hours={hours}) - Celery task ile doldurulacak")
        
        # Cache'e yaz
        payload = self._wrap(metrics)
        set_json_cache(cache_key, payload, ttl_seconds=_get_dashboard_cache_ttl_seconds())
        
        return metrics


def refresh_all_dashboard_caches(db: Session) -> Dict[str, Any]:
    """Refresh all dashboard caches and return payloads."""
    svc = DashboardCacheService(db)
    results: Dict[str, Any] = {}
    try:
        results["top_talkers"] = svc.refresh_top_talkers(limit=10)
    except Exception as e:
        logger.error(f"refresh_top_talkers failed: {e}", exc_info=True)
    try:
        results["critical_alarms"] = svc.refresh_critical_alarms(limit=5)
    except Exception as e:
        logger.error(f"refresh_critical_alarms failed: {e}", exc_info=True)
    try:
        # Refresh 1h, 24h, and 168h (1 week) to serve dashboard buttons
        results["performance_1h"] = svc.refresh_performance_metrics(hours=1, limit=10)
        results["performance_24h"] = svc.refresh_performance_metrics(hours=24, limit=10)
        results["performance_168h"] = svc.refresh_performance_metrics(hours=168, limit=10)
    except Exception as e:
        logger.error(f"refresh_performance_metrics failed: {e}", exc_info=True)
    return results





