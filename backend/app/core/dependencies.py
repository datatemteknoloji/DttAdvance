from typing import Optional
from datetime import datetime, timezone
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.user import User, UserRole, UserType
from app.repositories.user_repository import UserRepository
from app.repositories.ad_repository import ADUserRepository
from app.services.token_blacklist_service import TokenBlacklistService

security = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    """Mevcut kullanıcıyı token'dan al - AD kullanıcıları için de çalışır"""
    from app.core.logging import get_logger
    logger = get_logger(__name__)
    
    if credentials is None:
        # Log request headers for debugging
        auth_header = request.headers.get("Authorization")
        all_headers = dict(request.headers)
        logger.error(
            f"get_current_user: credentials is None - Authorization header missing or invalid. "
            f"Auth header: {auth_header}, All headers: {list(all_headers.keys())}"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authenticated",
        )
    token = credentials.credentials
    logger.debug(f"get_current_user: token received for username extraction")
    
    # Check if token is blacklisted
    blacklist_service = TokenBlacklistService(db)
    if blacklist_service.is_token_blacklisted(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    
    payload = decode_access_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    
    # Check token expiration
    from datetime import datetime, timezone
    exp = payload.get("exp")
    if exp and datetime.fromtimestamp(exp, tz=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    
    username: str = payload.get("sub")
    if username is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    
    # Önce normal kullanıcı tablosunda ara
    user_repo = UserRepository(db)
    user = user_repo.get_by_username(username)
    
    # Bulunamazsa AD kullanıcı tablosunda ara
    ad_user = None
    if user is None:
        ad_user_repo = ADUserRepository(db)
        ad_user = ad_user_repo.get_by_username(username)
        
        if ad_user and ad_user.is_active:
            # AD kullanıcısı için geçici User objesi oluştur
            role = UserRole.ADMIN if ad_user.user_role.value == "admin" else UserRole.CUSTOMER
            
            # Role "none" ise giriş yapamaz
            if ad_user.user_role.value == "none":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Kullanıcı yetkisi yok",
                )
            
            # Geçici User objesi oluştur (AD kullanıcıları için)
            user = User(
                id=ad_user.id + 1000000,  # AD kullanıcıları için unique ID
                username=ad_user.username,
                email=ad_user.email or "",
                hashed_password="",  # AD kullanıcıları için password gerekmez
                role=role,
                user_type=UserType.AD,  # AD user type
                is_active=True,
            )
    
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    if user.user_type == UserType.LOCAL:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User is inactive",
            )
        if not user.is_unlimited_access and user.access_expires_at:
            expires_at = user.access_expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Local user access has expired",
                )
    
    # CRITICAL: Check if user has an active session
    # If session was invalidated, user should not be able to use the token
    # This prevents users from staying logged in after session invalidation
    from app.services.session_service import SessionService
    from app.models.session import Session as SessionModel
    
    session_service = SessionService(db)
    user_id_for_session_check = None
    
    if user.user_type == UserType.LOCAL or user.user_type == UserType.ROOT:
        # Local or root user - use actual user.id (but adjust if > 1000000)
        user_id_for_session_check = user.id if user.id <= 1000000 else user.id - 1000000
    elif user.user_type == UserType.AD and ad_user:
        # AD user - use ad_user.id
        user_id_for_session_check = ad_user.id
    
    # Check if user has an active session
    if user_id_for_session_check:
        active_session = db.query(SessionModel).filter(
            SessionModel.user_id == user_id_for_session_check
        ).order_by(SessionModel.last_activity.desc()).first()
        
        # If no active session found, token is invalid (session was invalidated)
        if not active_session or active_session.is_expired():
            logger.warning(f"Token validation failed: No active session found for user {username} (user_id: {user_id_for_session_check}). Session may have been invalidated.")
            # Blacklist the token to prevent further use
            try:
                blacklist_service.blacklist_token(token)
                logger.info(f"Token blacklisted due to missing/invalid session for user {username}")
            except Exception as e:
                logger.warning(f"Failed to blacklist token after session check: {e}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired or invalidated. Please login again.",
            )
    
    logger.debug(f"get_current_user: username={username}, user found={user is not None}, user_type={user.user_type if user else None}")
    
    # Eğer user bulunursa ve user_type 'local' veya 'root' ise doğrudan döndür
    if user.user_type == UserType.LOCAL or user.user_type == UserType.ROOT:
        logger.debug(f"get_current_user: returning {user.user_type.value} user: {user.username}, role={user.role.value}")
        return user
    
    return user


async def get_current_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """Admin yetkisi kontrolü - Root user her zaman admin yetkisine sahiptir"""
    # Root user her zaman admin yetkisine sahiptir
    if current_user.username == "root" or current_user.user_type == UserType.ROOT:
        return current_user
    
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin yetkisi gerekli",
        )
    return current_user


async def get_current_root_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Root/Developer yetkisi kontrolü - Sadece root kullanıcı erişebilir"""
    if current_user.username != "root":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Root/Developer yetkisi gerekli",
        )
    return current_user









