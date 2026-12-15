from fastapi import APIRouter, Depends, Query, Response, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
from sqlalchemy import or_, cast, String, func
import re
from app.core.database import get_db
from app.core.dependencies import get_current_admin, get_current_user, get_current_root_user
from app.models.user import User, UserRole
from app.models.iam_settings import IAMSettings
from app.repositories.admin_audit_repository import AdminAuditRepository
from app.repositories.customer_audit_repository import CustomerAuditRepository
from app.services.export_service import ExportService
from app.core.audit import AuditService
from app.core.logging import get_logger

router = APIRouter()
logger = get_logger(__name__)


class AuditLogResponse(BaseModel):
    id: int
    user_id: int
    username: str
    action: str
    resource_type: str
    resource_id: Optional[str]
    details: dict
    timestamp: datetime
    
    class Config:
        from_attributes = True


class AuditLogListResponse(BaseModel):
    logs: List[AuditLogResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


@router.get("", response_model=AuditLogListResponse)
async def get_audit_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    user_id: Optional[int] = Query(None),
    action: Optional[str] = Query(None),
    resource_type: Optional[str] = Query(None, description="Filter by resource type"),
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    user_role: Optional[str] = Query(None, description="Filter by user role: 'admin' or 'customer'"),
    username_search: Optional[str] = Query(None, description="Search in username"),
    details_search: Optional[str] = Query(None, description="Search in details"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Audit log listesi - Admin ve Customer logları ayrı tablolardan okunur"""
    from app.models.admin_audit import AdminAuditLog
    from app.models.customer_audit import CustomerAuditLog
    
    # Role göre uygun repository'yi seç
    if user_role and user_role.lower() == 'customer':
        repo = CustomerAuditRepository(db)
        count_query = db.query(CustomerAuditLog).outerjoin(User, CustomerAuditLog.user_id == User.id)
        LogModel = CustomerAuditLog
    else:
        # Default: admin logs
        repo = AdminAuditRepository(db)
        count_query = db.query(AdminAuditLog).outerjoin(User, AdminAuditLog.user_id == User.id)
        LogModel = AdminAuditLog
    
    # Total count için filtreleri uygula
    if user_id:
        count_query = count_query.filter(LogModel.user_id == user_id)
    if action:
        # Basit case-insensitive arama (ilike zaten case-insensitive)
        # Boşlukları ve özel karakterleri normalize et
        # Arama terimini normalize et: boşlukları ve tireleri alt çizgiye çevir, küçük harfe çevir
        normalized_search = re.sub(r'[\s\-_]+', '_', action.lower().strip('_'))
        # Veritabanındaki değeri de normalize et ve karşılaştır
        # Hem normalize edilmiş hem de orijinal arama terimi ile ara
        normalized_db = func.lower(func.replace(func.replace(LogModel.action, ' ', '_'), '-', '_'))
        count_query = count_query.filter(
            or_(
                normalized_db.ilike(f'%{normalized_search}%'),
                func.lower(LogModel.action).ilike(f'%{normalized_search}%'),
                LogModel.action.ilike(f'%{action}%')
            )
        )
    if resource_type:
        # Basit case-insensitive arama (ilike zaten case-insensitive)
        # Boşlukları ve özel karakterleri normalize et
        # Arama terimini normalize et: boşlukları ve tireleri alt çizgiye çevir, küçük harfe çevir
        normalized_search = re.sub(r'[\s\-_]+', '_', resource_type.lower().strip('_'))
        # Veritabanındaki değeri de normalize et ve karşılaştır
        # Hem normalize edilmiş hem de orijinal arama terimi ile ara
        normalized_db = func.lower(func.replace(func.replace(LogModel.resource_type, ' ', '_'), '-', '_'))
        count_query = count_query.filter(
            or_(
                normalized_db.ilike(f'%{normalized_search}%'),
                func.lower(LogModel.resource_type).ilike(f'%{normalized_search}%'),
                LogModel.resource_type.ilike(f'%{resource_type}%')
            )
        )
    if start_date:
        count_query = count_query.filter(LogModel.timestamp >= start_date)
    if end_date:
        count_query = count_query.filter(LogModel.timestamp <= end_date)
    # Username araması: "User" kolonunda görünen değere göre ara
    # "User" kolonu: log.user.username VEYA details['username'] gösterir
    # Arama da aynı mantıkla yapılmalı (hem User.username hem de details['username'])
    # details['username'] kontrolü Python'da yapılacak, bu yüzden total count yaklaşık olacak
    # SQL filtresini kullanmıyoruz çünkü details['username'] kontrolü Python'da yapılacak
    # details_search veya username_search için total count doğru olmayacak (şifrelenmiş alanlar veya details['username'] kontrolü)
    # Bu yüzden repository'den gelen sonuç sayısını kullanacağız
    
    # Total count'u hesapla
    if details_search or username_search:
        # Details/username search için tam sayıyı bilmiyoruz, repository'den gelen sonuç sayısını kullanacağız
        total = None  # Repository'den gelen sonuç sayısını kullan
    else:
        total = count_query.count()
    
    # Logları getir
    logs = repo.get_all(
        skip=skip,
        limit=limit,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        start_date=start_date,
        end_date=end_date,
        username_search=username_search,
        details_search=details_search,
    )
    
    result = []
    for log in logs:
        # Get username safely (şifre çözülmüş details'ten)
        # Sistem tarafından yapılan işlemler için 'system' kullan
        username = 'system'
        details = log.get_details() if hasattr(log, 'get_details') else (log.details or {})
        if hasattr(log, 'user') and log.user:
            username = log.user.username or 'system'
        elif details and isinstance(details, dict) and 'username' in details:
            username_value = details.get('username')
            username = username_value if username_value is not None else 'system'
        
        # Ensure username is always a string, never None
        if not username or username is None:
            username = 'system'
        
        result.append(AuditLogResponse(
            id=log.id,
            user_id=log.user_id or 0,
            username=str(username),  # Ensure it's always a string
            action=log.action,
            resource_type=log.resource_type,
            resource_id=log.resource_id,
            details=details,
            timestamp=log.timestamp,
        ))
    
    # Total count'u güncelle (details_search için repository'den gelen sonuç sayısını kullan)
    if total is None:
        # Details search kullanıldıysa, tüm logları saymak gerekir
        # Performans için yaklaşık sayı kullanıyoruz
        # Daha iyi çözüm: Repository'den total count döndürmek
        all_logs = repo.get_all(
            skip=0,
            limit=100000,  # Tüm logları al
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            start_date=start_date,
            end_date=end_date,
            username_search=username_search,
            details_search=details_search,
        )
        total = len(all_logs)
    
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    
    return AuditLogListResponse(
        logs=result,
        total=total,
        page=skip // limit + 1,
        page_size=limit,
        total_pages=total_pages,
    )


@router.get("/export/{format}")
async def export_audit_logs(
    format: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(10000, ge=1, le=100000),
    user_id: Optional[int] = Query(None),
    action: Optional[str] = Query(None),
    resource_type: Optional[str] = Query(None, description="Filter by resource type"),
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    user_role: Optional[str] = Query(None, description="Filter by user role: 'admin' or 'customer'"),
    username_search: Optional[str] = Query(None, description="Search in username"),
    details_search: Optional[str] = Query(None, description="Search in details"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Export audit logs to CSV, Excel, PDF, or Word"""
    from app.models.admin_audit import AdminAuditLog
    from app.models.customer_audit import CustomerAuditLog
    from fastapi import HTTPException
    
    # Role göre uygun repository'yi seç
    if user_role and user_role.lower() == 'customer':
        repo = CustomerAuditRepository(db)
        LogModel = CustomerAuditLog
    else:
        # Default: admin logs
        repo = AdminAuditRepository(db)
        LogModel = AdminAuditLog
    
    # Logları getir (tüm filtreleri uygula)
    logs = repo.get_all(
        skip=skip,
        limit=limit,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        start_date=start_date,
        end_date=end_date,
        username_search=username_search,
        details_search=details_search,
    )
    
    # Log formatını hazırla
    result = []
    for log in logs:
        # Get username safely (şifre çözülmüş details'ten)
        # Sistem tarafından yapılan işlemler için 'system' kullan
        username = 'system'
        details = log.get_details() if hasattr(log, 'get_details') else (log.details or {})
        if hasattr(log, 'user') and log.user:
            username = log.user.username or 'system'
        elif details and isinstance(details, dict) and 'username' in details:
            username_value = details.get('username')
            username = username_value if username_value is not None else 'system'
        
        # Ensure username is always a string, never None
        if not username or username is None:
            username = 'system'
        
        result.append({
            'id': log.id,
            'username': str(username),  # Ensure it's always a string
            'action': log.action,
            'resource_type': log.resource_type,
            'resource_id': log.resource_id,
            'details': details,
            'timestamp': log.timestamp.isoformat() if log.timestamp else '',
        })
    
    # Export service
    export_service = ExportService(db)
    
    if format == 'csv':
        export_data = export_service.export_audit_logs_to_csv(result)
        media_type = "text/csv"
        filename = "audit_logs.csv"
    elif format == 'excel':
        export_data = export_service.export_audit_logs_to_excel(result)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = "audit_logs.xlsx"
    elif format == 'pdf':
        export_data = export_service.export_audit_logs_to_pdf(result)
        media_type = "application/pdf"
        filename = "audit_logs.pdf"
    elif format == 'word':
        export_data = export_service.export_audit_logs_to_word(result)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        filename = "audit_logs.docx"
    else:
        raise HTTPException(status_code=400, detail="Invalid format. Use csv, excel, pdf, or word")
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="export_audit_logs",
        resource_type="export",
        details={
            "format": format,
            "log_count": len(result),
            "filters": {
                "user_role": user_role,
                "username_search": username_search,
                "details_search": details_search,
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
            }
        },
    )
    
    return Response(
        content=export_data.getvalue(),
        media_type=media_type,
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


class SyslogSettingsResponse(BaseModel):
    enabled: bool


class SyslogSettingsUpdate(BaseModel):
    enabled: bool


@router.get("/syslog-settings", response_model=SyslogSettingsResponse)
async def get_syslog_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Syslog ayarlarını getir - Admin ve Root görebilir"""
    try:
        setting = db.query(IAMSettings).filter(IAMSettings.key == "syslog_enabled").first()
        if setting:
            enabled = setting.get_typed_value() if hasattr(setting, 'get_typed_value') else (setting.value.lower() in ("true", "1", "yes", "on") if setting.value else False)
        else:
            # Default: enabled
            enabled = True
        
        return SyslogSettingsResponse(enabled=enabled)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get syslog settings: {str(e)}")


@router.put("/syslog-settings", response_model=SyslogSettingsResponse)
async def update_syslog_settings(
    settings_data: SyslogSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),  # Sadece root editleyebilir
):
    """Syslog ayarlarını güncelle - Sadece root editleyebilir"""
    try:
        # Önce audit log yaz (IAMSettings henüz güncellenmemiş, syslog handler hala açık)
        # Bu sayede update_syslog_settings action'ı da syslog'a yazılır
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="update_syslog_settings",
            resource_type="settings",
            details={
                "username": current_user.username,
                "enabled": settings_data.enabled
            }
        )
        
        # Şimdi IAMSettings'i güncelle
        setting = db.query(IAMSettings).filter(IAMSettings.key == "syslog_enabled").first()
        
        if setting:
            setting.set_typed_value(settings_data.enabled)
        else:
            setting = IAMSettings(
                key="syslog_enabled",
                value_type="boolean",
                description="Enable/disable syslog for audit logs"
            )
            setting.set_typed_value(settings_data.enabled)
            db.add(setting)
        
        db.commit()
        db.refresh(setting)
        
        # Syslog handler'ı sıfırla (ayar değiştiğinde)
        # Audit log yazıldıktan SONRA handler'ı kapat
        AuditService.reset_syslog_handler()
        
        return SyslogSettingsResponse(enabled=settings_data.enabled)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update syslog settings: {str(e)}")


class AuditLogCreateRequest(BaseModel):
    action: str
    details: str
    resource_type: str
    resource_id: Optional[str] = None


@router.post("/audit-logs")
async def create_audit_log(
    request: AuditLogCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Audit log oluştur (TestHTML5ConsoleDialog için)"""
    try:
        audit_service = AuditService()
        audit_result = audit_service.log_action(
            db=db,
            user_id=current_user.id,
            action=request.action,
            resource_type=request.resource_type,
            resource_id=request.resource_id,
            details={"details": request.details},
        )
        if audit_result:
            logger.info(f"Audit log created: {request.action} by {current_user.username}")
            return {"status": "success", "message": "Audit log created"}
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Audit log oluşturulamadı"
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Audit log creation failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Audit log oluşturulamadı: {str(e)}"
        )
