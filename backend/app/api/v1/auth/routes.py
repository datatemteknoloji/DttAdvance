from fastapi import APIRouter, Depends, HTTPException, status, Request, Response, Cookie
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional, Dict
from datetime import timedelta

from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin
from app.models.user import User, UserRole, UserType
from app.models.ad_user import ADUser, ADUserRole
from app.services.auth_service import AuthService
from app.services.kerberos_service import KerberosService
from app.services.mfa_service import MFAService
from app.services.rate_limiting_service import RateLimitingService
from app.services.session_service import SessionService
from app.services.license_service import LicenseService
from app.repositories.ad_repository import ADUserRepository
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.core.audit import AuditService
from app.core.security import create_refresh_token, decode_refresh_token, get_token_hash
from app.core.config import settings
from app.core.logging import get_logger
from app.core.settings_helper import get_refresh_token_expire_days
from app.core.exceptions import get_error_response
from datetime import datetime, timezone

logger = get_logger(__name__)

router = APIRouter()


# ==================== Response Models ====================

class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    refresh_token: Optional[str] = None  # Refresh token for token rotation
    node_exporter_check: Optional[Dict] = None
    requires_mfa: bool = False
    requires_mfa_setup: bool = False
    mfa_token: Optional[str] = None  # Partial token for MFA verification
    license_status: Optional[str] = None


class SSOLoginResponse(BaseModel):
    success: bool
    access_token: Optional[str] = None
    token_type: str = "bearer"
    role: Optional[str] = None
    username: Optional[str] = None
    refresh_token: Optional[str] = None  # Refresh token for token rotation
    requires_mfa: bool = False
    requires_mfa_setup: bool = False
    mfa_token: Optional[str] = None
    message: Optional[str] = None
    negotiate_token: Optional[str] = None  # For mutual auth


class SSOStatusResponse(BaseModel):
    sso_enabled: bool
    mfa_enabled: bool
    gssapi_available: bool
    app_name: str


class UserResponse(BaseModel):
    id: int
    username: str
    email: Optional[str] = None  # Optional because local users may not have email
    role: str
    session_id: Optional[str] = None
    license_status: Optional[str] = None
    
    class Config:
        from_attributes = True


def _license_status_for_api(db: Session) -> Optional[str]:
    try:
        st = LicenseService.check_license_status(db)
        if isinstance(st, dict):
            return st.get("status")
    except Exception:
        pass
    return None


class MFALoginRequest(BaseModel):
    """Request for MFA verification during login"""
    mfa_token: str = Field(..., description="Partial MFA token from login")
    code: str = Field(..., min_length=6, max_length=8, description="TOTP code or backup code")
    remember_device: bool = Field(default=False, description="Remember this device")
    device_fingerprint: Optional[dict] = Field(default=None, description="Device fingerprint data")


# ==================== Helper Functions ====================

def get_ad_user_by_username(db: Session, username: str) -> Optional[ADUser]:
    """Get ADUser by username"""
    ad_user_repo = ADUserRepository(db)
    # Remove domain if present
    if '@' in username:
        username = username.split('@')[0]
    return ad_user_repo.get_by_username(username)


def check_mfa_requirements(
    db: Session, 
    user: User, 
    remember_token: Optional[str] = None,
    ip_address: Optional[str] = None,
    device_fingerprint_data: Optional[dict] = None
) -> Dict:
    """
    Check MFA requirements for a user (both AD and local users).
    Returns dict with requires_mfa, requires_mfa_setup, and bypass info.
    """
    from app.models.user import UserType
    from app.repositories.user_repository import UserRepository
    
    # Only customers need MFA
    if user.role != UserRole.CUSTOMER:
        return {"requires_mfa": False, "requires_mfa_setup": False}
    
    mfa_service = MFAService(db)
    
    # Check if MFA is globally enabled
    if not mfa_service.is_mfa_enabled():
        return {"requires_mfa": False, "requires_mfa_setup": False}
    
    # Check if it's a local user
    if user.user_type == UserType.LOCAL:
        user_repo = UserRepository(db)
        local_user = user_repo.get_by_id(user.id)
        if not local_user:
            return {"requires_mfa": False, "requires_mfa_setup": False}
        
        # Check if MFA is set up for local user
        if not mfa_service.is_mfa_setup_complete(user_id=local_user.id):
            return {"requires_mfa": False, "requires_mfa_setup": True}
        
        # Check remember token for local user
        if remember_token:
            device_fingerprint = None
            if device_fingerprint_data:
                try:
                    from app.services.device_fingerprint_service import DeviceFingerprintService
                    fingerprint_service = DeviceFingerprintService()
                    device_fingerprint = fingerprint_service.generate_fingerprint_hash(device_fingerprint_data)
                except Exception as e:
                    logger.warning(f"Failed to generate device fingerprint: {e}")
            if mfa_service.validate_remember_token(user_id=local_user.id, token=remember_token, ip_address=ip_address, device_fingerprint=device_fingerprint):
                return {"requires_mfa": False, "requires_mfa_setup": False, "remembered": True}
        
        # MFA is required for local user
        return {"requires_mfa": True, "requires_mfa_setup": False}
    
    # AD user logic (existing)
    ad_user = get_ad_user_by_username(db, user.username)
    if not ad_user:
        return {"requires_mfa": False, "requires_mfa_setup": False}
    
    # Check if MFA is set up
    if not mfa_service.is_mfa_setup_complete(ad_user_id=ad_user.id):
        return {"requires_mfa": False, "requires_mfa_setup": True}
    
    # Check remember token (with IP/location/device fingerprint validation)
    device_fingerprint = None
    if device_fingerprint_data:
        try:
            from app.services.device_fingerprint_service import DeviceFingerprintService
            fingerprint_service = DeviceFingerprintService()
            device_fingerprint = fingerprint_service.generate_fingerprint_hash(device_fingerprint_data)
        except Exception as e:
            logger.warning(f"Failed to generate device fingerprint: {e}")
    if remember_token and mfa_service.validate_remember_token(ad_user_id=ad_user.id, token=remember_token, ip_address=ip_address, device_fingerprint=device_fingerprint):
        return {"requires_mfa": False, "requires_mfa_setup": False, "remembered": True}
    
    # MFA is required
    return {"requires_mfa": True, "requires_mfa_setup": False}


# ==================== Endpoints ====================

@router.get("/sso/status", response_model=SSOStatusResponse)
async def get_sso_status(db: Session = Depends(get_db)):
    """
    Check if SSO and MFA are enabled.
    Public endpoint - no authentication required.
    """
    kerberos_service = KerberosService(db)
    mfa_service = MFAService(db)
    
    config = kerberos_service.get_sso_config()
    
    return SSOStatusResponse(
        sso_enabled=config["sso_enabled"],
        mfa_enabled=mfa_service.is_mfa_enabled(),
        gssapi_available=config["gssapi_available"],
        app_name=settings.APP_NAME
    )


@router.post("/sso/login", response_model=SSOLoginResponse)
async def sso_login(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    mfa_remember_token: Optional[str] = Cookie(None)
):
    """
    SSO login using Kerberos/SPNEGO (Negotiate) authentication.
    
    Client should send Authorization: Negotiate <token> header.
    If successful, returns access token or MFA requirement.
    """
    logger.info("SSO login endpoint called")
    kerberos_service = KerberosService(db)
    
    # Check if SSO is enabled
    sso_enabled = kerberos_service.is_sso_enabled()
    logger.info(f"SSO enabled check: {sso_enabled}")
    if not sso_enabled:
        logger.warning("SSO login attempted but SSO is not enabled")
        return SSOLoginResponse(
            success=False,
            message="SSO is not enabled"
        )
    
    # Get Authorization header
    auth_header = request.headers.get("Authorization", "")
    logger.info(f"SSO login Authorization header present: {bool(auth_header)}, starts with Negotiate: {auth_header.startswith('Negotiate ')}")
    
    if not auth_header.startswith("Negotiate "):
        # No SPNEGO token provided - return 401 with WWW-Authenticate to trigger SPNEGO
        # This will cause browser to automatically send Kerberos ticket on domain-joined machines
        error_response = get_error_response(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="SPNEGO authentication required",
            error_code="AUTHENTICATION_ERROR"
        )
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content=error_response,
            headers={"WWW-Authenticate": "Negotiate"}
        )
    
    # Extract token
    token_b64 = auth_header[10:]  # Remove "Negotiate " prefix
    
    # Validate SPNEGO token
    success, username, response_token = kerberos_service.validate_spnego_token(token_b64)
    
    if not success:
        logger.warning(f"SSO authentication failed")
        return SSOLoginResponse(
            success=False,
            message="SSO authentication failed"
        )
    
    logger.info(f"SSO authentication successful for: {username}")
    
    # Find AD user
    ad_user = get_ad_user_by_username(db, username)
    if not ad_user or not ad_user.is_active:
        return SSOLoginResponse(
            success=False,
            message="User not found or inactive in system"
        )
    
    # Check user role
    if ad_user.user_role == ADUserRole.NONE:
        return SSOLoginResponse(
            success=False,
            message="User has no assigned role"
        )
    
    # Create user object for token generation
    role = UserRole.ADMIN if ad_user.user_role == ADUserRole.ADMIN else UserRole.CUSTOMER
    temp_user = User(
        id=ad_user.id + 1000000,
        username=ad_user.username,
        email=ad_user.get_email or "",
        hashed_password="",
        role=role,
        is_active=True,
    )
    
    # Get IP address for location-based validation
    ip_address = request.client.host if request.client else None
    
    # Check MFA requirements
    mfa_check = check_mfa_requirements(db, temp_user, mfa_remember_token, ip_address)
    
    if mfa_check.get("requires_mfa_setup"):
        # Create partial token for MFA setup
        auth_service = AuthService(db)
        mfa_token = auth_service.create_token_with_expiry(temp_user, timedelta(minutes=10))
        
        return SSOLoginResponse(
            success=True,
            username=username,
            role=role.value,
            requires_mfa_setup=True,
            mfa_token=mfa_token,
            negotiate_token=response_token
        )
    
    if mfa_check.get("requires_mfa"):
        # Create partial token for MFA verification
        auth_service = AuthService(db)
        mfa_token = auth_service.create_token_with_expiry(temp_user, timedelta(minutes=10))
        
        return SSOLoginResponse(
            success=True,
            username=username,
            role=role.value,
            requires_mfa=True,
            mfa_token=mfa_token,
            negotiate_token=response_token
        )
    
    # No MFA required - generate full token
    auth_service = AuthService(db)
    access_token = auth_service.create_token(temp_user)
    
    # Create session first (before refresh token) - REQUIRED for session timeout control
    user_id_for_token = ad_user.id
    session_service = SessionService(db)
    user_agent = request.headers.get("user-agent")
    device_fingerprint = None
    ip_address = request.client.host if request.client else None
    session = None
    session_id = None
    
    try:
        session = session_service.create_session(
            user_id=user_id_for_token,
            device_fingerprint=device_fingerprint,
            ip_address=ip_address,
            user_agent=user_agent
        )
        session_id = session.session_id
        logger.info(f"Session created successfully for SSO user {username} (user_id: {user_id_for_token})")
    except Exception as e:
        logger.error(f"Failed to create session for SSO user {username} (user_id: {user_id_for_token}): {e}", exc_info=True)
        # Session creation is REQUIRED - login fails if session cannot be created
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create session. Please try again later."
        )
    
    # Create refresh token (with session_id if session was created)
    refresh_token_expire_days = get_refresh_token_expire_days(db)
    refresh_token_expires = datetime.now(timezone.utc) + timedelta(days=refresh_token_expire_days)
    refresh_token_value = create_refresh_token(
        {"sub": str(user_id_for_token), "role": role.value},
        expires_delta=timedelta(days=refresh_token_expire_days)
    )
    
    # Store refresh token in database (with session_id)
    refresh_token_repo = RefreshTokenRepository(db)
    refresh_token_repo.create(user_id_for_token, refresh_token_value, refresh_token_expires, session_id=session_id)
    
    # Audit log
    audit_service = AuditService()
    try:
        audit_service.log_action(
            db=db,
            user_id=None,
            action="sso_login",
            resource_type="auth",
            details={"username": username, "method": "kerberos"}
        )
    except Exception as e:
        logger.warning(f"Audit log failed for SSO login: {e}")
    
    # Create response with httpOnly cookie for refresh token
    sso_response = SSOLoginResponse(
        success=True,
        access_token=access_token,
        role=role.value,
        username=username,
        refresh_token=refresh_token_value,
        negotiate_token=response_token
    )
    
    # Use JSONResponse to set cookies
    json_response = JSONResponse(content=sso_response.model_dump())
    json_response.set_cookie(
        key="refresh_token",
        value=refresh_token_value,
        httponly=True,
        secure=True,  # HTTPS only in production
        samesite="lax",
        expires=refresh_token_expires,
        max_age=int(timedelta(days=refresh_token_expire_days).total_seconds())
    )
    
    return json_response


@router.post("/login", response_model=LoginResponse)
async def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
    mfa_remember_token: Optional[str] = Cookie(None)
):
    """
    Standard username/password login endpoint.
    
    Authenticates a user with username and password. Supports both local users and AD users.
    Falls back to this endpoint when SSO is not available or disabled.
    
    **Request:**
    - Content-Type: `application/x-www-form-urlencoded`
    - Body parameters:
      - `username` (required): Username (local user or AD username)
      - `password` (required): User password
    
    **Response (200 OK):**
    ```json
    {
      "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
      "token_type": "bearer",
      "role": "admin",
      "username": "root",
      "requires_mfa": false
    }
    ```
    
    **Response (200 OK - MFA Required):**
    ```json
    {
      "requires_mfa": true,
      "requires_mfa_setup": false,
      "mfa_token": "temporary-mfa-token-for-verification"
    }
    ```
    
    **Error Responses:**
    - `401 Unauthorized`: Invalid username or password
    - `429 Too Many Requests`: Rate limit exceeded (too many failed login attempts)
    - `500 Internal Server Error`: Server error during authentication
    
    **Rate Limiting:**
    - 5 requests per minute per username/IP
    - Failed attempts are tracked and may result in temporary lockout
    
    **Authentication Flow:**
    1. Check rate limiting
    2. Authenticate user (local or AD)
    3. Check MFA requirements
    4. Return access token or MFA challenge
    
    **Examples:**
    
    ```bash
    # Local user login
    curl -X POST "http://localhost:8000/api/v1/auth/login" \
      -H "Content-Type: application/x-www-form-urlencoded" \
      -d "username=root&password=root123"
    
    # AD user login
    curl -X POST "http://localhost:8000/api/v1/auth/login" \
      -H "Content-Type: application/x-www-form-urlencoded" \
      -d "username=user@domain.local&password=password123"
    ```
    """
    try:
        # Username ve password'u temizle
        username = form_data.username.strip() if form_data.username else ""
        password = form_data.password.strip() if form_data.password else ""
        
        logger.info(f"Login attempt for username: {repr(username)} (length: {len(username)})")
        
        # Get IP address
        ip_address = request.client.host if request.client else None
        
        # Check rate limiting before authentication
        try:
            rate_limiting_service = RateLimitingService(db)
            is_allowed, error_message, wait_minutes = rate_limiting_service.check_rate_limit(username, ip_address)
        except Exception as e:
            logger.error(f"Error initializing rate limiting service: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="An internal server error occurred. Please try again later."
            )
        
        if not is_allowed:
            # Record failed attempt
            try:
                rate_limiting_service.record_failed_attempt(username, ip_address)
            except Exception as e:
                logger.warning(f"Failed to record failed attempt: {e}")
            
            # Log the rate limit block with error message
            logger.warning(f"Rate limit blocked for username={username}, IP={ip_address}, error_message={error_message}, wait_minutes={wait_minutes}")
            
            # Audit log
            try:
                audit_service = AuditService()
                audit_service.log_action(
                    db=db,
                    user_id=None,
                    action="rate_limit_blocked",
                    resource_type="auth",
                    details={
                        "username": username,
                        "ip_address": ip_address,
                        "wait_minutes": wait_minutes,
                        "error_message": error_message
                    }
                )
            except Exception as e:
                logger.warning(f"Audit log failed for rate limit: {e}")
            
            # Ensure error_message is not None
            if not error_message:
                error_message = f"Çok fazla başarısız deneme. Lütfen {wait_minutes or 15} dakika sonra tekrar deneyin."
            
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=error_message,
            )
        
        try:
            auth_service = AuthService(db)
            user = auth_service.authenticate_user(username, password)
        except Exception as e:
            logger.error(f"Error during authentication: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="An internal server error occurred during authentication. Please try again later."
            )
        
        if not user:
            logger.warning(f"Login failed for username: {repr(username)}")
            
            # Record failed attempt
            try:
                rate_limiting_service.record_failed_attempt(username, ip_address)
            except Exception as e:
                logger.warning(f"Failed to record failed attempt: {e}")
            
            # Audit log (non-blocking, fire-and-forget)
            try:
                import asyncio
                async def log_failed_login_async():
                    try:
                        audit_service = AuditService()
                        # Create new DB session for background task
                        from app.core.database import SessionLocal
                        background_db = SessionLocal()
                        try:
                            audit_service.log_action(
                                db=background_db,
                                user_id=None,
                                action="login_failed",
                                resource_type="auth",
                                details={
                                    "username": username,
                                    "ip_address": ip_address,
                                    "failed_count": rate_limiting_service.get_failed_attempt_count(username)
                                }
                            )
                            background_db.commit()
                        finally:
                            background_db.close()
                    except Exception as e:
                        logger.warning(f"Audit log failed for failed login: {e}")
                
                # Start audit log as background task (non-blocking)
                asyncio.create_task(log_failed_login_async())
            except Exception as e:
                logger.warning(f"Failed to start audit log task for failed login: {e}")
            
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Kullanıcı adı veya şifre hatalı",
            )
        
        # Record successful attempt (clears recent failures)
        try:
            rate_limiting_service.record_successful_attempt(username, ip_address)
        except Exception as e:
            logger.warning(f"Failed to record successful attempt: {e}")
        
        # Get IP address for location-based validation
        ip_address = request.client.host if request.client else None
        
        # Check MFA requirements
        try:
            mfa_check = check_mfa_requirements(db, user, mfa_remember_token, ip_address)
        except Exception as e:
            logger.error(f"Error checking MFA requirements: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="An internal server error occurred. Please try again later."
            )
        
        if mfa_check.get("requires_mfa_setup"):
            # Create partial token for MFA setup
            try:
                mfa_token = auth_service.create_token_with_expiry(user, timedelta(minutes=10))
            except Exception as e:
                logger.error(f"Error creating MFA token: {e}", exc_info=True)
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="An internal server error occurred. Please try again later."
                )
            
            # CRITICAL: Create session for MFA setup - required for get_current_user to work
            # MFA setup endpoint uses get_current_user which requires an active session
            user_id_for_token = user.id if user.id <= 1000000 else user.id - 1000000  # AD users have offset
            session_service = SessionService(db)
            user_agent = request.headers.get("user-agent")
            device_fingerprint = None
            session = None
            session_id = None
            
            try:
                session = session_service.create_session(
                    user_id=user_id_for_token,
                    device_fingerprint=device_fingerprint,
                    ip_address=ip_address,
                    user_agent=user_agent
                )
                session_id = session.session_id
                logger.info(f"Session created successfully for MFA setup user {user.username} (user_id: {user_id_for_token})")
            except Exception as e:
                logger.error(f"Failed to create session for MFA setup user {user.username} (user_id: {user_id_for_token}): {e}", exc_info=True)
                # Session creation is REQUIRED - login fails if session cannot be created
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to create session. Please try again later."
                )
            
            return LoginResponse(
                access_token="",  # No full token yet
                role=user.role.value,
                requires_mfa_setup=True,
                mfa_token=mfa_token
            )
        
        if mfa_check.get("requires_mfa"):
            # Create partial token for MFA verification
            try:
                mfa_token = auth_service.create_token_with_expiry(user, timedelta(minutes=10))
            except Exception as e:
                logger.error(f"Error creating MFA token: {e}", exc_info=True)
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="An internal server error occurred. Please try again later."
                )
            
            # CRITICAL: Create session for MFA verification - required for get_current_user to work
            # MFA verify endpoint uses get_current_user which requires an active session
            user_id_for_token = user.id if user.id <= 1000000 else user.id - 1000000  # AD users have offset
            session_service = SessionService(db)
            user_agent = request.headers.get("user-agent")
            device_fingerprint = None
            session = None
            session_id = None
            
            try:
                session = session_service.create_session(
                    user_id=user_id_for_token,
                    device_fingerprint=device_fingerprint,
                    ip_address=ip_address,
                    user_agent=user_agent
                )
                session_id = session.session_id
                logger.info(f"Session created successfully for MFA verify user {user.username} (user_id: {user_id_for_token})")
            except Exception as e:
                logger.error(f"Failed to create session for MFA verify user {user.username} (user_id: {user_id_for_token}): {e}", exc_info=True)
                # Session creation is REQUIRED - login fails if session cannot be created
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to create session. Please try again later."
                )
            
            return LoginResponse(
                access_token="",  # No full token yet
                role=user.role.value,
                requires_mfa=True,
                mfa_token=mfa_token
            )
        
        # No MFA required - proceed with normal login
        try:
            token = auth_service.create_token(user)
            role = auth_service.get_user_role(user)
        except Exception as e:
            logger.error(f"Error creating access token: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="An internal server error occurred. Please try again later."
            )
        
        # Create session first (before refresh token) - REQUIRED for session timeout control
        user_id_for_token = user.id if user.id <= 1000000 else user.id - 1000000  # AD users have offset
        session_service = SessionService(db)
        user_agent = request.headers.get("user-agent")
        device_fingerprint = None  # Can be extracted from request if available
        session = None
        session_id = None
        
        try:
            session = session_service.create_session(
                user_id=user_id_for_token,
                device_fingerprint=device_fingerprint,
                ip_address=ip_address,
                user_agent=user_agent
            )
            session_id = session.session_id
            logger.info(f"Session created successfully for user {user.username} (user_id: {user_id_for_token})")
        except Exception as e:
            logger.error(f"Failed to create session for user {user.username} (user_id: {user_id_for_token}): {e}", exc_info=True)
            # Session creation is REQUIRED - login fails if session cannot be created
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create session. Please try again later."
            )
        
        # Create refresh token (with session_id if session was created)
        try:
            refresh_token_expire_days = get_refresh_token_expire_days(db)
            refresh_token_expires = datetime.now(timezone.utc) + timedelta(days=refresh_token_expire_days)
            refresh_token_value = create_refresh_token(
                {"sub": str(user_id_for_token), "role": role},
                expires_delta=timedelta(days=refresh_token_expire_days)
            )
        except Exception as e:
            logger.error(f"Error creating refresh token: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="An internal server error occurred. Please try again later."
            )
        
        # Store refresh token in database (with session_id)
        try:
            refresh_token_repo = RefreshTokenRepository(db)
            refresh_token_repo.create(user_id_for_token, refresh_token_value, refresh_token_expires, session_id=session_id)
        except Exception as e:
            logger.error(f"Error storing refresh token: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="An internal server error occurred. Please try again later."
            )
        
        # Audit log (non-blocking, fire-and-forget)
        # Use asyncio.create_task to run audit log in background
        try:
            import asyncio
            async def log_login_async():
                try:
                    audit_service = AuditService()
                    user_id_for_audit = None if user.id > 1000000 else user.id
                    # Create new DB session for background task
                    from app.core.database import SessionLocal
                    background_db = SessionLocal()
                    try:
                        audit_service.log_action(
                            db=background_db,
                            user_id=user_id_for_audit,
                            action="login",
                            resource_type="auth",
                            details={"username": user.username},
                        )
                        background_db.commit()
                    finally:
                        background_db.close()
                except Exception as e:
                    logger.warning(f"Audit log failed for login: {e}")
            
            # Start audit log as background task (non-blocking)
            asyncio.create_task(log_login_async())
        except Exception as e:
            logger.warning(f"Failed to start audit log task for login: {e}")
        
        # Check node-exporter status (non-blocking, skip if takes too long)
        # NOTE: This check is disabled during login to prevent timeout issues
        # Node exporter status can be checked separately via /api/v1/vms/monitoring endpoints
        node_exporter_check = None
        # Temporarily disabled to prevent login timeout
        # try:
        #     import asyncio
        #     node_exporter_service = NodeExporterService(db)
        #     try:
        #         check_results = await asyncio.wait_for(
        #             node_exporter_service.check_multiple_vms(user=user),
        #             timeout=0.5  # Very short timeout
        #         )
        #         vms_without_exporter = node_exporter_service.get_vms_without_node_exporter(check_results)
        #         
        #         if vms_without_exporter:
        #             node_exporter_check = {
        #                 "vms_without_exporter": vms_without_exporter,
        #                 "count": len(vms_without_exporter)
        #             }
        #     except asyncio.TimeoutError:
        #         logger.debug("Node-exporter check timeout during login, skipping")
        #     except Exception as e:
        #         logger.debug(f"Node-exporter check failed during login: {e}")
        # except Exception as e:
        #     logger.debug(f"Node-exporter check error during login: {e}")
        
        # Transaction'ı commit et (idle transaction'ları önlemek için)
        try:
            db.commit()
            logger.debug(f"Login transaction committed for user {user.username}")
        except Exception as e:
            logger.warning(f"Failed to commit login transaction: {e}")
            db.rollback()
        
        # Create response with httpOnly cookie for refresh token
        try:
            login_response = LoginResponse(
                access_token=token,
                role=role,
                refresh_token=refresh_token_value,
                node_exporter_check=node_exporter_check,
                license_status=_license_status_for_api(db),
            )
            
            # Use JSONResponse to set cookies
            json_response = JSONResponse(content=login_response.model_dump())
            json_response.set_cookie(
                key="refresh_token",
                value=refresh_token_value,
                httponly=True,
                secure=True,  # HTTPS only in production
                samesite="lax",
                expires=refresh_token_expires,
                max_age=int(timedelta(days=refresh_token_expire_days).total_seconds())
            )
            
            return json_response
        except Exception as e:
            logger.error(f"Error creating login response: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="An internal server error occurred. Please try again later."
            )
    
    except HTTPException:
        # Re-raise HTTP exceptions (rate limiting, authentication failures, etc.)
        raise
    except Exception as e:
        # Catch any unexpected exceptions
        logger.error(f"Unexpected error during login: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An internal server error occurred. Please try again later."
        )


@router.post("/login/mfa", response_model=LoginResponse)
async def login_with_mfa(
    request: Request,
    mfa_request: MFALoginRequest,
    db: Session = Depends(get_db)
):
    """
    Complete login with MFA verification.
    Use the mfa_token from initial login response.
    """
    from app.core.security import decode_access_token
    
    # Decode the partial MFA token
    try:
        payload = decode_access_token(mfa_request.mfa_token)
        username = payload.get("sub")
        role_str = payload.get("role")
    except Exception as e:
        logger.warning(f"Invalid MFA token: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired MFA token"
        )
    
    # Get IP address
    ip_address = request.client.host if request.client else None
    
    # Check rate limiting before MFA verification
    rate_limiting_service = RateLimitingService(db)
    is_allowed, error_message, wait_minutes = rate_limiting_service.check_rate_limit(username, ip_address)
    
    if not is_allowed:
        # Record failed attempt
        rate_limiting_service.record_failed_attempt(username, ip_address)
        
        # Log the rate limit block with error message
        logger.warning(f"Rate limit blocked (MFA) for username={username}, IP={ip_address}, error_message={error_message}, wait_minutes={wait_minutes}")
        
        # Audit log
        try:
            audit_service = AuditService()
            audit_service.log_action(
                db=db,
                user_id=None,
                action="rate_limit_blocked_mfa",
                resource_type="auth",
                details={
                    "username": username,
                    "ip_address": ip_address,
                    "wait_minutes": wait_minutes,
                    "error_message": error_message
                }
            )
        except Exception as e:
            logger.warning(f"Audit log failed for rate limit MFA: {e}")
        
        # Ensure error_message is not None
        if not error_message:
            error_message = f"Çok fazla başarısız deneme. Lütfen {wait_minutes or 15} dakika sonra tekrar deneyin."
        
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_message,
        )
    
    # Get user (AD or local)
    from app.models.user import UserType
    from app.repositories.user_repository import UserRepository
    
    user_repo = UserRepository(db)
    local_user = user_repo.get_by_username(username)
    
    ad_user_id = None
    user_id = None
    
    if local_user and local_user.user_type == UserType.LOCAL:
        # Local user
        user_id = local_user.id
        logger.info(f"MFA verify: Local user found: {username} (id: {user_id})")
    else:
        # AD user
        ad_user = get_ad_user_by_username(db, username)
        if not ad_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found"
            )
        ad_user_id = ad_user.id
        logger.info(f"MFA verify: AD user found: {username} (id: {ad_user_id})")
    
    mfa_service = MFAService(db)
    
    # Verify the code
    code = mfa_request.code.replace("-", "").strip()
    
    if len(code) == 6 and code.isdigit():
        # Regular TOTP code
        success = mfa_service.verify_user_code(ad_user_id=ad_user_id, user_id=user_id, code=code)
    else:
        # Backup code
        success = mfa_service.verify_backup_code(ad_user_id=ad_user_id, user_id=user_id, code=mfa_request.code)
    
    if not success:
        # Record failed attempt
        rate_limiting_service.record_failed_attempt(username, ip_address)
        
        # Audit log
        try:
            audit_service = AuditService()
            audit_service.log_action(
                db=db,
                user_id=None,
                action="mfa_verification_failed",
                resource_type="auth",
                details={
                    "username": username,
                    "ip_address": ip_address,
                    "failed_count": rate_limiting_service.get_failed_attempt_count(username)
                }
            )
        except Exception as e:
            logger.warning(f"Audit log failed for failed MFA: {e}")
        
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid verification code"
        )
    
    # Record successful attempt (clears recent failures)
    rate_limiting_service.record_successful_attempt(username, ip_address)
    
    # MFA verified - create full token
    from app.models.user import UserType
    
    auth_service = AuthService(db)
    access_token = None
    user_id_for_token = None
    final_role_str = role_str  # Default to role_str from token
    
    if user_id:
        # Local user
        local_user = user_repo.get_by_id(user_id)
        if not local_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found"
            )
        access_token = auth_service.create_token(local_user)
        user_id_for_token = local_user.id
        final_role_str = local_user.role.value
    else:
        # AD user
        role = UserRole.ADMIN if role_str == "admin" else UserRole.CUSTOMER
        temp_user = User(
            id=ad_user.id + 1000000,
            username=ad_user.username,
            email=ad_user.get_email or "",
            hashed_password="",
            role=role,
            user_type=UserType.AD,
            is_active=True,
        )
        access_token = auth_service.create_token(temp_user)
        user_id_for_token = ad_user.id
        final_role_str = role_str
    
    # Create session first (before refresh token) - REQUIRED for session timeout control
    session_service = SessionService(db)
    user_agent = request.headers.get("user-agent")
    device_fingerprint = mfa_request.device_fingerprint
    ip_address = request.client.host if request.client else None
    session = None
    session_id = None
    
    try:
        session = session_service.create_session(
            user_id=user_id_for_token,
            device_fingerprint=device_fingerprint,
            ip_address=ip_address,
            user_agent=user_agent
        )
        session_id = session.session_id
        logger.info(f"Session created successfully for MFA user {username} (user_id: {user_id_for_token})")
    except Exception as e:
        logger.error(f"Failed to create session for MFA user {username} (user_id: {user_id_for_token}): {e}", exc_info=True)
        # Session creation is REQUIRED - login fails if session cannot be created
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create session. Please try again later."
        )
    
    # Create refresh token (with session_id if session was created)
    refresh_token_expire_days = get_refresh_token_expire_days(db)
    refresh_token_expires = datetime.now(timezone.utc) + timedelta(days=refresh_token_expire_days)
    refresh_token_value = create_refresh_token(
        {"sub": str(user_id_for_token), "role": final_role_str},
        expires_delta=timedelta(days=refresh_token_expire_days)
    )
    
    # Store refresh token in database (with session_id)
    refresh_token_repo = RefreshTokenRepository(db)
    refresh_token_repo.create(user_id_for_token, refresh_token_value, refresh_token_expires, session_id=session_id)
    
    # Create response
    response = LoginResponse(
        access_token=access_token,
        role=final_role_str,
        refresh_token=refresh_token_value,
        license_status=_license_status_for_api(db),
    )
    
    # Create remember token if requested
    if mfa_request.remember_device:
        device_info = request.headers.get("User-Agent", "")
        device_fingerprint = mfa_request.device_fingerprint.get("fingerprint", "") if mfa_request.device_fingerprint else ""
        remember_token = mfa_service.create_remember_token(
            ad_user_id=ad_user_id,
            user_id=user_id,
            device_info=device_info,
            ip_address=ip_address,
            device_fingerprint=device_fingerprint
        )
        
        # Return the remember token in a cookie-friendly way
        # Frontend should set this as a cookie
        response_obj = JSONResponse(content=response.model_dump())
        response_obj.set_cookie(
            key="mfa_remember_token",
            value=remember_token,
            max_age=mfa_service.get_remember_days() * 24 * 60 * 60,
            httponly=True,
            secure=True,
            samesite="lax"
        )
        # Also set refresh token cookie
        response_obj.set_cookie(
            key="refresh_token",
            value=refresh_token_value,
            httponly=True,
            secure=True,
            samesite="lax",
            expires=refresh_token_expires,
            max_age=int(timedelta(days=refresh_token_expire_days).total_seconds())
        )
        
        # Audit log
        audit_service = AuditService()
        try:
            audit_service.log_action(
                db=db,
                user_id=None,
                action="mfa_login",
                resource_type="auth",
                details={"username": username, "remembered": True}
            )
        except Exception as e:
            logger.warning(f"Audit log failed: {e}")
        
        return response_obj
    
    # Audit log
    audit_service = AuditService()
    try:
        audit_service.log_action(
            db=db,
            user_id=None,
            action="mfa_login",
            resource_type="auth",
            details={"username": username}
        )
    except Exception as e:
        logger.warning(f"Audit log failed: {e}")
    
    # Set refresh token cookie even if remember_device is False
    response_obj = JSONResponse(content=response.model_dump())
    response_obj.set_cookie(
        key="refresh_token",
        value=refresh_token_value,
        httponly=True,
        secure=True,
        samesite="lax",
        expires=refresh_token_expires,
        max_age=int(timedelta(days=refresh_token_expire_days).total_seconds())
    )
    
    return response_obj


@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    refresh_token_cookie: Optional[str] = Cookie(None, alias="refresh_token")
):
    """Logout - Token'ı blacklist'e ekle, refresh token'ı revoke et, session'ı invalidate et"""
    try:
        from app.services.token_blacklist_service import TokenBlacklistService
        
        # Get token from Authorization header
        authorization = request.headers.get("Authorization")
        if authorization and authorization.startswith("Bearer "):
            token = authorization.split(" ")[1]
            
            try:
                # Add token to blacklist
                blacklist_service = TokenBlacklistService(db)
                blacklist_service.blacklist_token(token)
            except Exception as e:
                logger.warning(f"Failed to blacklist token: {e}", exc_info=True)
        
        # Invalidate session
        # Get session ID from refresh token (preferred method)
        session_id = None
        session_service = SessionService(db)
        
        if refresh_token_cookie:
            try:
                refresh_token_repo = RefreshTokenRepository(db)
                # Get session_id from refresh token (even if revoked, to find the correct session)
                session_id = refresh_token_repo.get_session_id_by_token(refresh_token_cookie, include_revoked=True)
                # Revoke refresh token
                refresh_token_repo.revoke_token(refresh_token_cookie)
            except Exception as e:
                logger.warning(f"Failed to revoke refresh token: {e}", exc_info=True)
        
        # If no session_id from refresh token, try header
        if not session_id:
            session_id = request.headers.get("X-Session-ID")
        
        # Invalidate session if session_id is available
        if session_id:
            try:
                session_service.invalidate_session(session_id)
            except Exception as e:
                logger.warning(f"Failed to invalidate session: {e}", exc_info=True)
        # Note: If session_id is not found (e.g., refresh token already revoked),
        # we don't invalidate all sessions. The refresh token is already revoked,
        # so the user cannot refresh their access token anyway.
        
        # Clear refresh token cookie
        response.delete_cookie(
            key="refresh_token",
            httponly=True,
            secure=True,
            samesite="lax"
        )
        
        # Audit log (non-blocking, fire-and-forget)
        try:
            import asyncio
            async def log_logout_async():
                try:
                    audit_service = AuditService()
                    user_id_for_audit = None if current_user.id > 1000000 else current_user.id
                    # Create new DB session for background task
                    from app.core.database import SessionLocal
                    background_db = SessionLocal()
                    try:
                        audit_service.log_action(
                            db=background_db,
                            user_id=user_id_for_audit,
                            action="logout",
                            resource_type="auth",
                            details={"username": current_user.username},
                        )
                        background_db.commit()
                    finally:
                        background_db.close()
                except Exception as e:
                    logger.warning(f"Audit log failed for logout: {e}")
            
            # Start audit log as background task (non-blocking)
            asyncio.create_task(log_logout_async())
        except Exception as e:
            logger.warning(f"Failed to start audit log task for logout: {e}")
        
        return {"message": "Logged out successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Logout error: {e}", exc_info=True)
        # Even if there's an error, try to clear the cookie
        try:
            response.delete_cookie(
                key="refresh_token",
                httponly=True,
                secure=True,
                samesite="lax"
            )
        except:
            pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred during logout"
        )


@router.post("/refresh", response_model=LoginResponse)
async def refresh_token(
    request: Request,
    response: Response,
    refresh_token_cookie: Optional[str] = Cookie(None, alias="refresh_token"),
    db: Session = Depends(get_db)
):
    """
    Refresh access token using refresh token.
    Refresh token can be provided via cookie (httpOnly) or request body.
    """
    # Get refresh token from cookie or request body
    refresh_token_value = refresh_token_cookie
    
    if not refresh_token_value:
        # Try to get from request body
        try:
            body = await request.json()
            refresh_token_value = body.get("refresh_token")
        except Exception:
            pass
    
    if not refresh_token_value:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token not provided"
        )
    
    # Decode refresh token
    payload = decode_refresh_token(refresh_token_value)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token"
        )
    
    # Get user ID from payload
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token payload"
        )
    
    # Verify refresh token in database
    refresh_token_repo = RefreshTokenRepository(db)
    refresh_token_obj = refresh_token_repo.get_by_token(refresh_token_value)
    
    if not refresh_token_obj or not refresh_token_obj.is_valid():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is revoked or expired"
        )
    
    # Update last used timestamp
    refresh_token_obj.last_used_at = datetime.now(timezone.utc)
    db.commit()
    
    # Get user - try users table first, then ad_users table
    from app.repositories.user_repository import UserRepository
    user_repo = UserRepository(db)
    user = user_repo.get_by_id(int(user_id))
    
    # If not found in users table, try ad_users table
    if not user:
        ad_user_repo = ADUserRepository(db)
        ad_user = ad_user_repo.get_by_id(int(user_id))
        
        if not ad_user or not ad_user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found or inactive"
            )
        
        # Create temporary User object for AD user (for token generation)
        role = UserRole.ADMIN if ad_user.user_role == ADUserRole.ADMIN else UserRole.CUSTOMER
        user = User(
            id=ad_user.id + 1000000,  # AD users have offset
            username=ad_user.username,
            email=ad_user.get_email or "",
            hashed_password="",
            role=role,
            is_active=True,
        )
    elif not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive"
        )
    elif user.user_type == UserType.LOCAL and not user.is_unlimited_access and user.access_expires_at:
        expires_at = user.access_expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Local user access has expired"
            )
    
    # Create new access token
    auth_service = AuthService(db)
    new_access_token = auth_service.create_token(user)
    
    # Optionally rotate refresh token (security best practice)
    # For now, we'll keep the same refresh token but update last_used_at
    
    # Set httpOnly cookie for refresh token
    refresh_token_expire_days = get_refresh_token_expire_days(db)
    refresh_token_expires = datetime.now(timezone.utc) + timedelta(days=refresh_token_expire_days)
    response.set_cookie(
        key="refresh_token",
        value=refresh_token_value,
        httponly=True,
        secure=True,  # HTTPS only in production
        samesite="lax",
        expires=refresh_token_expires,
        max_age=int(timedelta(days=refresh_token_expire_days).total_seconds())
    )
    
    return LoginResponse(
        access_token=new_access_token,
        role=user.role.value,
        refresh_token=refresh_token_value,  # Return in response for frontend storage (if needed)
        license_status=_license_status_for_api(db),
    )


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(
    current_user: User = Depends(get_current_user),
    refresh_token_cookie: Optional[str] = Cookie(None, alias="refresh_token"),
    db: Session = Depends(get_db)
):
    """Mevcut kullanıcı bilgileri"""
    # Get session_id from refresh token
    session_id = None
    if refresh_token_cookie:
        try:
            from app.repositories.refresh_token_repository import RefreshTokenRepository
            refresh_token_repo = RefreshTokenRepository(db)
            session_id = refresh_token_repo.get_session_id_by_token(refresh_token_cookie, include_revoked=False)
            logger.info(f"GET /me: refresh_token_cookie exists, session_id={session_id[:16] + '...' if session_id else None}")
        except Exception as e:
            logger.warning(f"GET /me: Error getting session_id from refresh token: {e}")
            session_id = None
    else:
        logger.info(f"GET /me: refresh_token_cookie is None")
    
    # CRITICAL: Session is REQUIRED for session timeout control
    # If no session found, user must login again
    if not session_id:
        logger.warning(f"GET /me: No session found for user {current_user.username}, session is required")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or not found. Please login again.",
            headers={"error_code": "SESSION_TIMEOUT"}
        )
    
    # Verify session exists and is not expired
    session_service = SessionService(db)
    session = session_service.get_session(session_id)
    if not session:
        logger.warning(f"GET /me: Session not found or expired for user {current_user.username} (session_id: {session_id[:16]}...)")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity. Please login again.",
            headers={"error_code": "SESSION_TIMEOUT"}
        )
    
    # Check if session has timed out (idle timeout)
    if session.is_expired():
        logger.warning(f"GET /me: Session expired for user {current_user.username} (session_id: {session_id[:16]}..., expires_at: {session.expires_at})")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity. Please login again.",
            headers={"error_code": "SESSION_TIMEOUT"}
        )
    
    # Update session activity (middleware also does this, but extra check for safety)
    if not session_service.update_activity(session_id):
        logger.warning(f"GET /me: Session activity update failed for user {current_user.username} (session_id: {session_id[:16]}...)")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity. Please login again.",
            headers={"error_code": "SESSION_TIMEOUT"}
        )
    
    response_data = UserResponse(
        id=current_user.id,
        username=current_user.username,
        email=current_user.get_email or None,  # Handle None case for local users
        role=current_user.role.value,
        session_id=session_id,
        license_status=_license_status_for_api(db),
    )
    logger.info(f"GET /me response for {current_user.username}: session_id={session_id[:16] + '...' if session_id else 'None'}")
    return response_data
