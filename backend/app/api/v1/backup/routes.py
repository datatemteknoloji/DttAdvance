"""
Backup Routes
Veritabanı backup/restore işlemleri için API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Response, status
from fastapi.security import HTTPBearer
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
import base64
import hashlib
import json
import redis
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.dependencies import get_current_root_user
from app.core.config import settings
from app.models.user import User
from app.services.backup_service import BackupService
from app.core.audit import AuditService
from app.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(tags=["backup"])

# Redis client for import progress
_redis_client = None

def get_redis_client():
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB)
    return _redis_client


class DatabaseInfo(BaseModel):
    name: str
    host: str
    port: int
    dbname: str
    description: str


class BulkExportRequest(BaseModel):
    database_names: List[str]
    format_type: str = BackupService.FORMAT_CUSTOM  # "plain" veya "custom"
    compress: bool = True  # Plain format için gzip sıkıştırma


class BulkImportItem(BaseModel):
    database_name: str
    filename: str


@router.get("/databases", response_model=List[DatabaseInfo])
async def list_databases(
    current_user: User = Depends(get_current_root_user)
):
    """Mevcut veritabanlarının listesini getir (sadece root)"""
    try:
        databases = BackupService.list_databases()
        return databases
    except Exception as e:
        logger.error(f"Error listing databases: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Veritabanı listesi alınamadı: {str(e)}"
        )


@router.post("/export/bulk")
async def export_bulk_databases(
    request: BulkExportRequest,
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """Birden fazla veritabanını export et ve ZIP arşivi oluştur (sadece root)"""
    try:
        # Format kontrolü
        if request.format_type not in [BackupService.FORMAT_PLAIN, BackupService.FORMAT_CUSTOM]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Geçersiz format: {request.format_type}. 'plain' veya 'custom' olmalı."
            )
        
        if not request.database_names:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="En az bir veritabanı seçilmelidir"
            )
        
        # Veritabanlarını kontrol et
        invalid_dbs = []
        for db_name in request.database_names:
            if not BackupService.get_database_config(db_name):
                invalid_dbs.append(db_name)
        
        if invalid_dbs:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Geçersiz veritabanları: {', '.join(invalid_dbs)}"
            )
        
        # Bulk export
        zip_data, bulk_metadata = BackupService.export_bulk_databases(
            request.database_names,
            format_type=request.format_type,
            compress=request.compress
        )
        
        # Dosya adı
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"datacop_backup_{timestamp}.zip"
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="backup_export_bulk",
            resource_type="database",
            resource_id=None,
            details={
                "database_names": request.database_names,
                "format": request.format_type,
                "file_size": len(zip_data),
                "filename": filename,
                "timestamp": timestamp,
                "database_count": len(request.database_names),
                "successful": bulk_metadata.get("successful", 0),
                "failed": bulk_metadata.get("failed", 0)
            }
        )
        
        # Response
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f"attachment; filename={filename}",
                "Content-Length": str(len(zip_data)),
                "X-Backup-Format": request.format_type,
                "Access-Control-Expose-Headers": "Content-Disposition, X-Backup-Format, X-Backup-Count"
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in bulk export: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Toplu export işlemi başarısız: {str(e)}"
        )


@router.post("/export/{db_name}")
async def export_database(
    db_name: str,
    format_type: str = "custom",  # "plain" veya "custom"
    parallel_jobs: int = 1,  # Custom format için parallel jobs (1-8)
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """Tek veritabanını export et (sadece root)"""
    try:
        # Format kontrolü
        if format_type not in [BackupService.FORMAT_PLAIN, BackupService.FORMAT_CUSTOM]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Geçersiz format: {format_type}. 'plain' veya 'custom' olmalı."
            )
        
        # Parallel jobs kontrolü
        if format_type == BackupService.FORMAT_CUSTOM:
            parallel_jobs = max(1, min(8, parallel_jobs))
        else:
            parallel_jobs = 1
        
        # Veritabanı var mı kontrol et
        db_config = BackupService.get_database_config(db_name)
        if not db_config:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Veritabanı bulunamadı: {db_name}"
            )
        
        # Export işlemi
        backup_data, metadata = BackupService.export_database(
            db_name,
            format_type=format_type,
            compress=True if format_type == BackupService.FORMAT_PLAIN else False,  # Plain format için compress
            parallel_jobs=parallel_jobs
        )
        
        # Dosya adı
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        extension = ".dump" if format_type == BackupService.FORMAT_CUSTOM else ".sql.gz"
        filename = f"{db_name}_backup_{timestamp}{extension}"
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="backup_export",
            resource_type="database",
            resource_id=db_name,
            details={
                "database_name": db_name,
                "format": format_type,
                "file_size": len(backup_data),
                "checksum": metadata["checksum"],
                "filename": filename,
                "parallel_jobs": parallel_jobs,
                "timestamp": timestamp
            }
        )
        
        # Response
        return Response(
            content=backup_data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename={filename}",
                "Content-Length": str(len(backup_data)),
                "X-Backup-Checksum": metadata["checksum"],
                "X-Backup-Format": format_type,
                "X-Backup-Version": metadata.get("version", "1.0"),
                "Access-Control-Expose-Headers": "Content-Disposition, X-Backup-Checksum, X-Backup-Format, X-Backup-Timestamp, X-Backup-Version"
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error exporting database {db_name}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Export işlemi başarısız: {str(e)}"
        )


@router.post("/import/{db_name}")
async def import_database(
    db_name: str,
    file: UploadFile = File(..., description="Backup dosyası (.sql.gz veya .dump)"),
    parallel_jobs: int = 4,  # Parallel restore jobs (custom format için, 1-8)
    async_mode: bool = True,  # Asenkron import (Celery task ile) - varsayılan True
    language: str = "tr",  # Kullanıcı dili (TR/EN)
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """
    Tek veritabanına backup'ı import et (sadece root).
    
    async_mode=True (varsayılan): Import Celery task olarak arka planda çalışır, task_id döner.
    async_mode=False: Senkron import (eski davranış), sonuç beklenip döner.
    language: Kullanıcı dili (tr/en) - progress mesajları için
    """
    try:
        # Parallel jobs kontrolü
        parallel_jobs = max(1, min(8, parallel_jobs))
        
        # Veritabanı var mı kontrol et
        db_config = BackupService.get_database_config(db_name)
        if not db_config:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Veritabanı bulunamadı: {db_name}"
            )
        
        # Dosya formatını kontrol et
        filename = file.filename or ""
        if not filename or not (filename.endswith('.sql.gz') or filename.endswith('.gz') or filename.endswith('.dump')):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Backup dosyası .sql.gz, .gz veya .dump formatında olmalıdır"
            )
        
        # Dosyayı oku
        backup_data = await file.read()
        
        if not backup_data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Backup dosyası boş"
            )
        
        # Format belirleme: Önce dosya içeriğinden tespit et, yoksa uzantıdan
        format_type = None
        
        # Metadata oluştur
        checksum = hashlib.sha256(backup_data).hexdigest()
        
        # Encryption kontrolü: Backup dosyası base64 encoded ve Fernet encrypted olabilir
        is_encrypted = False
        decrypted_for_format_check = None
        
        try:
            # Base64 decode dene
            decoded = base64.b64decode(backup_data)
            # Fernet decrypt dene (sadece kontrol için, gerçek decrypt import_database'de yapılacak)
            from app.core.security import get_encryption_key
            from cryptography.fernet import Fernet
            key = get_encryption_key()
            f = Fernet(key)
            # Decrypt dene (sadece format kontrolü için)
            decrypted_for_format_check = f.decrypt(decoded, ttl=None)  # ttl=None ile expiration kontrolü yapmadan dene
            is_encrypted = True
        except Exception:
            # Base64 decode veya Fernet decrypt başarısız, encrypted değil
            is_encrypted = False
            decrypted_for_format_check = backup_data
        
        # Format tespiti: Dosya içeriğinden
        if decrypted_for_format_check:
            format_type = BackupService.detect_backup_format(decrypted_for_format_check)
        else:
            # Decrypt edilemedi, uzantıya göre varsayılan kullan
            format_type = BackupService.FORMAT_CUSTOM if filename.endswith('.dump') else BackupService.FORMAT_PLAIN
        
        metadata = {
            "format": format_type,
            "checksum": checksum,
            "size": len(backup_data),
            "encrypted": is_encrypted
        }
        
        # Eğer encrypted ise encryption_version ekle
        if is_encrypted:
            metadata["encryption_version"] = "1.0"
        
        # Backup dosyasını validate et
        is_valid, validation_message = BackupService.validate_backup_file(backup_data, metadata)
        if not is_valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Geçersiz backup dosyası: {validation_message}"
            )
        
        # ASYNC MODE: Celery task ile arka planda çalıştır
        if async_mode:
            from celery_app import import_database_async_task
            
            # Backup data'yı base64 encode et (Celery JSON serialization için)
            backup_data_b64 = base64.b64encode(backup_data).decode('utf-8')
            
            # Celery task'ı başlat
            task = import_database_async_task.delay(
                db_name=db_name,
                backup_data_b64=backup_data_b64,
                metadata=metadata,
                parallel_jobs=parallel_jobs,
                user_id=current_user.id if current_user.id <= 1000000 else None,  # AD user için None
                username=current_user.username,
                language=language  # Kullanıcı dili (TR/EN)
            )
            
            logger.info(f"Import task queued: {task.id} for database: {db_name} by user: {current_user.username}")
            
            # Initial progress'i Redis'e yaz
            redis_client = get_redis_client()
            progress_data = {
                "task_id": task.id,
                "db_name": db_name,
                "status": "queued",
                "progress": 5,
                "message": f"Import kuyruğa alındı: {db_name}",
                "updated_at": datetime.utcnow().isoformat(),
            }
            redis_client.setex(f"import_task:{task.id}", 3600, json.dumps(progress_data))
            
            return {
                "success": True,
                "async": True,
                "task_id": task.id,
                "message": f"Import işlemi başlatıldı: {db_name}",
                "status_url": f"/api/v1/backup/import/status/{task.id}"
            }
        
        # SYNC MODE: Eski davranış (geriye uyumluluk için)
        # Import işlemi başladı - log
        logger.info(f"Import started (sync) for database: {db_name} by user: {current_user.username}")
        
        # Import işlemi
        result = BackupService.import_database(
            db_name, 
            backup_data,
            metadata=metadata,
            parallel_jobs=parallel_jobs
        )
        
        # Import tamamlandı - log
        logger.info(f"Import completed for database: {db_name}, success: {result['success']}, errors: {result.get('error_count', 0)}")
        
        # Audit log (try-except ile sarmala - hata durumunda da çalışsın)
        try:
            AuditService.log_action(
                db=db,
                user_id=current_user.id,
                action="backup_import",
                resource_type="database",
                resource_id=db_name,
                details={
                    "database_name": db_name,
                    "format": format_type,
                    "file_size": len(backup_data),
                    "filename": filename,
                    "parallel_jobs": parallel_jobs,
                    "success": result["success"],
                    "error_count": result.get("error_count", 0),
                    "warnings_count": result.get("stats", {}).get("warnings_count", 0),
                    "errors": result.get("errors", [])
                }
            )
        except Exception as audit_error:
            logger.warning(f"Audit log failed for backup import: {audit_error}", exc_info=True)
            # Audit log hatası import işlemini etkilemesin
        
        # Response
        if result["success"]:
            response_data = {
                "success": True,
                "async": False,
                "message": result["message"],
                "error_count": result.get("error_count", 0),
                "warnings_count": result.get("stats", {}).get("warnings_count", 0),
                "non_critical_errors_count": result.get("stats", {}).get("non_critical_errors_count", len(result.get("non_critical_errors", []))),
            }
            
            if result.get("error_count", 0) > 0:
                response_data["errors"] = result.get("errors", [])
            
            if result.get("non_critical_errors", []):
                response_data["non_critical_errors"] = result.get("non_critical_errors", [])
            
            if result.get("warnings", []):
                response_data["warnings"] = result.get("warnings", [])
            
            if result.get("stats"):
                response_data["stats"] = result.get("stats")
            
            return response_data
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=result.get("message", "Import işlemi başarısız")
            )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error importing database {db_name}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Import işlemi başarısız: {str(e)}"
        )


@router.get("/import/status/{task_id}")
async def get_import_status(
    task_id: str,
    current_user: User = Depends(get_current_root_user)
):
    """
    Asenkron import işleminin durumunu getir.
    
    Redis'ten task progress'i okur ve döner.
    """
    try:
        redis_client = get_redis_client()
        progress_key = f"import_task:{task_id}"
        progress_data = redis_client.get(progress_key)
        
        if not progress_data:
            # Redis'te yok, Celery task durumunu kontrol et
            from celery_app import celery_app
            task_result = celery_app.AsyncResult(task_id)
            
            if task_result.state == 'PENDING':
                return {
                    "task_id": task_id,
                    "status": "pending",
                    "progress": 0,
                    "message": "Task kuyruğunda bekliyor..."
                }
            elif task_result.state == 'SUCCESS':
                result = task_result.result
                return {
                    "task_id": task_id,
                    "status": "completed",
                    "progress": 100,
                    "message": "Import tamamlandı",
                    "result": result
                }
            elif task_result.state == 'FAILURE':
                return {
                    "task_id": task_id,
                    "status": "error",
                    "progress": 100,
                    "message": str(task_result.info) if task_result.info else "Import başarısız"
                }
            else:
                return {
                    "task_id": task_id,
                    "status": task_result.state.lower(),
                    "progress": 50,
                    "message": f"Task durumu: {task_result.state}"
                }
        
        return json.loads(progress_data)
        
    except Exception as e:
        logger.error(f"Error getting import status for {task_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Import durumu alınamadı: {str(e)}"
        )


@router.post("/import/bulk")
async def import_bulk_databases(
    files: List[UploadFile] = File(..., description="Backup dosyaları (.sql.gz veya .dump)"),
    parallel_jobs: int = 4,  # Parallel restore jobs (custom format için)
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """Birden fazla veritabanına backup'ı import et (sadece root)"""
    try:
        # Parallel jobs kontrolü
        parallel_jobs = max(1, min(8, parallel_jobs))
        
        if not files:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="En az bir backup dosyası yüklenmelidir"
            )
        
        # Metadata dosyasını bul (eğer varsa)
        metadata_file = None
        bulk_metadata = None
        
        for file in files:
            if file.filename == "backup_metadata.json":
                metadata_file = file
                metadata_content = await file.read()
                bulk_metadata = json.loads(metadata_content.decode('utf-8'))
                break
        
        results = []
        
        for file in files:
            # Metadata dosyasını atla
            if file.filename == "backup_metadata.json":
                continue
            
            try:
                # Dosya adından veritabanı adını çıkar
                filename = file.filename or ""
                db_name = None
                
                # Dosya adından veritabanı adını parse et
                if "_backup_" in filename:
                    db_name = filename.split("_backup_")[0]
                elif filename.endswith(".sql.gz"):
                    db_name = filename.replace(".sql.gz", "")
                elif filename.endswith(".dump"):
                    db_name = filename.replace(".dump", "")
                elif filename.endswith(".gz"):
                    db_name = filename.replace(".gz", "")
                
                if not db_name:
                    results.append({
                        "filename": filename,
                        "success": False,
                        "message": "Dosya adından veritabanı adı çıkarılamadı"
                    })
                    continue
                
                # Veritabanı var mı kontrol et
                if not BackupService.get_database_config(db_name):
                    results.append({
                        "filename": filename,
                        "database_name": db_name,
                        "success": False,
                        "message": f"Veritabanı bulunamadı: {db_name}"
                    })
                    continue
                
                # Dosyayı oku
                backup_data = await file.read()
                
                if not backup_data:
                    results.append({
                        "filename": filename,
                        "database_name": db_name,
                        "success": False,
                        "message": "Backup dosyası boş"
                    })
                    continue
                
                # Metadata bul (bulk metadata'dan veya dosya adından)
                metadata = None
                if bulk_metadata and db_name in bulk_metadata:
                    # Metadata.json'dan al (zaten encrypted bilgisi var)
                    metadata = bulk_metadata[db_name]
                else:
                    # Format belirleme: Önce dosya içeriğinden tespit et, yoksa uzantıdan
                    format_type = None
                    checksum = hashlib.sha256(backup_data).hexdigest()
                    
                    # Encryption kontrolü: Backup dosyası base64 encoded ve Fernet encrypted olabilir
                    is_encrypted = False
                    decrypted_for_format_check = None
                    
                    try:
                        # Base64 decode dene
                        decoded = base64.b64decode(backup_data)
                        # Fernet decrypt dene (sadece kontrol için)
                        from app.core.security import get_encryption_key
                        from cryptography.fernet import Fernet
                        key = get_encryption_key()
                        f = Fernet(key)
                        decrypted_for_format_check = f.decrypt(decoded, ttl=None)  # ttl=None ile expiration kontrolü yapmadan dene
                        is_encrypted = True
                    except Exception:
                        # Base64 decode veya Fernet decrypt başarısız, encrypted değil
                        is_encrypted = False
                        decrypted_for_format_check = backup_data
                    
                    # Format tespiti: Dosya içeriğinden
                    if decrypted_for_format_check:
                        format_type = BackupService.detect_backup_format(decrypted_for_format_check)
                    else:
                        # Decrypt edilemedi, uzantıya göre varsayılan kullan
                        format_type = BackupService.FORMAT_CUSTOM if filename.endswith('.dump') else BackupService.FORMAT_PLAIN
                    
                    metadata = {
                        "format": format_type,
                        "checksum": checksum,
                        "size": len(backup_data),
                        "encrypted": is_encrypted
                    }
                    
                    # Eğer encrypted ise encryption_version ekle
                    if is_encrypted:
                        metadata["encryption_version"] = "1.0"
                
                # Backup dosyasını validate et
                is_valid, validation_message = BackupService.validate_backup_file(backup_data, metadata)
                if not is_valid:
                    results.append({
                        "filename": filename,
                        "database_name": db_name,
                        "success": False,
                        "message": f"Geçersiz backup dosyası: {validation_message}"
                    })
                    continue
                
                # Import işlemi
                result = BackupService.import_database(
                    db_name, 
                    backup_data,
                    metadata=metadata,
                    parallel_jobs=parallel_jobs
                )
                
                results.append({
                    "filename": filename,
                    "database_name": db_name,
                    "success": result["success"],
                    "message": result["message"],
                    "error_count": result.get("error_count", 0),
                    "warnings_count": result.get("stats", {}).get("warnings_count", 0),
                    "errors": result.get("errors", []),
                    "warnings": result.get("warnings", [])
                })
                
                # Audit log (her dosya için)
                AuditService.log_action(
                    db=db,
                    user_id=current_user.id,
                    action="backup_import_bulk",
                    resource_type="database",
                    resource_id=db_name,
                    details={
                        "database_name": db_name,
                        "format": metadata.get("format", "plain") if metadata else "plain",
                        "file_size": len(backup_data),
                        "filename": filename,
                        "parallel_jobs": parallel_jobs,
                        "success": result["success"],
                        "error_count": result.get("error_count", 0),
                        "warnings_count": result.get("stats", {}).get("warnings_count", 0)
                    }
                )
                
            except Exception as e:
                logger.error(f"Error importing file {file.filename}: {str(e)}")
                results.append({
                    "filename": file.filename or "unknown",
                    "success": False,
                    "message": f"Import hatası: {str(e)}"
                })
        
        # Özet
        success_count = sum(1 for r in results if r.get("success", False))
        total_count = len(results)
        
        return {
            "success": success_count > 0,
            "message": f"{success_count}/{total_count} veritabanı başarıyla import edildi",
            "total": total_count,
            "success_count": success_count,
            "failed_count": total_count - success_count,
            "results": results
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in bulk import: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Toplu import işlemi başarısız: {str(e)}"
        )

