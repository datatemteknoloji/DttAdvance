"""
Email Routes
Endpoints for SMTP configuration and email notification preferences
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field, EmailStr, model_validator, field_validator
from typing import Optional

from app.core.database import get_db
from app.core.dependencies import get_current_admin, get_current_root_user, get_current_user
from app.models.user import User
from app.services.email_service import EmailService
from app.repositories.email_notification_preferences_repository import EmailNotificationPreferencesRepository
from app.core.logging import get_logger
from app.core.audit import AuditService

logger = get_logger(__name__)
router = APIRouter(prefix="/email", tags=["email"])


# ==================== Schemas ====================

class SMTPConfigResponse(BaseModel):
    """SMTP configuration response"""
    smtp_server: Optional[str] = None
    smtp_port: Optional[int] = None
    use_tls: Optional[bool] = None
    use_ssl: Optional[bool] = None
    from_email: Optional[str] = None
    from_name: Optional[str] = None
    to_email: Optional[str] = None  # Bildirim e-postalarının gönderileceği adres
    # Username and password are not returned for security


class SMTPConfigUpdateRequest(BaseModel):
    """Request to update SMTP configuration"""
    smtp_server: str = Field(..., max_length=255)
    smtp_port: int = Field(..., ge=1, le=65535)
    use_tls: bool = True
    use_ssl: bool = False
    username: str = Field(..., max_length=255)
    password: str = Field(..., max_length=255)
    from_email: Optional[EmailStr] = Field(None, max_length=255)  # Opsiyonel, girilmezse otomatik noreply@ oluşturulur
    from_name: str = Field(..., max_length=255)
    to_email: EmailStr = Field(..., max_length=255)  # Tek e-posta adresi (tüm bildirimler buraya gönderilir)
    
    @field_validator('from_email', mode='before')
    @classmethod
    def validate_from_email(cls, v):
        """Boş string'i None'a çevir (opsiyonel alan için)"""
        if v == "" or v is None:
            return None
        return v
    
    @model_validator(mode='after')
    def validate_tls_ssl(self):
        """TLS ve SSL aynı anda seçilemez"""
        if self.use_tls and self.use_ssl:
            raise ValueError("TLS ve SSL aynı anda seçilemez. Sadece birini seçin: TLS (port 587) veya SSL (port 465)")
        return self


class SMTPStatusResponse(BaseModel):
    """SMTP status response"""
    enabled: bool
    configured: bool


class SMTPTestRequest(BaseModel):
    """Request to test SMTP connection"""
    smtp_server: Optional[str] = None
    smtp_port: Optional[int] = None
    use_tls: Optional[bool] = None
    use_ssl: Optional[bool] = None
    username: Optional[str] = None
    password: Optional[str] = None


class SMTPTestResponse(BaseModel):
    """Response for SMTP connection test"""
    success: bool
    message: Optional[str] = None
    error: Optional[str] = None


class EmailNotificationPreferencesResponse(BaseModel):
    """Email notification preferences response"""
    vm_power_state: bool
    problem_alerts: bool
    backup_completion: bool
    security_events: bool
    vcenter_sync_failures: bool
    announcement_created: bool


class EmailNotificationPreferencesUpdateRequest(BaseModel):
    """Request to update email notification preferences"""
    vm_power_state: Optional[bool] = None
    problem_alerts: Optional[bool] = None
    backup_completion: Optional[bool] = None
    security_events: Optional[bool] = None
    vcenter_sync_failures: Optional[bool] = None
    announcement_created: Optional[bool] = None


# ==================== SMTP Configuration Endpoints ====================

@router.get("/smtp/config", response_model=SMTPConfigResponse)
async def get_smtp_config(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get SMTP configuration (admin/root only, readonly for admin)"""
    email_service = EmailService(db)
    config = email_service.get_smtp_config()
    
    if not config:
        return SMTPConfigResponse()
    
    # Don't return username/password
    return SMTPConfigResponse(
        smtp_server=config.get("smtp_server"),
        smtp_port=config.get("smtp_port"),
        use_tls=config.get("use_tls"),
        use_ssl=config.get("use_ssl"),
        from_email=config.get("from_email"),
        from_name=config.get("from_name"),
        to_email=config.get("to_email")
    )


@router.put("/smtp/config", response_model=SMTPConfigResponse)
async def update_smtp_config(
    request: SMTPConfigUpdateRequest,
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """Update SMTP configuration (root only)"""
    email_service = EmailService(db)
    
    # Normalize username and password (remove non-breaking spaces and whitespace)
    # Note: email_service.save_smtp_config() also normalizes, but we do it here for consistency
    username = request.username.strip() if request.username else ""
    username = username.replace('\xa0', ' ').replace('\u00A0', ' ').strip()
    password = request.password if request.password else ""
    password = password.replace('\xa0', '').replace('\u00A0', '').replace(' ', '').replace('\t', '').replace('\n', '').replace('\r', '')
    
    config = {
        "smtp_server": request.smtp_server,
        "smtp_port": request.smtp_port,
        "use_tls": request.use_tls,
        "use_ssl": request.use_ssl,
        "username": username,  # Use normalized username
        "password": password,  # Use normalized password
        "from_email": request.from_email,  # None olabilir (opsiyonel)
        "from_name": request.from_name,
        "to_email": request.to_email
    }
    
    email_service.save_smtp_config(config)
    
    # Audit log
    AuditService.log_action(
        db=db,
        user_id=current_user.id,
        action="smtp_config_updated",
        resource_type="smtp_config",
        resource_id=None,
        details={"smtp_server": request.smtp_server, "from_email": request.from_email}
    )
    
    # Return config without sensitive data
    return SMTPConfigResponse(
        smtp_server=request.smtp_server,
        smtp_port=request.smtp_port,
        use_tls=request.use_tls,
        use_ssl=request.use_ssl,
        from_email=request.from_email,
        from_name=request.from_name,
        to_email=request.to_email
    )


@router.get("/smtp/status", response_model=SMTPStatusResponse)
async def get_smtp_status(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get SMTP status (admin/root only)"""
    email_service = EmailService(db)
    enabled = email_service.is_smtp_enabled()
    configured = email_service.get_smtp_config() is not None
    
    return SMTPStatusResponse(
        enabled=enabled,
        configured=configured
    )


@router.put("/smtp/enabled")
async def update_smtp_enabled(
    enabled: bool,
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """Enable or disable SMTP (root only)"""
    email_service = EmailService(db)
    email_service.set_smtp_enabled(enabled)
    
    # Audit log
    AuditService.log_action(
        db=db,
        user_id=current_user.id,
        action="smtp_enabled_updated",
        resource_type="smtp_config",
        resource_id=None,
        details={"enabled": enabled}
    )
    
    return {"enabled": enabled, "message": f"SMTP {'enabled' if enabled else 'disabled'}"}


@router.post("/smtp/test", response_model=SMTPTestResponse)
async def test_smtp_connection(
    request: Optional[SMTPTestRequest] = None,
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """Test SMTP connection (root only)"""
    email_service = EmailService(db)
    
    # If request provided, use it; otherwise use saved config
    if request:
        # Get saved config for email addresses (to_email, from_email, from_name)
        saved_config = email_service.get_smtp_config()
        # Normalize username and password (remove non-breaking spaces and whitespace)
        username = request.username.strip() if request.username else ""
        username = username.replace('\xa0', ' ').replace('\u00A0', ' ').strip()
        password = request.password if request.password else ""
        password = password.replace('\xa0', '').replace('\u00A0', '').replace(' ', '').replace('\t', '').replace('\n', '').replace('\r', '')
        config = {
            "smtp_server": request.smtp_server,
            "smtp_port": request.smtp_port or 587,
            "use_tls": request.use_tls if request.use_tls is not None else True,
            "use_ssl": request.use_ssl or False,
            "username": username,  # Use normalized username
            "password": password   # Use normalized password
        }
        # Add email addresses from saved config if available
        if saved_config:
            if saved_config.get("to_email"):
                config["to_email"] = saved_config.get("to_email")
            if saved_config.get("from_email"):
                config["from_email"] = saved_config.get("from_email")
            if saved_config.get("from_name"):
                config["from_name"] = saved_config.get("from_name")
        result = email_service.test_smtp_connection(config)
    else:
        result = email_service.test_smtp_connection()
    
    return SMTPTestResponse(
        success=result.get("success", False),
        message=result.get("message"),
        error=result.get("error")
    )


# ==================== Notification Preferences Endpoints ====================

@router.get("/notifications/preferences", response_model=EmailNotificationPreferencesResponse)
async def get_notification_preferences(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get system-wide email notification preferences (admin/root only)"""
    repo = EmailNotificationPreferencesRepository(db)
    prefs = repo.get_system_preferences()
    
    if not prefs:
        # Return default (all false)
        return EmailNotificationPreferencesResponse(
            vm_power_state=False,
            problem_alerts=False,
            backup_completion=False,
            security_events=False,
            vcenter_sync_failures=False,
            announcement_created=False
        )
    
    return EmailNotificationPreferencesResponse(
        vm_power_state=prefs.vm_power_state,
        problem_alerts=prefs.problem_alerts,
        backup_completion=prefs.backup_completion,
        security_events=prefs.security_events,
        vcenter_sync_failures=prefs.vcenter_sync_failures,
        announcement_created=prefs.announcement_created
    )


@router.put("/notifications/preferences", response_model=EmailNotificationPreferencesResponse)
async def update_notification_preferences(
    request: EmailNotificationPreferencesUpdateRequest,
    current_user: User = Depends(get_current_root_user),
    db: Session = Depends(get_db)
):
    """Update system-wide email notification preferences (root only)"""
    repo = EmailNotificationPreferencesRepository(db)
    
    # Get existing preferences to preserve unchanged values
    existing_prefs = repo.get_system_preferences()
    
    # Use existing values if not provided
    vm_power_state = request.vm_power_state if request.vm_power_state is not None else (existing_prefs.vm_power_state if existing_prefs else False)
    problem_alerts = request.problem_alerts if request.problem_alerts is not None else (existing_prefs.problem_alerts if existing_prefs else False)
    backup_completion = request.backup_completion if request.backup_completion is not None else (existing_prefs.backup_completion if existing_prefs else False)
    security_events = request.security_events if request.security_events is not None else (existing_prefs.security_events if existing_prefs else False)
    vcenter_sync_failures = request.vcenter_sync_failures if request.vcenter_sync_failures is not None else (existing_prefs.vcenter_sync_failures if existing_prefs else False)
    announcement_created = request.announcement_created if request.announcement_created is not None else (existing_prefs.announcement_created if existing_prefs else False)
    
    prefs = repo.create_or_update(
        vm_power_state=vm_power_state,
        problem_alerts=problem_alerts,
        backup_completion=backup_completion,
        security_events=security_events,
        vcenter_sync_failures=vcenter_sync_failures,
        announcement_created=announcement_created
    )
    
    # Audit log
    AuditService.log_action(
        db=db,
        user_id=current_user.id,
        action="email_notification_preferences_updated",
        resource_type="email_notification_preferences",
        resource_id=None,
        details={"notification_types": {
            "vm_power_state": vm_power_state,
            "problem_alerts": problem_alerts,
            "backup_completion": backup_completion,
            "security_events": security_events,
            "vcenter_sync_failures": vcenter_sync_failures,
            "announcement_created": announcement_created
        }}
    )
    
    return EmailNotificationPreferencesResponse(
        vm_power_state=prefs.vm_power_state,
        problem_alerts=prefs.problem_alerts,
        backup_completion=prefs.backup_completion,
        security_events=prefs.security_events,
        vcenter_sync_failures=prefs.vcenter_sync_failures,
        announcement_created=prefs.announcement_created
    )

