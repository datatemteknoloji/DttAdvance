"""
SSO Routes
Endpoints for Single Sign-On configuration and management
"""
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional

from app.core.database import get_db
from app.core.dependencies import get_current_admin
from app.models.user import User
from app.services.kerberos_service import KerberosService
from app.services.mfa_service import MFAService
from app.core.logging import get_logger
from app.core.audit import AuditService

logger = get_logger(__name__)
router = APIRouter(prefix="/sso", tags=["sso"])


# ==================== Schemas ====================

class SSOConfigResponse(BaseModel):
    """SSO configuration response"""
    sso_enabled: bool
    kerberos_realm: Optional[str]
    keytab_path: str
    service_principal: Optional[str]
    keytab_exists: bool
    gssapi_available: bool
    
    class Config:
        from_attributes = True


class SSOConfigUpdateRequest(BaseModel):
    """Request to update SSO configuration"""
    sso_enabled: Optional[bool] = None
    kerberos_realm: Optional[str] = Field(None, max_length=255)
    keytab_path: Optional[str] = Field(None, max_length=500)
    service_principal: Optional[str] = Field(None, max_length=255)


class MFAConfigResponse(BaseModel):
    """MFA configuration response"""
    mfa_enabled: bool
    remember_days: int
    issuer_name: str
    
    class Config:
        from_attributes = True


class MFAConfigUpdateRequest(BaseModel):
    """Request to update MFA configuration"""
    mfa_enabled: Optional[bool] = None
    remember_days: Optional[int] = Field(None, ge=1, le=365)
    issuer_name: Optional[str] = Field(None, max_length=100)


class SSOTestResponse(BaseModel):
    """Response for SSO configuration test"""
    gssapi_available: bool
    sso_enabled: bool
    keytab_valid: bool
    keytab_message: str
    realm_configured: bool
    realm: Optional[str]
    spn_configured: bool
    spn: Optional[str]
    overall_status: str
    error: Optional[str] = None


class SecurityConfigResponse(BaseModel):
    """Combined SSO and MFA configuration"""
    sso: SSOConfigResponse
    mfa: MFAConfigResponse


# ==================== SSO Endpoints ====================

@router.get("/config", response_model=SSOConfigResponse)
async def get_sso_config(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get current SSO configuration (admin only)"""
    kerberos_service = KerberosService(db)
    config = kerberos_service.get_sso_config()
    
    return SSOConfigResponse(**config)


@router.put("/config", response_model=SSOConfigResponse)
async def update_sso_config(
    request: SSOConfigUpdateRequest,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Update SSO configuration (admin only)"""
    kerberos_service = KerberosService(db)
    
    # Update configuration
    kerberos_service.update_sso_config(
        sso_enabled=request.sso_enabled,
        kerberos_realm=request.kerberos_realm,
        keytab_path=request.keytab_path,
        service_principal=request.service_principal
    )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_admin.id if current_admin.id <= 1000000 else None,
        action="sso_config_update",
        resource_type="sso",
        details={
            "admin": current_admin.username,
            "changes": request.model_dump(exclude_none=True)
        }
    )
    
    logger.info(f"SSO config updated by {current_admin.username}")
    
    # Return updated config
    config = kerberos_service.get_sso_config()
    return SSOConfigResponse(**config)


@router.post("/test", response_model=SSOTestResponse)
async def test_sso_config(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Test SSO configuration (admin only)"""
    kerberos_service = KerberosService(db)
    result = kerberos_service.test_sso_config()
    
    return SSOTestResponse(**result)


@router.post("/keytab")
async def upload_keytab(
    file: UploadFile = File(...),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Upload a keytab file (admin only)"""
    if not file.filename.endswith('.keytab'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must have .keytab extension"
        )
    
    content = await file.read()
    
    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File is empty"
        )
    
    if len(content) > 1024 * 1024:  # 1MB limit
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File too large (max 1MB)"
        )
    
    kerberos_service = KerberosService(db)
    success, result = kerberos_service.save_keytab(content, file.filename)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save keytab: {result}"
        )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_admin.id if current_admin.id <= 1000000 else None,
        action="sso_keytab_upload",
        resource_type="sso",
        details={
            "admin": current_admin.username,
            "filename": file.filename,
            "path": result
        }
    )
    
    logger.info(f"Keytab uploaded by {current_admin.username}: {result}")
    
    return {"message": "Keytab uploaded successfully", "path": result}


# ==================== MFA Config Endpoints ====================

@router.get("/mfa-config", response_model=MFAConfigResponse)
async def get_mfa_config(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get current MFA configuration (admin only)"""
    mfa_service = MFAService(db)
    
    return MFAConfigResponse(
        mfa_enabled=mfa_service.is_mfa_enabled(),
        remember_days=mfa_service.get_remember_days(),
        issuer_name=mfa_service.get_issuer_name()
    )


@router.put("/mfa-config", response_model=MFAConfigResponse)
async def update_mfa_config(
    request: MFAConfigUpdateRequest,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Update MFA configuration (admin only)"""
    from app.models.iam_settings import IAMSettings
    
    if request.mfa_enabled is not None:
        _update_setting(db, "mfa_enabled", request.mfa_enabled, "boolean", "MFA enabled flag")
    
    if request.remember_days is not None:
        _update_setting(db, "mfa_remember_days", request.remember_days, "integer", "MFA remember device days")
    
    if request.issuer_name is not None:
        _update_setting(db, "mfa_issuer_name", request.issuer_name, "string", "MFA issuer name for authenticator")
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_admin.id if current_admin.id <= 1000000 else None,
        action="mfa_config_update",
        resource_type="mfa",
        details={
            "admin": current_admin.username,
            "changes": request.model_dump(exclude_none=True)
        }
    )
    
    logger.info(f"MFA config updated by {current_admin.username}")
    
    # Return updated config
    mfa_service = MFAService(db)
    return MFAConfigResponse(
        mfa_enabled=mfa_service.is_mfa_enabled(),
        remember_days=mfa_service.get_remember_days(),
        issuer_name=mfa_service.get_issuer_name()
    )


# ==================== Combined Config Endpoint ====================

@router.get("/security-config", response_model=SecurityConfigResponse)
async def get_security_config(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get combined SSO and MFA configuration (admin only)"""
    kerberos_service = KerberosService(db)
    mfa_service = MFAService(db)
    
    sso_config = kerberos_service.get_sso_config()
    
    return SecurityConfigResponse(
        sso=SSOConfigResponse(**sso_config),
        mfa=MFAConfigResponse(
            mfa_enabled=mfa_service.is_mfa_enabled(),
            remember_days=mfa_service.get_remember_days(),
            issuer_name=mfa_service.get_issuer_name()
        )
    )


# ==================== Helper Functions ====================

def _update_setting(db: Session, key: str, value, value_type: str, description: str):
    """Update or create an IAM setting"""
    from app.models.iam_settings import IAMSettings
    
    setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
    
    if setting:
        setting.set_typed_value(value)
    else:
        setting = IAMSettings(
            key=key,
            value_type=value_type,
            description=description
        )
        setting.set_typed_value(value)
        db.add(setting)
    
    db.commit()

