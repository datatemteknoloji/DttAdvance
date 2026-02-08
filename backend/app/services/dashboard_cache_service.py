from datetime import datetime, timezone
from typing import Any, Dict, Optional, List

from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.core.logging import get_logger
from app.services.cache_service import get_json_cache, set_json_cache
from app.services.vcenter_service import VCenterService
from app.models.dashboard import VCenterSummary, VCenterAlarmCount, VMPerformanceMetric, VMTopTalker
from app.models.vcenter import VCenter
from app.models.vm import VM

logger = get_logger(__name__)

DASHBOARD_CACHE_TTL = 300  # 5 minutes (for DB read caching)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _perf_key(hours: int) -> str:
    return f"dashboard:performance:{hours}h"


class DashboardCacheService:
    """Builds and serves cached dashboard data so UI doesn't hit vCenter each time."""

    KEY_TOP_TALKERS = "dashboard:top_talkers"
    KEY_CRITICAL_ALARMS = "dashboard:critical_alarms"

    def __init__(self, db: Session):
        self.db = db
        self.vcenter_service = VCenterService(db)

    def _wrap(self, data: Any) -> Dict[str, Any]:
        return {"generated_at": _now_iso(), "data": data}

    # Top Talkers (Top 10)
    def refresh_top_talkers(self, limit: int = 10) -> Dict[str, Any]:
        payload = self._wrap(self.vcenter_service.get_top_talkers(limit=limit))
        set_json_cache(self.KEY_TOP_TALKERS, payload, ttl_seconds=DASHBOARD_CACHE_TTL)
        return payload

    def get_top_talkers_cached(self, limit: int = 10) -> Dict[str, Any]:
        cached = get_json_cache(self.KEY_TOP_TALKERS)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer data boş array ise refresh et
            if isinstance(data, list) and len(data) > 0:
                return cached
        return self.refresh_top_talkers(limit=limit)

    # Critical Alarms (Top 5)
    def refresh_critical_alarms(self, limit: int = 5) -> Dict[str, Any]:
        payload = self._wrap(self.vcenter_service.get_critical_alarms(limit=limit))
        set_json_cache(self.KEY_CRITICAL_ALARMS, payload, ttl_seconds=DASHBOARD_CACHE_TTL)
        return payload

    def get_critical_alarms_cached(self, limit: int = 5) -> Dict[str, Any]:
        cached = get_json_cache(self.KEY_CRITICAL_ALARMS)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            return cached
        return self.refresh_critical_alarms(limit=limit)

    # Performance metrics (e.g., 1h / 24h)
    def refresh_performance_metrics(self, hours: int = 1, limit: int = 10) -> Dict[str, Any]:
        payload = self._wrap(
            self.vcenter_service.get_vm_performance_metrics(hours=hours, limit=limit)
        )
        set_json_cache(_perf_key(hours), payload, ttl_seconds=DASHBOARD_CACHE_TTL)
        return payload

    def get_performance_metrics_cached(self, hours: int = 1, limit: int = 10) -> Dict[str, Any]:
        cached = get_json_cache(_perf_key(hours))
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer data boş array ise refresh et
            if isinstance(data, list) and len(data) > 0:
                return cached
        return self.refresh_performance_metrics(hours=hours, limit=limit)

    # ========== DB-based methods (for Dashboard) ==========
    
    def refresh_summaries_to_db(self) -> None:
        """vCenter summaries'i vCenter'dan çekip DB'ye yaz"""
        vcenters = self.vcenter_service.get_all_vcenters()
        
        for vcenter in vcenters:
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
                    )
                    self.db.add(db_summary)
                
                self.db.commit()
            except Exception as e:
                logger.error(f"refresh_summaries_to_db failed for vcenter {vcenter.id}: {e}", exc_info=True)
                self.db.rollback()
    
    def get_summaries_from_db(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """DB'den summaries oku (cache ile)"""
        cache_key = "dashboard:summaries:db"
        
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
                    "hosts": {
                        "total": db_summary.hosts_total,
                        "connected": db_summary.hosts_connected,
                        "disconnected": db_summary.hosts_disconnected,
                        "maintenance": db_summary.hosts_maintenance,
                    },
                }
            })
        
        # Eğer DB'de veri yoksa ve vCenter'lar varsa, otomatik refresh yap
        if len(summaries) == 0:
            vcenters = self.vcenter_service.get_all_vcenters()
            if len(vcenters) > 0:
                logger.info("DB'de vCenter summary kaydı yok ama vCenter'lar var, otomatik refresh yapılıyor...")
                try:
                    self.refresh_summaries_to_db()
                    # Refresh sonrası tekrar oku
                    db_summaries = self.db.query(VCenterSummary).join(VCenter).all()
                    
                    for db_summary in db_summaries:
                        vcenter = db_summary.vcenter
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
                                "hosts": {
                                    "total": db_summary.hosts_total,
                                    "connected": db_summary.hosts_connected,
                                    "disconnected": db_summary.hosts_disconnected,
                                    "maintenance": db_summary.hosts_maintenance,
                                },
                            }
                        })
                except Exception as e:
                    logger.error(f"Auto-refresh summaries failed: {e}", exc_info=True)
        
        # Cache'e yaz
        payload = self._wrap(summaries)
        set_json_cache(cache_key, payload, ttl_seconds=DASHBOARD_CACHE_TTL)
        
        return summaries
    
    def refresh_alarm_counts_to_db(self) -> None:
        """Alarm sayılarını vCenter'dan çekip DB'ye yaz"""
        alarms = self.vcenter_service.get_all_alarms()
        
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
                logger.error(f"refresh_alarm_counts_to_db failed: {e}", exc_info=True)
                self.db.rollback()
    
    def get_alarm_counts_from_db(self) -> List[Dict[str, Any]]:
        """DB'den alarm sayılarını oku (cache ile)"""
        cache_key = "dashboard:alarms:db"
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer cache'deki tüm alarm sayıları 0 ise, DB'den refresh et
            # (Bu, cache'de eski/boş data olduğunu gösterir)
            all_zero = all(
                alarm.get("critical", 0) == 0 and 
                alarm.get("warning", 0) == 0 and 
                alarm.get("info", 0) == 0
                for alarm in data
            )
            if not all_zero or len(data) == 0:
                return data
        
        alarms = []
        db_alarms = self.db.query(VCenterAlarmCount).join(VCenter).all()
        
        # Eğer DB'de alarm sayısı kaydı yoksa ama vCenter'lar varsa, otomatik refresh yap
        vcenters = self.vcenter_service.get_all_vcenters()
        if len(db_alarms) == 0 and len(vcenters) > 0:
            logger.info("DB'de alarm sayısı kaydı yok ama vCenter'lar var, otomatik refresh yapılıyor...")
            try:
                self.refresh_alarm_counts_to_db()
                # Refresh sonrası tekrar oku
                db_alarms = self.db.query(VCenterAlarmCount).join(VCenter).all()
            except Exception as e:
                logger.error(f"Auto-refresh alarm counts failed: {e}", exc_info=True)
        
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
        set_json_cache(cache_key, payload, ttl_seconds=DASHBOARD_CACHE_TTL)
        
        return alarms
    
    def refresh_connection_statuses_to_db(self) -> None:
        """Connection statuses'i vCenter'dan çekip DB'ye yaz (aslında DB'ye yazmıyoruz, sadece cache'e)"""
        # Connection statuses için DB tablosu yok, sadece cache kullanıyoruz
        # Ama refresh fonksiyonu ekleyelim ki Celery beat çağırabilsin
        statuses = self.vcenter_service.get_connection_statuses()
        cache_key = "dashboard:connection_statuses:db"
        payload = self._wrap(statuses)
        set_json_cache(cache_key, payload, ttl_seconds=600)  # 10 minutes
    
    def get_connection_statuses_from_db(self) -> List[Dict[str, Any]]:
        """DB'den connection statuses oku (cache'ten)"""
        cache_key = "dashboard:connection_statuses:db"
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            data = cached.get("data", [])
            # Eğer cache'deki tüm vCenter'lar disconnected ise, refresh et
            # (Bu, cache'de eski/yanlış data olduğunu gösterir)
            all_disconnected = all(
                not status.get("connected", False)
                for status in data
            )
            if not all_disconnected or len(data) == 0:
                return data
        
        # Cache yoksa veya tüm vCenter'lar disconnected ise refresh et
        self.refresh_connection_statuses_to_db()
        cached = get_json_cache(cache_key)
        if cached and isinstance(cached, dict) and cached.get("data") is not None:
            return cached.get("data", [])
        
        return []
    
    def refresh_top_talkers_to_db(self, limit: int = 10) -> None:
        """Top talkers'ı vCenter'dan çekip DB'ye yaz"""
        talkers = self.vcenter_service.get_top_talkers(limit=limit * 2)  # Daha fazla al, sonra limit uygula
        
        # Eski kayıtları sil
        self.db.query(VMTopTalker).delete()
        self.db.commit()
        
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
                logger.error(f"refresh_top_talkers_to_db failed: {e}", exc_info=True)
        
        self.db.commit()
    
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
        
        # Eğer DB'de veri yoksa ve vCenter'lar varsa, otomatik refresh yap
        if len(talkers) == 0:
            vcenters = self.vcenter_service.get_all_vcenters()
            if len(vcenters) > 0:
                logger.info("DB'de top talkers kaydı yok ama vCenter'lar var, otomatik refresh yapılıyor...")
                try:
                    self.refresh_top_talkers_to_db(limit=limit)
                    # Refresh sonrası tekrar oku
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
                except Exception as e:
                    logger.error(f"Auto-refresh top talkers failed: {e}", exc_info=True)
        
        # Cache'e yaz
        payload = self._wrap(talkers)
        set_json_cache(cache_key, payload, ttl_seconds=DASHBOARD_CACHE_TTL)
        
        return talkers
    
    def refresh_performance_metrics_to_db(self, hours: int = 1, limit: int = 10) -> None:
        """Performance metrics'i vCenter'dan çekip DB'ye yaz"""
        metrics = self.vcenter_service.get_vm_performance_metrics(hours=hours, limit=limit * 2)
        
        # Eski kayıtları sil (aynı hours için)
        self.db.query(VMPerformanceMetric).filter(
            VMPerformanceMetric.hours == hours
        ).delete()
        self.db.commit()
        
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
                logger.error(f"refresh_performance_metrics_to_db failed: {e}", exc_info=True)
        
        self.db.commit()
    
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
        
        # Eğer DB'de veri yoksa ve vCenter'lar varsa, otomatik refresh yap
        if len(metrics) == 0:
            vcenters = self.vcenter_service.get_all_vcenters()
            if len(vcenters) > 0:
                logger.info(f"DB'de performance metrics kaydı yok (hours={hours}) ama vCenter'lar var, otomatik refresh yapılıyor...")
                try:
                    self.refresh_performance_metrics_to_db(hours=hours, limit=limit)
                    # Refresh sonrası tekrar oku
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
                except Exception as e:
                    logger.error(f"Auto-refresh performance metrics failed (hours={hours}): {e}", exc_info=True)
        
        # Cache'e yaz
        payload = self._wrap(metrics)
        set_json_cache(cache_key, payload, ttl_seconds=DASHBOARD_CACHE_TTL)
        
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





