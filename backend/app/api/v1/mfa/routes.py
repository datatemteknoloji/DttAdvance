"""
MFA Routes
Endpoints for Multi-Factor Authentication management
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional, List, Tuple

from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin
from app.models.user import User
from app.models.ad_user import ADUser, ADUserRole
from app.services.mfa_service import MFAService
from app.repositories.ad_repository import ADUserRepository
from app.core.logging import get_logger
from app.core.audit import AuditService

logger = get_logger(__name__)
router = APIRouter(prefix="/mfa", tags=["mfa"])


# ==================== Schemas ====================

class MFASetupResponse(BaseModel):
    """Response for MFA setup initiation"""
    qr_code: str = Field(..., description="Base64 encoded QR code image")
    secret: str = Field(..., description="TOTP secret for manual entry")
    provisioning_uri: str = Field(..., description="otpauth:// URI")
    
    class Config:
        from_attributes = True


class MFAVerifyRequest(BaseModel):
    """Request for MFA code verification"""
    code: str = Field(..., min_length=6, max_length=8, description="6-digit TOTP code or backup code")
    remember_device: bool = Field(default=False, description="Remember this device")


class MFAVerifyResponse(BaseModel):
    """Response for MFA verification"""
    success: bool
    message: str
    remember_token: Optional[str] = None


class MFAStatusResponse(BaseModel):
    """Response for MFA status check"""
    mfa_enabled_globally: bool
    setup_complete: bool
    enabled: bool
    backup_codes_remaining: int
    last_verified: Optional[str] = None
    created_at: Optional[str] = None


class BackupCodesResponse(BaseModel):
    """Response containing backup codes"""
    codes: List[str]
    message: str


class MFAUserStatusResponse(BaseModel):
    """Admin view of user MFA status"""
    ad_user_id: Optional[int] = None  # For AD users
    user_id: Optional[int] = None  # For local users
    username: str
    display_name: Optional[str]
    role: str
    mfa_enabled: bool
    mfa_setup_complete: bool
    last_verified: Optional[str] = None


# ==================== Helper Functions ====================

def get_user_for_mfa(db: Session, current_user: User) -> Tuple[Optional[int], Optional[int]]:
    """Get user ID for MFA (returns (ad_user_id, user_id) tuple).
    Returns (ad_user_id, None) for AD users, (None, user_id) for local users.
    """
    from app.repositories.user_repository import UserRepository
    from app.models.user import UserType
    
    # Check user_type first (most reliable)
    if current_user.user_type == UserType.LOCAL:
        # For local users, current_user.id is the actual user ID (not offset)
        # Verify it's a real local user in the database
        user_repo = UserRepository(db)
        local_user = user_repo.get_by_id(current_user.id)
        if local_user and local_user.user_type == UserType.LOCAL:
            logger.info(f"MFA: Found local user by ID: {local_user.id} (username: {local_user.username})")
            return (None, local_user.id)
        # Fallback: Try by username
        local_user = user_repo.get_by_username(current_user.username)
        if local_user and local_user.user_type == UserType.LOCAL:
            logger.info(f"MFA: Found local user by username: {local_user.id} (username: {local_user.username})")
            return (None, local_user.id)
    
    elif current_user.user_type == UserType.AD:
        # For AD users, current_user.id is offset (ad_user.id + 1000000)
        # Extract the actual AD user ID
        ad_user_id = current_user.id - 1000000
        if ad_user_id > 0:
            ad_user_repo = ADUserRepository(db)
            ad_user = ad_user_repo.get_by_id(ad_user_id)
            if ad_user:
                logger.info(f"MFA: Found AD user by ID: {ad_user.id} (username: {ad_user.username})")
                return (ad_user.id, None)
        # Fallback: Try by username
        ad_user_repo = ADUserRepository(db)
        username = current_user.username
        if '@' in username:
            username = username.split('@')[0]
        ad_user = ad_user_repo.get_by_username(username)
        if ad_user:
            logger.info(f"MFA: Found AD user by username: {ad_user.id} (username: {ad_user.username})")
            return (ad_user.id, None)
    
    # Final fallback: Try to find by username (for both types)
    user_repo = UserRepository(db)
    local_user = user_repo.get_by_username(current_user.username)
    if local_user and local_user.user_type == UserType.LOCAL:
        logger.info(f"MFA: Found local user by username (fallback): {local_user.id} (username: {local_user.username})")
        return (None, local_user.id)
    
    ad_user_repo = ADUserRepository(db)
    username = current_user.username
    if '@' in username:
        username = username.split('@')[0]
    ad_user = ad_user_repo.get_by_username(username)
    if ad_user:
        logger.info(f"MFA: Found AD user by username (fallback): {ad_user.id} (username: {ad_user.username})")
        return (ad_user.id, None)
    
    logger.warning(f"MFA: User not found for MFA (username: {current_user.username}, user_type: {current_user.user_type}, id: {current_user.id})")
    return (None, None)


# ==================== Customer Endpoints ====================

@router.get("/setup", response_model=MFASetupResponse)
async def get_mfa_setup(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get QR code and secret for MFA setup.
    Only for customer users who haven't completed MFA setup.
    """
    # Check if user is customer (case-insensitive comparison)
    if current_user.role.value.upper() != "CUSTOMER":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="MFA is only required for customer users"
        )
    
    ad_user_id, user_id = get_user_for_mfa(db, current_user)
    if not ad_user_id and not user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    mfa_service = MFAService(db)
    
    # Check if MFA is already enabled
    if mfa_service.is_mfa_setup_complete(ad_user_id=ad_user_id, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MFA is already set up. Use reset to reconfigure."
        )
    
    # Get or create MFA secret
    mfa, is_new = mfa_service.get_or_create_mfa(ad_user_id=ad_user_id, user_id=user_id)
    
    # Generate QR code - use appropriate username format
    if ad_user_id:
        from app.repositories.ad_repository import ADUserRepository
        ad_user_repo = ADUserRepository(db)
        ad_user = ad_user_repo.get_by_id(ad_user_id)
        username = ad_user.user_principal_name or f"{ad_user.username}@datacop" if ad_user else current_user.username
    else:
        username = current_user.username
    qr_code = mfa_service.generate_qr_code(username, mfa.secret)
    provisioning_uri = mfa_service.get_provisioning_uri(username, mfa.secret)
    
    return MFASetupResponse(
        qr_code=qr_code,
        secret=mfa.secret,
        provisioning_uri=provisioning_uri
    )


@router.post("/setup/verify", response_model=MFAVerifyResponse)
async def verify_mfa_setup(
    request: MFAVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Verify MFA setup with first code from authenticator.
    Enables MFA after successful verification.
    """
    ad_user_id, user_id = get_user_for_mfa(db, current_user)
    if not ad_user_id and not user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    mfa_service = MFAService(db)
    
    # Check if already enabled
    if mfa_service.is_mfa_setup_complete(ad_user_id=ad_user_id, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MFA is already enabled"
        )
    
    # Verify and enable
    success, message = mfa_service.enable_mfa(ad_user_id=ad_user_id, user_id=user_id, code=request.code)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message
        )
    
    # Get username for audit log
    username = current_user.username
    if ad_user_id:
        from app.repositories.ad_repository import ADUserRepository
        ad_user_repo = ADUserRepository(db)
        ad_user = ad_user_repo.get_by_id(ad_user_id)
        if ad_user:
            username = ad_user.username
    elif user_id:
        from app.repositories.user_repository import UserRepository
        user_repo = UserRepository(db)
        local_user = user_repo.get_by_id(user_id)
        if local_user:
            username = local_user.username
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=None,
        action="mfa_setup_complete",
        resource_type="mfa",
        details={"username": username}
    )
    
    logger.info(f"MFA setup completed for user: {username}")
    
    return MFAVerifyResponse(
        success=True,
        message="MFA enabled successfully"
    )


@router.post("/verify", response_model=MFAVerifyResponse)
async def verify_mfa_code(
    request_data: MFAVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Verify MFA code during login.
    Optionally creates a remember token for the device.
    """
    ad_user_id, user_id = get_user_for_mfa(db, current_user)
    if not ad_user_id and not user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    mfa_service = MFAService(db)
    
    # Check if MFA is set up
    if not mfa_service.is_mfa_setup_complete(ad_user_id=ad_user_id, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MFA is not set up for this user"
        )
    
    # Try TOTP code first
    code = request_data.code.replace("-", "").strip()
    
    if len(code) == 6 and code.isdigit():
        # Regular TOTP code
        success = mfa_service.verify_user_code(ad_user_id=ad_user_id, user_id=user_id, code=code)
    else:
        # Backup code
        success = mfa_service.verify_backup_code(ad_user_id=ad_user_id, user_id=user_id, code=request_data.code)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid verification code"
        )
    
    # Create remember token if requested (for both AD and local users)
    remember_token = None
    if request_data.remember_device:
        device_info = request.headers.get("User-Agent", "")
        ip_address = request.client.host if request.client else None
        device_fingerprint = request.headers.get("X-Device-Fingerprint", "")
        remember_token = mfa_service.create_remember_token(
            ad_user_id=ad_user_id,
            user_id=user_id,
            device_info=device_info,
            ip_address=ip_address,
            device_fingerprint=device_fingerprint
        )
    
    return MFAVerifyResponse(
        success=True,
        message="MFA verified successfully",
        remember_token=remember_token
    )


@router.get("/status", response_model=MFAStatusResponse)
async def get_mfa_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get current user's MFA status"""
    ad_user_id, user_id = get_user_for_mfa(db, current_user)
    mfa_service = MFAService(db)
    
    if not ad_user_id and not user_id:
        # Return default status for users not found
        return MFAStatusResponse(
            mfa_enabled_globally=True,
            setup_complete=False,
            enabled=False,
            backup_codes_remaining=0
        )
    
    status = mfa_service.get_user_mfa_status(ad_user_id=ad_user_id, user_id=user_id)
    
    return MFAStatusResponse(
        mfa_enabled_globally=mfa_service.is_mfa_enabled(),
        **status
    )


@router.post("/backup-codes", response_model=BackupCodesResponse)
async def generate_backup_codes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Generate new backup codes.
    WARNING: This invalidates all existing backup codes.
    """
    ad_user_id, user_id = get_user_for_mfa(db, current_user)
    if not ad_user_id and not user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    mfa_service = MFAService(db)
    
    # Check if MFA is set up
    if not mfa_service.is_mfa_setup_complete(ad_user_id=ad_user_id, user_id=user_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MFA must be enabled first"
        )
    
    # Generate and save new backup codes
    codes = mfa_service.generate_backup_codes(10)
    mfa_service.save_backup_codes(ad_user_id=ad_user_id, user_id=user_id, codes=codes)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=None,
        action="mfa_backup_codes_generated",
        resource_type="mfa",
        details={"username": current_user.username}
    )
    
    return BackupCodesResponse(
        codes=codes,
        message="New backup codes generated. Save these codes in a secure place."
    )


# ==================== Admin Endpoints ====================

@router.get("/users", response_model=List[MFAUserStatusResponse])
async def get_all_users_mfa_status(
    search: Optional[str] = Query(None, description="Search in username or display_name"),
    sort_by: Optional[str] = Query(None, description="Sort by: username, display_name, mfa_setup_complete, last_verified"),
    sort_order: Optional[str] = Query("asc", description="Sort order: asc or desc"),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get MFA status for all users (admin only) - both AD and local users.
    Search and sort are handled client-side to prevent duplicate issues when combining AD and local users.
    """
    mfa_service = MFAService(db)
    all_status = mfa_service.get_all_users_mfa_status()
    
    # Don't apply search or sort here - frontend will handle client-side filtering and sorting
    # This prevents duplicate issues when combining AD and local users
    # Backend filtering/sorting would only work for one user type at a time
    
    # Convert to response format
    result = []
    for status in all_status:
        result.append(MFAUserStatusResponse(
            ad_user_id=status.get("ad_user_id"),
            user_id=status.get("user_id"),
            username=status.get("username", ""),
            display_name=status.get("display_name"),
            role=status.get("role", "none"),
            mfa_enabled=status.get("mfa_enabled", False),
            mfa_setup_complete=status.get("mfa_setup_complete", False),
            last_verified=status.get("last_verified")
        ))
    
    return result


@router.delete("/reset/{user_identifier}")
async def reset_user_mfa(
    user_identifier: str,
    response: Response,
    user_type: Optional[str] = Query(None, description="User type: 'ad' or 'local'"),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Reset MFA for a user (admin only).
    User will need to set up MFA again on next login.
    Also invalidates all active sessions and revokes refresh tokens.
    
    user_identifier can be:
    - For AD users: ad_user_id (integer)
    - For local users: user_id (integer) with user_type='local'
    """
    from fastapi.responses import JSONResponse
    from app.services.session_service import SessionService
    from app.repositories.refresh_token_repository import RefreshTokenRepository
    from app.api.websocket.connection_manager import connection_manager
    from app.repositories.user_repository import UserRepository
    from app.models.user import UserType
    
    mfa_service = MFAService(db)
    ad_user_id = None
    user_id = None
    username = None
    
    # Determine user type and get user
    if user_type == "local":
        try:
            user_id = int(user_identifier)
            user_repo = UserRepository(db)
            user = user_repo.get_by_id(user_id)
            if not user or user.user_type != UserType.LOCAL:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Local user not found"
                )
            username = user.username
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid user ID"
            )
    else:
        # Default to AD user (backward compatibility)
        try:
            ad_user_id = int(user_identifier)
            ad_user = db.query(ADUser).filter(ADUser.id == ad_user_id).first()
            if not ad_user:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="AD user not found"
                )
            username = ad_user.username
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid user ID"
            )
    
    mfa_service.reset_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
    
    invalidated_count = 0
    revoked_count = 0
    
    # Invalidate all active sessions for this user
    if ad_user_id:
        session_service = SessionService(db)
        invalidated_count = session_service.invalidate_user_sessions(ad_user_id)
        logger.info(f"Invalidated {invalidated_count} sessions for user {username} (MFA reset)")
        
        # Revoke all refresh tokens for this user
        refresh_token_repo = RefreshTokenRepository(db)
        revoked_count = refresh_token_repo.revoke_user_tokens(ad_user_id)
        if revoked_count > 0:
            logger.info(f"Revoked {revoked_count} refresh token(s) for user {username} (MFA reset)")
    elif user_id:
        # For local users, invalidate sessions by user_id
        session_service = SessionService(db)
        invalidated_count = session_service.invalidate_user_sessions(user_id)
        logger.info(f"Invalidated {invalidated_count} sessions for local user {username} (MFA reset)")
        
        # Revoke all refresh tokens for local user
        refresh_token_repo = RefreshTokenRepository(db)
        revoked_count = refresh_token_repo.revoke_user_tokens(user_id)
        if revoked_count > 0:
            logger.info(f"Revoked {revoked_count} refresh token(s) for local user {username} (MFA reset)")
    
    # Send WebSocket notification to the user (if online)
    try:
        await connection_manager.broadcast_to_user(
            username,
            "mfa_reset",
            {
                "message": "Your MFA has been reset by an administrator. Your session has been terminated. Please log in again and set up MFA."
            }
        )
        logger.info(f"WebSocket notification sent to {username} about MFA reset")
    except Exception as e:
        logger.warning(f"Failed to send WebSocket notification to {username}: {e}")
    
    # Clear mfa_remember_token cookie (only affects admin's browser)
    response.delete_cookie(
        key="mfa_remember_token",
        httponly=True,
        secure=True,
        samesite="lax"
    )
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_admin.id if current_admin.id <= 1000000 else None,
        action="mfa_reset",
        resource_type="mfa",
        details={
            "admin": current_admin.username,
            "target_user": username,
            "user_type": user_type or "ad",
            "sessions_invalidated": invalidated_count,
            "refresh_tokens_revoked": revoked_count
        }
    )
    
    logger.info(f"MFA reset by admin {current_admin.username} for user {username} - {invalidated_count} sessions invalidated, {revoked_count} refresh tokens revoked")
    
    # Use JSONResponse to ensure cookie deletion works
    return JSONResponse(
        content={
            "message": f"MFA reset for user {username}. All active sessions have been terminated.",
            "success": True,
            "sessions_invalidated": invalidated_count,
            "refresh_tokens_revoked": revoked_count
        }
    )


@router.post("/validate-remember-token")
async def validate_remember_token(
    token: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Validate a remember token (internal use)"""
    ad_user = get_ad_user_from_current_user(db, current_user)
    if not ad_user:
        return {"valid": False}
    
    mfa_service = MFAService(db)
    # Get IP address for location-based validation
    ip_address = request.client.host if request.client else None
    is_valid = mfa_service.validate_remember_token(ad_user.id, token, ip_address)
    
    return {"valid": is_valid}

