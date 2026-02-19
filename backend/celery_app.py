from celery import Celery
from celery.schedules import crontab
from typing import Optional, List
from app.core.config import settings
from app.core.logging import get_logger
from app.core.database import SessionLocal
import sys
import os
import json
import concurrent.futures

# Add scripts directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'scripts'))
from vcenter_sync import sync_all_vcenters
from dashboard_cache import refresh_dashboard_caches

logger = get_logger(__name__)

# Settings file path - use resolved path from config
def get_settings_file():
    """Get settings file path from config"""
    from app.core.config import settings
    return settings.resolved_settings_file

def load_settings():
    """Load settings from file"""
    settings_file = get_settings_file()
    if not os.path.exists(settings_file):
        return {
            "dashboard_refresh_interval_minutes": 15,
            "vm_list_refresh_interval_minutes": 5,
        }
    try:
        with open(get_settings_file(), 'r') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "dashboard_refresh_interval_minutes": 15,
            "vm_list_refresh_interval_minutes": 5,
        }


def get_dashboard_refresh_interval_seconds():
    """Get dashboard refresh interval in seconds from settings"""
    settings = load_settings()
    interval_minutes = settings.get("dashboard_refresh_interval_minutes", 15)
    return interval_minutes * 60  # Convert to seconds

celery_app = Celery(
    "datacop",
    broker=f"redis://{settings.REDIS_HOST}:{settings.REDIS_PORT}/{settings.REDIS_DB}",
    backend=f"redis://{settings.REDIS_HOST}:{settings.REDIS_PORT}/{settings.REDIS_DB}",
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


@celery_app.task(name="sync_vcenters")
def sync_vcenters_task():
    """vCenter senkronizasyon task'i"""
    sync_all_vcenters()


@celery_app.task(name="refresh_dashboard_caches")
def refresh_dashboard_caches_task():
    """Dashboard ağır sorgularını önceden hazırla"""
    refresh_dashboard_caches()


@celery_app.task(name="refresh_dashboard_data")
def refresh_dashboard_data_task():
    """Dashboard verilerini refresh et (DB'ye yaz) - Settings'den alınan interval'e göre"""
    from app.core.database import SessionLocal
    from app.services.dashboard_cache_service import DashboardCacheService
    
    # Settings'den interval'i oku (her çalıştırmada güncel değeri al)
    dashboard_refresh_interval = get_dashboard_refresh_interval_seconds()
    interval_minutes = dashboard_refresh_interval / 60
    
    db = SessionLocal()
    try:
        cache_service = DashboardCacheService(db)
        
        # CRITICAL: Her refresh işlemini ayrı try-catch ile izole et
        # Bir vCenter hatası diğer refresh işlemlerini etkilememeli
        
        # DB'ye yazma işlemleri (1 hafta hariç tüm dashboard verileri)
        try:
            cache_service.refresh_summaries_to_db()
        except Exception as e:
            logger.error(f"refresh_summaries_to_db failed in refresh_dashboard_data_task: {e}", exc_info=True)
        
        try:
            cache_service.refresh_alarm_counts_to_db()
        except Exception as e:
            logger.error(f"refresh_alarm_counts_to_db failed in refresh_dashboard_data_task: {e}", exc_info=True)
        
        try:
            cache_service.refresh_connection_statuses_to_db()
        except Exception as e:
            logger.error(f"refresh_connection_statuses_to_db failed in refresh_dashboard_data_task: {e}", exc_info=True)
        
        try:
            cache_service.refresh_top_talkers_to_db(limit=10)
        except Exception as e:
            logger.error(f"refresh_top_talkers_to_db failed in refresh_dashboard_data_task: {e}", exc_info=True)
        
        # 1 saat ve 24 saat için refresh (settings'den alınan interval'e göre)
        try:
            cache_service.refresh_performance_metrics_to_db(hours=1, limit=10)
        except Exception as e:
            logger.error(f"refresh_performance_metrics_to_db (1h) failed in refresh_dashboard_data_task: {e}", exc_info=True)
        
        try:
            cache_service.refresh_performance_metrics_to_db(hours=24, limit=10)
        except Exception as e:
            logger.error(f"refresh_performance_metrics_to_db (24h) failed in refresh_dashboard_data_task: {e}", exc_info=True)
        
        logger.info(f"Dashboard data refresh completed (1 hour and 24 hours) - Interval: {interval_minutes} minutes")
    except Exception as e:
        # Genel exception - log'la ama task'ı başarısız sayma (kısmi başarı olabilir)
        logger.error(f"refresh_dashboard_data_task general error: {e}", exc_info=True)
    finally:
        db.close()


@celery_app.task(name="refresh_dashboard_data_168h")
def refresh_dashboard_data_168h_task():
    """Dashboard verilerini refresh et (168 saat / 1 hafta için) - Her saat başı"""
    from app.core.database import SessionLocal
    from app.services.dashboard_cache_service import DashboardCacheService
    
    db = SessionLocal()
    try:
        cache_service = DashboardCacheService(db)
        try:
            cache_service.refresh_performance_metrics_to_db(hours=168, limit=10)
            logger.info("Dashboard data refreshed successfully (168 hours / 1 week)")
        except Exception as e:
            # CRITICAL: Performance metrics hatası task'ı başarısız saymamalı
            logger.error(f"refresh_performance_metrics_to_db (168h) failed in refresh_dashboard_data_168h_task: {e}", exc_info=True)
    except Exception as e:
        # Genel exception - log'la ama task'ı başarısız sayma
        logger.error(f"refresh_dashboard_data_168h_task general error: {e}", exc_info=True)
    finally:
        db.close()


@celery_app.task(name="cleanup_expired_sessions")
def cleanup_expired_sessions_task():
    """Expired sessionları temizle - Her 5 dakikada bir"""
    from app.core.database import SessionLocal
    from app.services.session_service import SessionService
    
    db = SessionLocal()
    try:
        session_service = SessionService(db)
        deleted_count = session_service.cleanup_expired_sessions()
        if deleted_count > 0:
            logger.info(f"Cleaned up {deleted_count} expired sessions")
    except Exception as e:
        logger.error(f"cleanup_expired_sessions_task failed: {e}", exc_info=True)
    finally:
        db.close()


@celery_app.task(name="import_database_async", bind=True)
def import_database_async_task(self, db_name: str, backup_data_b64: str, metadata: dict, parallel_jobs: int, user_id: int, username: str, language: str = "tr"):
    """
    Asenkron database import task'i.
    
    Bu task Celery worker'da çalışır, böylece HTTP request timeout olmaz.
    Progress Redis'te saklanır ve frontend polling ile kontrol edebilir.
    
    Args:
        language: Kullanıcı dili ("tr" veya "en")
    """
    import redis
    import base64
    from datetime import datetime
    from app.core.database import SessionLocal
    from app.services.backup_service import BackupService
    from app.core.audit import AuditService
    
    task_id = self.request.id
    redis_client = redis.Redis(host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB)
    
    # TR/EN mesaj çevirileri
    messages = {
        "tr": {
            "starting": f"Import başlatılıyor: {db_name}",
            "decoded": f"Backup dosyası decode edildi",
            "importing": "PostgreSQL import başlıyor...",
            "processing": "Import tamamlandı, sonuçlar işleniyor...",
            "success": f"{db_name} veritabanına backup başarıyla import edildi",
            "success_with_errors": f"{db_name} veritabanına backup import edildi, ancak {{count}} hata oluştu",
            "success_non_critical": f"{db_name} veritabanına backup başarıyla import edildi. Not: {{count}} kritik olmayan hata oluştu (PostgreSQL versiyon farkı)",
            "failed": f"Import başarısız: {db_name}",
            "error": f"Import hatası: {{error}}",
        },
        "en": {
            "starting": f"Import starting: {db_name}",
            "decoded": "Backup file decoded",
            "importing": "PostgreSQL import starting...",
            "processing": "Import completed, processing results...",
            "success": f"Backup imported successfully to {db_name} database",
            "success_with_errors": f"Backup imported to {db_name} database, but {{count}} errors occurred",
            "success_non_critical": f"Backup imported successfully to {db_name} database. Note: {{count}} non-critical errors (PostgreSQL version difference)",
            "failed": f"Import failed: {db_name}",
            "error": "Import error: {error}",
        }
    }
    
    lang = language if language in messages else "tr"
    msg = messages[lang]
    
    def update_progress(status: str, progress: int, message: str, error_count: int = 0, result: dict = None):
        """Redis'te progress güncelle"""
        progress_data = {
            "task_id": task_id,
            "db_name": db_name,
            "status": status,
            "progress": progress,
            "message": message,
            "error_count": error_count,
            "updated_at": datetime.utcnow().isoformat(),
        }
        
        # Result'tan non_critical_errors bilgisini al
        if result:
            if "non_critical_errors" in result:
                progress_data["non_critical_errors"] = result["non_critical_errors"]
            if "stats" in result and "non_critical_errors_count" in result["stats"]:
                progress_data["non_critical_errors_count"] = result["stats"]["non_critical_errors_count"]
            elif "non_critical_errors" in result:
                # Fallback: stats'te yoksa array uzunluğundan hesapla
                progress_data["non_critical_errors_count"] = len(result["non_critical_errors"])
            if "error_count" in result:
                progress_data["error_count"] = result["error_count"]
            progress_data["result"] = result
        
        redis_client.setex(f"import_task:{task_id}", 3600, json.dumps(progress_data))  # 1 saat TTL
    
    try:
        logger.info(f"Import task started: {task_id} for database: {db_name} by user: {username}")
        update_progress("importing", 10, msg["starting"])
        
        # Base64 decode backup data
        backup_data = base64.b64decode(backup_data_b64)
        update_progress("importing", 20, f"{msg['decoded']} ({len(backup_data)} bytes)")
        
        # Import işlemi
        update_progress("importing", 30, msg["importing"])
        
        result = BackupService.import_database(
            db_name, 
            backup_data,
            metadata=metadata,
            parallel_jobs=parallel_jobs
        )
        
        update_progress("importing", 90, msg["processing"])
        
        # Audit log
        db = SessionLocal()
        try:
            AuditService.log_action(
                db=db,
                user_id=user_id if user_id else None,
                action="backup_import_async",
                resource_type="database",
                resource_id=db_name,
                details={
                    "database_name": db_name,
                    "format": metadata.get("format", "unknown"),
                    "file_size": len(backup_data),
                    "parallel_jobs": parallel_jobs,
                    "success": result["success"],
                    "error_count": result.get("error_count", 0),
                    "task_id": task_id,
                }
            )
        except Exception as audit_error:
            logger.warning(f"Audit log failed for async import: {audit_error}")
        finally:
            db.close()
        
        if result["success"]:
            # Mesaj oluştur (dil desteği ile)
            error_count = result.get("error_count", 0)
            non_critical_errors = result.get("non_critical_errors", [])
            
            if non_critical_errors and error_count == 0:
                # Sadece kritik olmayan hatalar varsa
                final_message = msg["success_non_critical"].format(count=len(non_critical_errors))
            elif error_count > 0:
                # Kritik hatalar varsa
                final_message = msg["success_with_errors"].format(count=error_count)
            else:
                # Tamamen başarılı
                final_message = msg["success"]
            
            update_progress(
                "completed", 
                100, 
                final_message,
                error_count=error_count,
                result=result
            )
            logger.info(f"Import task completed: {task_id} for database: {db_name}, errors: {error_count}")
            return {"success": True, "task_id": task_id, "result": result}
        else:
            update_progress(
                "error", 
                100, 
                result.get("message", msg["failed"]),
                error_count=result.get("error_count", 0),
                result=result
            )
            logger.error(f"Import task failed: {task_id} for database: {db_name}")
            return {"success": False, "task_id": task_id, "error": result.get("message")}
            
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Import task exception: {task_id} - {error_msg}", exc_info=True)
        update_progress("error", 100, msg["error"].format(error=error_msg))
        return {"success": False, "task_id": task_id, "error": error_msg}


@celery_app.task(name="create_snapshot_async", bind=True)
def create_snapshot_async_task(self, vm_id: int, snapshot_name: str, description: str, include_memory: bool, user_id: int, username: str, language: str = "tr"):
    """
    Asenkron snapshot oluşturma task'i.
    
    Bu task Celery worker'da çalışır, böylece HTTP request timeout olmaz.
    Progress Redis'te saklanır ve frontend polling ile kontrol edebilir.
    
    Args:
        language: Kullanıcı dili ("tr" veya "en")
    """
    import redis
    from datetime import datetime
    from app.core.database import SessionLocal
    from app.services.vm_service import VMService
    from app.core.audit import AuditService
    
    task_id = self.request.id
    redis_client = redis.Redis(host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB)
    
    # TR/EN mesaj çevirileri
    messages = {
        "tr": {
            "starting": f"Snapshot oluşturuluyor: {snapshot_name}",
            "connecting": "vCenter'a bağlanılıyor...",
            "creating": "Snapshot oluşturuluyor (bu işlem uzun sürebilir)...",
            "success": f"Snapshot başarıyla oluşturuldu: {snapshot_name}",
            "failed": f"Snapshot oluşturulamadı: {snapshot_name}",
            "error": f"Snapshot hatası: {{error}}",
        },
        "en": {
            "starting": f"Creating snapshot: {snapshot_name}",
            "connecting": "Connecting to vCenter...",
            "creating": "Creating snapshot (this may take a while)...",
            "success": f"Snapshot created successfully: {snapshot_name}",
            "failed": f"Failed to create snapshot: {snapshot_name}",
            "error": "Snapshot error: {error}",
        }
    }
    
    lang = language if language in messages else "tr"
    msg = messages[lang]
    
    def update_progress(status: str, progress: int, message: str, result: dict = None):
        """Redis'te progress güncelle"""
        progress_data = {
            "task_id": task_id,
            "vm_id": vm_id,
            "snapshot_name": snapshot_name,
            "status": status,
            "progress": progress,
            "message": message,
            "updated_at": datetime.utcnow().isoformat(),
        }
        if result:
            progress_data["result"] = result
        redis_client.setex(f"snapshot_task:{task_id}", 7200, json.dumps(progress_data))  # 2 saat TTL
    
    try:
        logger.info(f"Snapshot task started: {task_id} for VM: {vm_id}, snapshot: {snapshot_name} by user: {username}")
        
        # Cancel flag kontrolü - Task başlamadan önce kontrol et
        try:
            cancel_flag_key = f"snapshot_task_cancel:{task_id}"
            logger.debug(f"Checking cancel flag before task start: {task_id}, key: {cancel_flag_key}")
            cancel_flag = redis_client.get(cancel_flag_key)
            logger.debug(f"Cancel flag value before start for task {task_id}: {cancel_flag}")
            if cancel_flag:
                logger.info(f"Cancel flag detected before task start: {task_id}")
                update_progress("cancelled", 0, "Snapshot iptal edildi")
                # Audit log (cancel durumu - task başlamadan önce)
                try:
                    db_before = SessionLocal()
                    try:
                        vm_service = VMService(db_before)
                        vm = vm_service.vm_repo.get_by_id(vm_id)
                        vm_name = vm.name if vm else f"VM-{vm_id}"
                        
                        AuditService.log_action(
                            db=db_before,
                            user_id=user_id if user_id and user_id <= 1000000 else None,
                            action="vm_snapshot_cancelled",
                            resource_type="vm",
                            resource_id=vm_id,
                            details={
                                "vm_id": vm_id,
                                "vm_name": vm_name,
                                "snapshot_name": snapshot_name,
                                "task_id": task_id,
                                "cancelled": True,
                                "cancelled_before_start": True,
                            }
                        )
                    finally:
                        db_before.close()
                except Exception as audit_error:
                    logger.warning(f"Audit log failed for cancelled snapshot (before start): {audit_error}")
                return {"success": False, "task_id": task_id, "cancelled": True, "error": "Snapshot iptal edildi"}
        except Exception as cancel_check_error:
            logger.error(f"Failed to check cancel flag before start: {cancel_check_error}", exc_info=True)
        
        update_progress("starting", 10, msg["starting"])
        
        # Database session
        db = SessionLocal()
        try:
            vm_service = VMService(db)
            
            # VM'yi al (audit log için VM adını kullanacağız)
            vm = vm_service.vm_repo.get_by_id(vm_id)
            vm_name = vm.name if vm else f"VM-{vm_id}"
            
            # Cancel flag kontrolü - VM aldıktan sonra tekrar kontrol et
            try:
                cancel_flag_key = f"snapshot_task_cancel:{task_id}"
                logger.debug(f"Checking cancel flag after VM load: {task_id}, key: {cancel_flag_key}")
                cancel_flag = redis_client.get(cancel_flag_key)
                logger.debug(f"Cancel flag value after VM load for task {task_id}: {cancel_flag}")
                if cancel_flag:
                    logger.info(f"Cancel flag detected after VM load: {task_id}")
                    update_progress("cancelled", 0, "Snapshot iptal edildi")
                    # Audit log (cancel durumu - VM load sonrası)
                    try:
                        vm_name = vm.name if vm else f"VM-{vm_id}"
                        AuditService.log_action(
                            db=db,
                            user_id=user_id if user_id and user_id <= 1000000 else None,
                            action="vm_snapshot_cancelled",
                            resource_type="vm",
                            resource_id=vm_id,
                            details={
                                "vm_id": vm_id,
                                "vm_name": vm_name,
                                "snapshot_name": snapshot_name,
                                "task_id": task_id,
                                "cancelled": True,
                                "cancelled_after_vm_load": True,
                            }
                        )
                    except Exception as audit_error:
                        logger.warning(f"Audit log failed for cancelled snapshot (after VM load): {audit_error}")
                    return {"success": False, "task_id": task_id, "cancelled": True, "error": "Snapshot iptal edildi"}
            except Exception as cancel_check_error:
                logger.error(f"Failed to check cancel flag after VM load: {cancel_check_error}", exc_info=True)
            
            update_progress("connecting", 20, msg["connecting"])
            
            # Snapshot oluştur (task_id ile progress tracking)
            update_progress("creating", 30, msg["creating"])
            snapshot_id = vm_service.create_snapshot(
                vm_id,
                snapshot_name,
                description,
                include_memory,
                task_id=task_id,  # Progress tracking için task_id geç
            )
            
            if not snapshot_id:
                update_progress("error", 100, msg["failed"])
                logger.error(f"Snapshot task failed: {task_id} - snapshot_id is None")
                
                # Audit log (hata durumu)
                try:
                    AuditService.log_action(
                        db=db,
                        user_id=user_id if user_id and user_id <= 1000000 else None,
                        action="vm_snapshot_failed",
                        resource_type="vm",
                        resource_id=str(vm_id),
                        details={
                            "snapshot_name": snapshot_name,
                            "username": username,
                            "vm_name": vm_name,
                            "include_memory": include_memory,
                            "task_id": task_id,
                            "error": "Snapshot oluşturulamadı",
                        }
                    )
                except Exception as audit_error:
                    logger.warning(f"Failed to log snapshot failure to audit: {audit_error}")
                
                return {"success": False, "task_id": task_id, "error": "Snapshot oluşturulamadı"}
            
            # Audit log (başarı durumu)
            try:
                AuditService.log_action(
                    db=db,
                    user_id=user_id if user_id and user_id <= 1000000 else None,
                    action="vm_snapshot_created",
                    resource_type="vm",
                    resource_id=str(vm_id),
                    details={
                        "snapshot_name": snapshot_name,
                        "snapshot_id": snapshot_id,
                        "username": username,
                        "vm_name": vm_name,
                        "include_memory": include_memory,
                        "task_id": task_id,
                    }
                )
            except Exception as audit_error:
                logger.warning(f"Failed to log snapshot creation to audit: {audit_error}")
            
            update_progress(
                "completed", 
                100, 
                msg["success"],
                result={"snapshot_id": snapshot_id}
            )
            logger.info(f"Snapshot task completed: {task_id} for VM: {vm_id}, snapshot: {snapshot_name}")
            return {"success": True, "task_id": task_id, "snapshot_id": snapshot_id}
            
        except Exception as e:
            error_msg = str(e)
            logger.error(f"Snapshot task exception: {task_id} - {error_msg}", exc_info=True)
            
            # Cancel exception'ı kontrol et - "Task cancelled by user", "cancelled", "iptal edildi" gibi ifadeleri kontrol et
            is_cancelled = (
                "Task cancelled by user" in error_msg or 
                "cancelled" in error_msg.lower() or
                "iptal edildi" in error_msg.lower() or
                "iptal edil" in error_msg.lower()
            )
            
            if is_cancelled:
                # Cancel durumu - "cancelled" status ile güncelle
                try:
                    update_progress("cancelled", 0, "Snapshot iptal edildi")
                except:
                    pass
                
                # Audit log (cancel durumu) - "cancelled" olarak yaz
                try:
                    db_cancelled = SessionLocal()
                    try:
                        vm_service = VMService(db_cancelled)
                        vm = vm_service.vm_repo.get_by_id(vm_id)
                        vm_name = vm.name if vm else f"VM-{vm_id}"
                        
                        AuditService.log_action(
                            db=db_cancelled,
                            user_id=user_id if user_id and user_id <= 1000000 else None,
                            action="vm_snapshot_cancelled",
                            resource_type="vm",
                            resource_id=vm_id,
                            details={
                                "vm_id": vm_id,
                                "vm_name": vm_name,
                                "snapshot_name": snapshot_name,
                                "task_id": task_id,
                                "cancelled": True,
                            }
                        )
                    finally:
                        db_cancelled.close()
                except Exception as audit_error:
                    logger.warning(f"Audit log failed for cancelled snapshot: {audit_error}")
                
                return {"success": False, "task_id": task_id, "cancelled": True, "error": "Snapshot iptal edildi"}
            else:
                # Normal hata durumu
                update_progress("error", 100, msg["error"].format(error=error_msg))
                
                # Audit log (exception durumu)
                try:
                    db_exception = SessionLocal()
                    try:
                        vm_service = VMService(db_exception)
                        vm = vm_service.vm_repo.get_by_id(vm_id)
                        vm_name = vm.name if vm else f"VM-{vm_id}"
                        
                        AuditService.log_action(
                            db=db_exception,
                            user_id=user_id if user_id and user_id <= 1000000 else None,
                            action="vm_snapshot_failed",
                            resource_type="vm",
                            resource_id=str(vm_id),
                            details={
                                "snapshot_name": snapshot_name,
                                "username": username,
                                "vm_name": vm_name,
                                "include_memory": include_memory,
                                "task_id": task_id,
                                "error": error_msg,
                            }
                        )
                    finally:
                        db_exception.close()
                except Exception as audit_error:
                    logger.warning(f"Failed to log snapshot exception to audit: {audit_error}")
                
                return {"success": False, "task_id": task_id, "error": error_msg}
    finally:
        # db değişkeni try bloğu içinde tanımlı, finally'de kapat
        try:
            if 'db' in locals() and db:
                db.close()
        except:
            pass


def calculate_optimal_threads(vm_count: int) -> int:
    """VM sayısına göre optimal thread sayısını hesapla"""
    # Database connection pool limiti: 30
    # vCenter connection pool limiti: ~50-100 (tahmin)
    # Güvenli limit: min(30, vm_count/10, 50)
    
    if vm_count <= 50:
        return min(10, vm_count)
    elif vm_count <= 200:
        return 20
    elif vm_count <= 1000:
        return 30
    elif vm_count <= 5000:
        return 40
    else:
        # 6000+ VM için batch processing gerekli
        return 50  # Max limit (DB pool'u aşmamak için)


@celery_app.task(name="cleanup_tagging_sessions")
def cleanup_tagging_sessions_task():
    """vCenter tagging session pool'unu temizle (idle/timeout session'ları kapat)"""
    try:
        from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
        PyVmomiAdapter.cleanup_tagging_session_pool()
        logger.debug("Tagging session pool cleanup completed")
    except Exception as e:
        logger.warning(f"Tagging session pool cleanup failed: {e}")


@celery_app.task(name="rotate_encryption_key")
def rotate_encryption_key_task():
    """Otomatik encryption key rotation - IAMSettings'den interval ve enabled durumunu kontrol eder"""
    from app.core.database import SessionLocal
    from app.services.key_management_service import KeyManagementService
    from app.models.iam_settings import IAMSettings
    from app.core.config import settings as app_settings
    from app.core.audit import AuditService
    from datetime import datetime
    
    db = SessionLocal()
    try:
        # Rotation enabled kontrolü
        rotation_enabled_setting = db.query(IAMSettings).filter(IAMSettings.key == "key_rotation_enabled").first()
        rotation_enabled = rotation_enabled_setting.get_typed_value() if rotation_enabled_setting else True
        
        if not rotation_enabled:
            logger.debug("Key rotation is disabled, skipping rotation task")
            return {"success": True, "message": "Key rotation is disabled"}
        
        # Rotation interval kontrolü
        rotation_interval_setting = db.query(IAMSettings).filter(IAMSettings.key == "key_rotation_interval_days").first()
        rotation_interval_days = int(rotation_interval_setting.value) if rotation_interval_setting else 90
        
        # Should rotate kontrolü
        should_rotate = KeyManagementService.should_rotate_key(db, rotation_interval_days)
        
        if not should_rotate:
            logger.debug(f"Key rotation not needed yet (interval: {rotation_interval_days} days)")
            return {"success": True, "message": "Key rotation not needed"}
        
        # Master key
        master_key = app_settings.ENCRYPTION_KEY.encode('utf-8') if app_settings.ENCRYPTION_KEY else b""
        
        # Rotate key
        new_key = KeyManagementService.rotate_key(
            db=db,
            master_key=master_key,
            created_by=None,  # System task
            description=f"Automatic key rotation (interval: {rotation_interval_days} days)"
        )
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=None,  # System task
            action="encryption_key_rotated_automatic",
            resource_type="encryption_key",
            resource_id=new_key.id,
            details={
                "key_id": new_key.key_id,
                "key_version": new_key.key_version,
                "rotation_interval_days": rotation_interval_days,
                "description": new_key.description
            }
        )
        
        logger.info(f"Automatic key rotation completed: {new_key.key_id}, version: {new_key.key_version}")
        
        return {
            "success": True,
            "key_id": new_key.key_id,
            "key_version": new_key.key_version,
            "message": "Key rotated automatically"
        }
    except Exception as e:
        logger.error(f"rotate_encryption_key_task failed: {e}", exc_info=True)
        return {"success": False, "error": str(e)}
    finally:
        db.close()


@celery_app.task(name="update_all_vm_disk_sizes")
def update_all_vm_disk_sizes_task():
    """Tüm VM'lerin disk size'ını güncelle (sadece disk size 0 olanlar için, paralel) - Günde 2 kez (07:00 ve 23:59)"""
    from app.core.database import SessionLocal
    from app.services.vm_service import VMService
    from app.services.vcenter_service import VCenterService
    from app.repositories.vcenter_repository import VCenterRepository
    from app.core.audit import AuditService
    from datetime import datetime
    
    db = SessionLocal()
    task_start_time = datetime.utcnow()
    
    try:
        # Audit log: Task başladı
        AuditService.log_action(
            db=db,
            user_id=None,  # System task
            action="disk_size_update_task_started",
            resource_type="system_task",
            resource_id="update_all_vm_disk_sizes",
            details={
                "task_name": "update_all_vm_disk_sizes",
                "started_at": task_start_time.isoformat(),
            }
        )
        
        vcenter_repo = VCenterRepository(db)
        vm_service = VMService(db)
        vcenter_service = VCenterService(db)
        
        # Tüm aktif vCenter'ları al
        all_vcenters = vcenter_repo.get_all()
        
        if not all_vcenters:
            logger.info("No active vCenters found")
            AuditService.log_action(
                db=db,
                user_id=None,
                action="disk_size_update_task_completed",
                resource_type="system_task",
                resource_id="update_all_vm_disk_sizes",
                details={
                    "task_name": "update_all_vm_disk_sizes",
                    "status": "no_vcenters",
                    "vcenters_processed": 0,
                    "total_vms_updated": 0,
                }
            )
            return
        
        logger.info(f"Starting disk size update for {len(all_vcenters)} vCenter(s)")
        
        total_vms_updated = 0
        vcenter_results = []
        
        # Her vCenter için ayrı ayrı işlem yap
        for vcenter in all_vcenters:
            vcenter_start_time = datetime.utcnow()
            vcenter_vms_updated = 0
            vcenter_errors = []
            
            try:
                logger.info(f"Processing vCenter: {vcenter.environment_name} ({vcenter.hostname})")
                
                # Bu vCenter'a ait VM'leri al (sadece disk size 0 olanlar)
                vcenter_vms = [
                    vm for vm in vm_service.get_all_vms()
                    if vm.vcenter_id == vcenter.id and (
                        not vm.vm_metadata.get("disk_total_gb") or vm.vm_metadata.get("disk_total_gb") == 0
                    )
                ]
                
                if not vcenter_vms:
                    logger.info(f"vCenter {vcenter.environment_name}: No VMs need disk size update")
                    vcenter_results.append({
                        "vcenter_id": vcenter.id,
                        "vcenter_name": vcenter.environment_name,
                        "hostname": vcenter.hostname,
                        "status": "no_vms_to_update",
                        "vms_updated": 0,
                        "errors": []
                    })
                    continue
                
                # Dinamik thread sayısı hesapla
                optimal_threads = calculate_optimal_threads(len(vcenter_vms))
                logger.info(f"vCenter {vcenter.environment_name}: Updating disk size for {len(vcenter_vms)} VMs (parallel, {optimal_threads} threads)")
                
                # Batch processing: 1000+ VM için batch'lere böl
                batch_size = 1000  # Her batch'te max 1000 VM
                batches = [vcenter_vms[i:i + batch_size] for i in range(0, len(vcenter_vms), batch_size)]
                
                # Thread sayısını azalt: Session limit sorununu önlemek için
                # vCenter session limiti 550, her thread bir session açıyor
                # Güvenli thread sayısı: max 20-30 (session limit için buffer bırakıyoruz)
                safe_threads = min(optimal_threads, 20)  # Max 20 thread (session limit için)
                logger.info(f"vCenter {vcenter.environment_name}: Using {safe_threads} threads (limited from {optimal_threads} to avoid session limits)")
                
                for batch_idx, batch_vms in enumerate(batches):
                    logger.info(f"vCenter {vcenter.environment_name}: Processing batch {batch_idx + 1}/{len(batches)} ({len(batch_vms)} VMs)")
                    
                    def update_single_vm(vm):
                        """Tek bir VM için disk size'ı güncelle"""
                        nonlocal vcenter_vms_updated
                        vm_db = SessionLocal()
                        adapter = None
                        try:
                            vm_service_local = VMService(vm_db)
                            
                            # VM'i tekrar yükle (fresh session için)
                            vm_fresh = vm_service_local.get_vm_by_id(vm.id)
                            if not vm_fresh:
                                logger.warning(f"VM {vm.id} not found in database")
                                return
                            
                            # Her thread için yeni adapter bağlantısı (thread-safe için)
                            vcenter_service_local = VCenterService(vm_db)
                            adapter = vcenter_service_local.get_adapter(vm_fresh.vcenter)
                            
                            # Bağlantı kur
                            if not adapter.connect():
                                logger.warning(f"VM {vm.id} ({vm.name}): Failed to connect to vCenter")
                                return
                            
                            # Retry mekanizması: Session expire olabilir, 1 kez daha deneyelim
                            summary_data = None
                            retry_count = 0
                            max_retries = 1
                            
                            while retry_count <= max_retries and summary_data is None:
                                try:
                                    # Single VM refresh ile aynı mantık: Sadece disk bilgilerini çek (performans için)
                                    # disk_only=True: Sadece disk bilgilerini çek, diğer tüm bilgileri atla
                                    summary_data = adapter.get_vm_summary(vm_fresh.vm_id, disk_only=True)
                                except Exception as summary_error:
                                    error_str = str(summary_error)
                                    if "NotAuthenticated" in error_str and retry_count < max_retries:
                                        logger.warning(f"VM {vm.id} ({vm.name}): Session expired during get_vm_summary, reconnecting... (attempt {retry_count + 1}/{max_retries + 1})")
                                        if adapter:
                                            adapter.disconnect()
                                        if not adapter.connect():
                                            logger.warning(f"VM {vm.id} ({vm.name}): Failed to reconnect to vCenter")
                                            return
                                        retry_count += 1
                                    else:
                                        # NotAuthenticated hatalarını sessizce atla (log'da zaten var)
                                        # Diğer hatalar için logla
                                        if "NotAuthenticated" not in error_str:
                                            logger.warning(f"VM {vm.id} ({vm.name}): get_vm_summary failed: {error_str}")
                                        return
                            
                            # DEBUG: Log summary_data durumu
                            if not summary_data:
                                logger.warning(f"VM {vm.id} ({vm.name}): get_vm_summary returned None after {retry_count + 1} attempts")
                                return
                            
                            # disks hardware.disks içinde
                            hardware = summary_data.get("hardware", {})
                            if not hardware:
                                logger.warning(f"VM {vm.id} ({vm.name}): summary_data has no 'hardware' key")
                                return
                            
                            disks = hardware.get("disks", [])
                            if not disks:
                                logger.warning(f"VM {vm.id} ({vm.name}): disks array is empty (hardware.disks is empty or None)")
                                return
                            
                            # summary_data.hardware.disks array'inden toplam disk size'ı hesapla
                            total_disk_gb = sum(disk.get("capacity_gb", 0) for disk in disks)
                            
                            # DEBUG: Log disk bilgileri
                            logger.info(f"VM {vm.id} ({vm.name}): {len(disks)} disks found, total_disk_gb={total_disk_gb}")
                            
                            if total_disk_gb > 0:
                                from sqlalchemy.orm.attributes import flag_modified
                                if not vm_fresh.vm_metadata:
                                    vm_fresh.vm_metadata = {}
                                vm_fresh.vm_metadata["disk_total_gb"] = round(total_disk_gb, 2)
                                flag_modified(vm_fresh, "vm_metadata")  # SQLAlchemy'ye değişikliği bildir
                                vm_fresh.summary_data = summary_data
                                vm_fresh.summary_data_generated_at = datetime.utcnow()
                                flag_modified(vm_fresh, "summary_data")  # summary_data için de gerekli
                                vm_db.commit()
                                vcenter_vms_updated += 1
                                logger.info(f"VM {vm_fresh.id} ({vm_fresh.name}): Disk size updated to {total_disk_gb:.2f} GB")
                            else:
                                logger.warning(f"VM {vm.id} ({vm.name}): total_disk_gb is 0, skipping update")
                        except Exception as e:
                            error_msg = f"VM {vm.id} ({vm.name}): {str(e)}"
                            # NotAuthenticated hatalarını sessizce atla (log'da zaten var)
                            if "NotAuthenticated" not in str(e):
                                logger.warning(error_msg, exc_info=True)
                                vcenter_errors.append(error_msg)
                        finally:
                            if adapter:
                                try:
                                    adapter.disconnect()
                                except:
                                    pass
                            vm_db.close()
                    
                    # Paralel çalıştır (sınırlı thread sayısı)
                    # Timeout: Her VM için max 20 saniye, Batch için max 1.5 saat (5400 saniye)
                    with concurrent.futures.ThreadPoolExecutor(max_workers=safe_threads) as executor:
                        futures_dict = {executor.submit(update_single_vm, vm): vm for vm in batch_vms}
                        futures_list = list(futures_dict.keys())
                        
                        # Batch timeout: 1.5 saat (5400 saniye)
                        # VM timeout: 20 saniye (her VM için)
                        batch_timeout = 5400  # 1.5 saat
                        vm_timeout = 20  # 20 saniye
                        completed = 0
                        try:
                            # as_completed() zaten tamamlanmış future'ları döndürür
                            # Timeout kontrolü batch_timeout ile yapılıyor
                            for future in concurrent.futures.as_completed(futures_list, timeout=batch_timeout):
                                try:
                                    # as_completed() zaten tamamlanmış future'ları döndürür, timeout gerekmez
                                    future.result()  # Exception varsa burada fırlatılır
                                    completed += 1
                                    if completed % 10 == 0:
                                        logger.info(f"vCenter {vcenter.environment_name}: Batch {batch_idx + 1}, {completed}/{len(batch_vms)} VMs processed")
                                except Exception as e:
                                    vm = futures_dict[future]
                                    logger.warning(f"VM {vm.id} ({vm.name}): Error: {str(e)}")
                                    vcenter_errors.append(f"VM {vm.id} ({vm.name}): {str(e)}")
                        except concurrent.futures.TimeoutError:
                            logger.warning(f"vCenter {vcenter.environment_name}: Batch {batch_idx + 1} timeout after {batch_timeout} seconds (1.5 hours), {completed}/{len(batch_vms)} VMs completed")
                            # Kalan future'ları iptal et
                            for future in futures_list:
                                if not future.done():
                                    future.cancel()
                                    logger.warning(f"VM {futures_dict[future].id} ({futures_dict[future].name}): Cancelled due to batch timeout")
                
                total_vms_updated += vcenter_vms_updated
                vcenter_duration = (datetime.utcnow() - vcenter_start_time).total_seconds()
                
                logger.info(
                    f"vCenter {vcenter.environment_name}: Disk size update completed - "
                    f"{vcenter_vms_updated}/{len(vcenter_vms)} VMs updated in {vcenter_duration:.2f}s"
                )
                
                vcenter_results.append({
                    "vcenter_id": vcenter.id,
                    "vcenter_name": vcenter.environment_name,
                    "hostname": vcenter.hostname,
                    "status": "completed" if not vcenter_errors else "completed_with_errors",
                    "vms_updated": vcenter_vms_updated,
                    "vms_total": len(vcenter_vms),
                    "errors": vcenter_errors[:10],  # İlk 10 hatayı kaydet
                    "duration_seconds": round(vcenter_duration, 2)
                })
                
            except Exception as e:
                error_msg = f"vCenter {vcenter.environment_name} ({vcenter.hostname}): {str(e)}"
                logger.error(error_msg, exc_info=True)
                vcenter_errors.append(error_msg)
                
                vcenter_results.append({
                    "vcenter_id": vcenter.id,
                    "vcenter_name": vcenter.environment_name,
                    "hostname": vcenter.hostname,
                    "status": "failed",
                    "vms_updated": 0,
                    "errors": [error_msg],
                })
        
        task_duration = (datetime.utcnow() - task_start_time).total_seconds()
        
        # Audit log: Task tamamlandı
        AuditService.log_action(
            db=db,
            user_id=None,  # System task
            action="disk_size_update_task_completed",
            resource_type="system_task",
            resource_id="update_all_vm_disk_sizes",
            details={
                "task_name": "update_all_vm_disk_sizes",
                "status": "completed",
                "started_at": task_start_time.isoformat(),
                "completed_at": datetime.utcnow().isoformat(),
                "duration_seconds": round(task_duration, 2),
                "vcenters_processed": len(all_vcenters),
                "total_vms_updated": total_vms_updated,
                "vcenter_results": vcenter_results,
            }
        )
        
        logger.info(
            f"Disk size update task completed: {total_vms_updated} VMs updated across {len(all_vcenters)} vCenter(s) "
            f"in {task_duration:.2f}s"
        )
        
    except Exception as e:
        logger.error(f"update_all_vm_disk_sizes_task failed: {e}", exc_info=True)
        
        # Audit log: Task hatası
        AuditService.log_action(
            db=db,
            user_id=None,
            action="disk_size_update_task_failed",
            resource_type="system_task",
            resource_id="update_all_vm_disk_sizes",
            details={
                "task_name": "update_all_vm_disk_sizes",
                "error": str(e),
                "started_at": task_start_time.isoformat(),
                "failed_at": datetime.utcnow().isoformat(),
            }
        )
    finally:
        db.close()


@celery_app.task(name="run_vulnerability_scan")
def run_vulnerability_scan_task(scan_id: Optional[int] = None, scan_mode: str = "passive", 
                                run_spider: bool = False, tools: Optional[List[str]] = None):
    """
    Vulnerability scan task - günde 1 kez 02:00'de otomatik çalışır veya manual tetiklenebilir
    
    Args:
        scan_id: Eğer manual tetiklenmişse, mevcut scan ID'si. None ise yeni scan oluşturulur.
        scan_mode: "passive" (default, otomatik taramalar için) veya "active" (sadece manuel)
        run_spider: Spider scan yapılsın mı? (default: False, sadece haftalık spider scan task'ında True)
        tools: Hangi tool'lar çalıştırılacak? ["owasp_zap", "nuclei", "trivy"] veya None (hepsi)
    """
    from app.core.database import SessionLocal
    from app.repositories.vulnerability_scan_repository import VulnerabilityScanRepository
    from app.models.vulnerability_scan import VulnerabilityScan, ScanStatus
    from app.models.iam_settings import IAMSettings
    from datetime import datetime
    import subprocess
    import json
    from pathlib import Path
    from functools import lru_cache
    
    # Docker import - try/except ile güvenli import
    DOCKER_AVAILABLE = False
    try:
        import docker
        DOCKER_AVAILABLE = True
    except ImportError:
        logger.warning("docker module not found. Backend scan will be skipped.")
    
    db = SessionLocal()
    scan_repo = VulnerabilityScanRepository(db)
    scan = None
    
    try:
        # Scan kaydı oluştur veya mevcut olanı al
        if scan_id:
            scan = scan_repo.get_by_id(scan_id)
            if not scan:
                logger.error(f"Scan ID {scan_id} not found")
                return
            # Scan'i refresh et (DB'den güncel halini al)
            db.refresh(scan)
        else:
            # Otomatik scan için yeni kayıt oluştur
            scan = VulnerabilityScan(
                scan_type="full",
                status=ScanStatus.PENDING
            )
            scan = scan_repo.create(scan)
        
        # Status'u RUNNING yap ve başlangıç zamanını kaydet
        scan.status = ScanStatus.RUNNING
        scan.started_at = datetime.utcnow()
        scan_repo.update(scan)
        db.refresh(scan)  # Update sonrası refresh
        
        # Tool seçimi - eğer None ise tümü çalıştırılır
        if tools is None:
            tools = ["owasp_zap", "nuclei", "trivy"]
        
        frontend_results = None
        backend_results = None
        owasp_zap_results = None
        nuclei_results = None
        trivy_results = None
        
        # Frontend npm audit
        try:
            # Use resolved base dir from config for script path
            from app.core.config import settings
            script_path = Path(f"{settings.APP_BASE_DIR}/scripts/check-dependencies.sh")
            # Fallback to hardcoded path if base dir doesn't exist
            if not script_path.exists():
                script_path = Path("/datacop/scripts/check-dependencies.sh")
            if script_path.exists():
                result = subprocess.run(
                    ["bash", str(script_path), "--json"],
                    capture_output=True,
                    text=True,
                    timeout=120,  # 2 dakika timeout
                    cwd=settings.APP_BASE_DIR
                )
                
                if result.returncode == 0 or result.returncode == 1:
                    lines = result.stdout.strip().split('\n')
                    for line in lines:
                        if line.strip():
                            try:
                                data = json.loads(line)
                                if isinstance(data, dict) and "metadata" in data:
                                    frontend_results = data
                                    break
                            except json.JSONDecodeError:
                                continue
        except Exception as e:
            logger.warning(f"Frontend scan failed: {e}")
        
        # Backend pip-audit
        if DOCKER_AVAILABLE:
            try:
                @lru_cache(maxsize=1)
                def get_docker_client():
                    return docker.from_env()
                
                client = get_docker_client()
                container = client.containers.get("fastapi-backend")
                
                # Docker SDK exec_run timeout parametresi desteklemiyor
                exec_result = container.exec_run(
                    ["pip-audit", "--requirement", "/app/requirements.txt", "--format", "json"],
                    stdout=True,
                    stderr=True
                )
                
                if exec_result.exit_code == 0 or exec_result.exit_code == 1:
                    output = exec_result.output.decode('utf-8') if isinstance(exec_result.output, bytes) else exec_result.output
                    data = json.loads(output)
                    if isinstance(data, dict) and "vulnerabilities" in data:
                        backend_results = data
            except docker.errors.NotFound:
                logger.warning("Backend container not found for pip-audit")
            except Exception as e:
                logger.warning(f"Backend scan failed: {e}")
        
        # OWASP ZAP scan - URL cache mekanizması ile
        if "owasp_zap" in tools:
            try:
                from app.adapters.owasp_zap import OWASPZAPAdapter
                from app.core.config import settings as app_settings
                
                zap_adapter = OWASPZAPAdapter()
                # Frontend URL'ini tarayalım - container network'ünde react-frontend:3000 kullan
                # Celery worker aynı Docker network'ünde olduğu için container name kullanabiliriz
                frontend_url = "http://react-frontend:3000"
                
                # URL cache'den keşfedilmiş URL'leri al
                cached_urls = None
                if not run_spider:
                    setting = db.query(IAMSettings).filter(IAMSettings.key == "zap_url_cache").first()
                    if setting and setting.value:
                        try:
                            cached_urls = json.loads(setting.value) if isinstance(setting.value, str) else setting.value
                            if isinstance(cached_urls, list):
                                logger.info(f"Using cached URLs ({len(cached_urls)} URLs) for OWASP ZAP scan")
                            else:
                                cached_urls = None
                        except (json.JSONDecodeError, TypeError):
                            cached_urls = None
                
                logger.info(f"Starting OWASP ZAP scan for: {frontend_url} (mode: {scan_mode}, spider: {run_spider})")
                zap_result = zap_adapter.scan_url(
                    frontend_url, 
                    scan_mode=scan_mode,
                    run_spider=run_spider,
                    cached_urls=cached_urls
                )
                
                if "error" not in zap_result:
                    owasp_zap_results = zap_result
                    total = zap_result.get('summary', {}).get('total', 0)
                    logger.info(f"OWASP ZAP scan completed: {total} vulnerabilities found")
                    
                    # Eğer spider scan yapıldıysa ve yeni URL'ler keşfedildiyse cache'i güncelle
                    if run_spider and "discovered_urls" in zap_result:
                        discovered_urls = zap_result.get("discovered_urls", [])
                        if discovered_urls:
                            # Cache'i güncelle
                            setting = db.query(IAMSettings).filter(IAMSettings.key == "zap_url_cache").first()
                            if setting:
                                setting.value = json.dumps(discovered_urls)
                                setting.value_type = "json"
                                db.commit()
                                logger.info(f"Updated ZAP URL cache with {len(discovered_urls)} URLs")
                            else:
                                # Yeni setting oluştur
                                new_setting = IAMSettings(
                                    key="zap_url_cache",
                                    value=json.dumps(discovered_urls),
                                    value_type="json",
                                    description="Cached URLs discovered by OWASP ZAP spider scan"
                                )
                                db.add(new_setting)
                                db.commit()
                                logger.info(f"Created ZAP URL cache with {len(discovered_urls)} URLs")
                else:
                    logger.warning(f"OWASP ZAP scan failed: {zap_result.get('error')}")
                    owasp_zap_results = zap_result  # Error bilgisini de kaydet
            except Exception as e:
                logger.error(f"OWASP ZAP scan failed with exception: {e}", exc_info=True)
                owasp_zap_results = {
                    "error": str(e),
                    "vulnerabilities": [],
                    "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
                }
        
        # Nuclei scan - Multi-container network active exploit testing
        if "nuclei" in tools:
            try:
                from app.adapters.nuclei import NucleiAdapter
                
                nuclei_adapter = NucleiAdapter()
                container_info = []
                
                # Docker container'larının IP ve port bilgilerini al
                if DOCKER_AVAILABLE:
                    try:
                        @lru_cache(maxsize=1)
                        def get_docker_client():
                            return docker.from_env()
                        
                        client = get_docker_client()
                        containers = client.containers.list(all=True)  # Tüm container'lar (running + stopped)
                        
                        for container in containers:
                            try:
                                # Container IP'sini al (Docker network IP'si)
                                container.reload()  # Container bilgilerini güncelle
                                networks = container.attrs.get("NetworkSettings", {}).get("Networks", {})
                                container_ip = None
                                
                                # İlk network'ün IP'sini al
                                for network_name, network_data in networks.items():
                                    container_ip = network_data.get("IPAddress")
                                    if container_ip:
                                        break
                                
                                # Port bilgilerini al
                                ports_info = []
                                exposed_ports = container.attrs.get("Config", {}).get("ExposedPorts", {})
                                if exposed_ports:
                                    for port_proto in exposed_ports.keys():
                                        # Format: "8000/tcp" -> port: 8000
                                        port = port_proto.split("/")[0]
                                        ports_info.append({
                                            "port": int(port),
                                            "protocol": port_proto.split("/")[1] if "/" in port_proto else "tcp"
                                        })
                                
                                # Port mappings'i al (published ports)
                                port_bindings = container.attrs.get("HostConfig", {}).get("PortBindings", {})
                                if port_bindings:
                                    for port_proto, bindings in port_bindings.items():
                                        if bindings and len(bindings) > 0:
                                            private_port = port_proto.split("/")[0]
                                            public_port = bindings[0].get("HostPort")
                                            ports_info.append({
                                                "private_port": int(private_port),
                                                "public_port": int(public_port) if public_port else None,
                                                "protocol": port_proto.split("/")[1] if "/" in port_proto else "tcp"
                                            })
                                
                                if container_ip:
                                    container_info.append({
                                        "name": container.name,
                                        "ip": container_ip,
                                        "ports": ports_info,
                                        "status": container.status
                                    })
                                    logger.info(f"Found container {container.name} at {container_ip} with {len(ports_info)} ports")
                            except Exception as e:
                                logger.warning(f"Could not get info for container {container.name}: {e}")
                                continue
                        
                        logger.info(f"Found {len(container_info)} containers for Nuclei scan")
                    except Exception as e:
                        logger.warning(f"Could not get Docker container list for Nuclei: {e}")
                        # Fallback: eski davranış (tek target)
                        container_info = []
                
                # Multi-container network tarama
                if container_info:
                    logger.info(f"Starting Nuclei multi-container network scan for {len(container_info)} containers")
                    nuclei_result = nuclei_adapter.scan_all_containers(container_info)
                else:
                    # Fallback: tek target tarama
                    logger.info(f"Starting Nuclei scan for target: {nuclei_adapter.target}")
                    nuclei_result = nuclei_adapter.scan_target()
                
                if "error" not in nuclei_result:
                    nuclei_results = nuclei_result
                    total = nuclei_result.get('summary', {}).get('total', 0)
                    logger.info(f"Nuclei scan completed: {total} exploitable vulnerabilities found")
                else:
                    logger.warning(f"Nuclei scan failed: {nuclei_result.get('error')}")
                    nuclei_results = nuclei_result  # Error bilgisini de kaydet
            except Exception as e:
                logger.error(f"Nuclei scan failed with exception: {e}", exc_info=True)
                nuclei_results = {
                    "error": str(e),
                    "vulnerabilities": [],
                    "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
                }
        
        # Trivy scan - Docker containers and images scanning (no host OS)
        if "trivy" in tools:
            try:
                from app.adapters.trivy import TrivyAdapter
                
                trivy_adapter = TrivyAdapter()
                
                # Container listesi (running ve stopped container'lar)
                container_names = []
                # Docker image listesi
                image_names = []
                
                if DOCKER_AVAILABLE:
                    try:
                        @lru_cache(maxsize=1)
                        def get_docker_client():
                            return docker.from_env()
                        
                        client = get_docker_client()
                        
                        # Tüm container'ları al (running ve stopped)
                        if trivy_adapter.scan_containers:
                            containers = client.containers.list(all=True)  # all=True: running + stopped
                            container_names = [c.name for c in containers]
                            logger.info(f"Found {len(container_names)} containers (running + stopped) for Trivy scan")
                        
                        # Tüm Docker image'ları al
                        if trivy_adapter.scan_images:
                            images = client.images.list()
                            image_names = []
                            for img in images:
                                # Image tag'lerini al (repo:tag formatında)
                                if img.tags:
                                    image_names.extend(img.tags)
                                else:
                                    # Tag yoksa image ID kullan
                                    image_names.append(img.id)
                            # Duplicate'leri kaldır
                            image_names = list(set(image_names))
                            logger.info(f"Found {len(image_names)} Docker images for Trivy scan")
                    except Exception as e:
                        logger.warning(f"Could not get Docker container/image list for Trivy: {e}")
                
                logger.info("Starting Trivy scan (Docker containers and images)")
                trivy_result = trivy_adapter.scan_all(
                    container_names=container_names if container_names else None,
                    image_names=image_names if image_names else None
                )
                
                if "error" not in trivy_result:
                    trivy_results = trivy_result
                    total = trivy_result.get('summary', {}).get('total', 0)
                    logger.info(f"Trivy scan completed: {total} vulnerabilities found")
                else:
                    logger.warning(f"Trivy scan failed: {trivy_result.get('error')}")
                    trivy_results = trivy_result  # Error bilgisini de kaydet
            except Exception as e:
                logger.error(f"Trivy scan failed with exception: {e}", exc_info=True)
                trivy_results = {
                    "error": str(e),
                    "containers": {},
                    "images": {},
                    "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}
                }
        
        # Sonuçları kaydet
        scan.frontend_results = frontend_results
        scan.backend_results = backend_results
        scan.owasp_zap_results = owasp_zap_results
        scan.nuclei_results = nuclei_results
        scan.trivy_results = trivy_results
        scan.completed_at = datetime.utcnow()
        
        # Vulnerability count'ları hesapla - summary'den al (daha tutarlı)
        total_vulns = 0
        critical = 0
        high = 0
        medium = 0
        low = 0
        
        # Frontend vulnerabilities - summary'den al
        if frontend_results:
            summary = frontend_results.get("metadata", {}) or frontend_results.get("summary", {})
            if summary:
                total_vulns += summary.get("total", 0)
                critical += summary.get("critical", 0)
                high += summary.get("high", 0)
                medium += summary.get("moderate", 0) or summary.get("medium", 0)
                low += summary.get("low", 0)
        
        # Backend vulnerabilities - summary'den al
        if backend_results:
            summary = backend_results.get("summary", {})
            if summary:
                total_vulns += summary.get("total", 0)
                # pip-audit severity breakdown yok, sadece total
                # critical, high, medium, low = 0
        
        # OWASP ZAP vulnerabilities - summary'den al
        if owasp_zap_results and "summary" in owasp_zap_results:
            summary = owasp_zap_results["summary"]
            if summary:
                total_vulns += summary.get("total", 0)
                critical += summary.get("critical", 0)
                high += summary.get("high", 0)
                medium += summary.get("medium", 0)
                low += summary.get("low", 0)
        
        # Nuclei vulnerabilities - summary'den al
        if nuclei_results and "summary" in nuclei_results:
            summary = nuclei_results["summary"]
            if summary:
                total_vulns += summary.get("total", 0)
                critical += summary.get("critical", 0)
                high += summary.get("high", 0)
                medium += summary.get("medium", 0)
                low += summary.get("low", 0)
        
        # Trivy vulnerabilities - summary'den al (containers + images)
        if trivy_results and "summary" in trivy_results:
            summary = trivy_results["summary"]
            if summary:
                total_vulns += summary.get("total", 0)
                critical += summary.get("critical", 0)
                high += summary.get("high", 0)
                medium += summary.get("medium", 0)
                low += summary.get("low", 0)
        
        scan.total_vulnerabilities = total_vulns
        scan.critical_count = critical
        scan.high_count = high
        scan.medium_count = medium
        scan.low_count = low
        scan.status = ScanStatus.COMPLETED
        scan.completed_at = datetime.utcnow()
        scan_repo.update(scan)
        
        logger.info(
            f"Vulnerability scan completed: {total_vulns} vulnerabilities found "
            f"(Critical: {critical}, High: {high}, Medium: {medium}, Low: {low})"
        )
        
        # Audit log ve WebSocket notification
        try:
            from app.core.audit import AuditService
            import requests
            
            # Kullanıcı bilgisini al (scan'i başlatan kullanıcı)
            username = scan.created_by if hasattr(scan, 'created_by') and scan.created_by else None
            
            # Audit log
            AuditService.log_action(
                db=db,
                user_id=None,  # Celery task içinde user_id yok, username details'te
                action="vulnerability_scan_completed",
                resource_type="vulnerability_scan",
                resource_id=str(scan.id),
                details={
                    "scan_id": scan.id,
                    "status": "completed",
                    "total_vulnerabilities": total_vulns,
                    "critical": critical,
                    "high": high,
                    "medium": medium,
                    "low": low,
                    "tools": tools or ["owasp_zap", "nuclei", "trivy"],
                    "scan_mode": scan_mode,
                    "username": username  # Kullanıcı bilgisini ekle
                }
            )
            
            # WebSocket notification - HTTP request ile FastAPI process'ine gönder (process separation sorunu çözümü)
            if username:
                try:
                    backend_url = os.getenv("FASTAPI_BACKEND_URL", "http://fastapi-backend:8000")
                    notification_url = f"{backend_url}/api/v1/dev-tools/internal/notifications/vulnerability-scan"
                    
                    notification_data = {
                        "username": username,
                        "event_type": "vulnerability_scan_completed",
                        "data": {
                            "scan_id": scan.id,
                            "status": "completed",
                            "total_vulnerabilities": total_vulns,
                            "critical": critical,
                            "high": high,
                            "medium": medium,
                            "low": low,
                            "message_tr": f"Vulnerability taraması tamamlandı. {total_vulns} zafiyet bulundu (Kritik: {critical}, Yüksek: {high}, Orta: {medium}, Düşük: {low}).",
                            "message_en": f"Vulnerability scan completed. {total_vulns} vulnerabilities found (Critical: {critical}, High: {high}, Medium: {medium}, Low: {low})."
                        }
                    }
                    
                    headers = {
                        "X-Internal-Token": settings.INTERNAL_API_TOKEN,
                        "Content-Type": "application/json"
                    }
                    
                    response = requests.post(
                        notification_url,
                        json=notification_data,
                        headers=headers,
                        timeout=5.0
                    )
                    response.raise_for_status()
                    logger.info(f"Vulnerability scan notification sent to user: {username}")
                except Exception as e:
                    logger.warning(f"Failed to send vulnerability scan notification: {e}", exc_info=True)
        
        except Exception as e:
            logger.warning(f"Failed to log audit or send notification for vulnerability scan: {e}", exc_info=True)
        
    except Exception as e:
        logger.error(f"run_vulnerability_scan_task failed: {e}", exc_info=True)
        if scan:
            scan.status = ScanStatus.FAILED
            scan.error_message = str(e)
            scan.completed_at = datetime.utcnow()
            scan_repo.update(scan)
            
            # Audit log ve WebSocket notification (FAILED durumu için)
            try:
                from app.core.audit import AuditService
                import requests
                
                # Kullanıcı bilgisini al (scan'i başlatan kullanıcı)
                username = scan.created_by if hasattr(scan, 'created_by') and scan.created_by else None
                
                # Audit log
                AuditService.log_action(
                    db=db,
                    user_id=None,  # Celery task içinde user_id yok, username details'te
                    action="vulnerability_scan_failed",
                    resource_type="vulnerability_scan",
                    resource_id=str(scan.id),
                    details={
                        "scan_id": scan.id,
                        "status": "failed",
                        "error_message": str(e)[:500],  # Limit error message length
                        "username": username  # Kullanıcı bilgisini ekle
                    }
                )
                
                # WebSocket notification - HTTP request ile FastAPI process'ine gönder (process separation sorunu çözümü)
                if username:
                    try:
                        backend_url = os.getenv("FASTAPI_BACKEND_URL", "http://fastapi-backend:8000")
                        notification_url = f"{backend_url}/api/v1/dev-tools/internal/notifications/vulnerability-scan"
                        
                        notification_data = {
                            "username": username,
                            "event_type": "vulnerability_scan_failed",
                            "data": {
                                "scan_id": scan.id,
                                "status": "failed",
                                "error_message": str(e)[:500],
                                "message_tr": f"Vulnerability taraması başarısız oldu: {str(e)[:200]}",
                                "message_en": f"Vulnerability scan failed: {str(e)[:200]}"
                            }
                        }
                        
                        headers = {
                            "X-Internal-Token": settings.INTERNAL_API_TOKEN,
                            "Content-Type": "application/json"
                        }
                        
                        response = requests.post(
                            notification_url,
                            json=notification_data,
                            headers=headers,
                            timeout=5.0
                        )
                        response.raise_for_status()
                        logger.info(f"Vulnerability scan failure notification sent to user: {username}")
                    except Exception as e2:
                        logger.warning(f"Failed to send vulnerability scan failure notification: {e2}", exc_info=True)
            
            except Exception as e2:
                logger.warning(f"Failed to log audit or send notification for failed vulnerability scan: {e2}", exc_info=True)
    finally:
        db.close()


# Periodic task schedule - dinamik olarak settings'den alınır
def setup_beat_schedule():
    """Setup Celery Beat schedule dynamically from settings"""
    dashboard_refresh_interval = get_dashboard_refresh_interval_seconds()
    
    return {
        "sync-vcenters-every-5-minutes": {
            "task": "sync_vcenters",
            "schedule": 300.0,  # 5 dakika
        },
        "refresh-dashboard-caches-hourly": {
            "task": "refresh_dashboard_caches",
            "schedule": 3600.0,  # her saat başı
        },
        "refresh-dashboard-data-dynamic": {
            "task": "refresh_dashboard_data",
            "schedule": float(dashboard_refresh_interval),  # Settings'den alınan değer (dakika -> saniye)
        },
        "refresh-dashboard-data-168h-hourly": {
            "task": "refresh_dashboard_data_168h",
            "schedule": 3600.0,  # 1 saat - 168 saat (1 hafta) için static
        },
        "cleanup-expired-sessions-every-5-minutes": {
            "task": "cleanup_expired_sessions",
            "schedule": 300.0,  # 5 dakika
        },
        "update-all-vm-disk-sizes-morning": {
            "task": "update_all_vm_disk_sizes",
            "schedule": crontab(hour=7, minute=0),  # Sabah 07:00
        },
        "update-all-vm-disk-sizes-evening": {
            "task": "update_all_vm_disk_sizes",
            "schedule": crontab(hour=23, minute=59),  # Akşam 23:59
        },
        "rotate-encryption-key-daily": {
            "task": "rotate_encryption_key",
            "schedule": crontab(hour=2, minute=0),  # Her gün 02:00'da kontrol et
        },
        "run-vulnerability-scan-daily": {
            "task": "run_vulnerability_scan",
            "schedule": crontab(hour=2, minute=0),  # Her gün 02:00'da otomatik scan (passive, spider yok, cache kullan)
            "kwargs": {"scan_mode": "passive", "run_spider": False}
        },
        "run-vulnerability-scan-weekly-spider": {
            "task": "run_vulnerability_scan",
            "schedule": crontab(hour=2, minute=0, day_of_week=6),  # Her Pazar 02:00'da spider scan (cache güncelleme)
            "kwargs": {"scan_mode": "passive", "run_spider": True}
        },
        "cleanup-tagging-sessions": {
            "task": "cleanup_tagging_sessions",
            "schedule": 60.0,  # 1 dakika - session pool cleanup
        },
    }


# Beat schedule'ı dinamik olarak ayarla
celery_app.conf.beat_schedule = setup_beat_schedule()

