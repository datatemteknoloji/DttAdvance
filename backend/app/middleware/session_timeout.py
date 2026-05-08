"""
Session Timeout Middleware
Checks session activity and invalidates expired sessions
"""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response, JSONResponse
from starlette.types import ASGIApp
from sqlalchemy.orm import Session
from app.core.database import SessionLocal, set_db_session_context, clear_db_session_context
from app.services.session_service import SessionService
from app.core.logging import get_logger
from app.core.security import decode_access_token
from fastapi import status
from datetime import datetime, timezone

logger = get_logger(__name__)


class SessionTimeoutMiddleware(BaseHTTPMiddleware):
    """Middleware to check and update session activity"""
    
    def __init__(self, app: ASGIApp):
        super().__init__(app)
        # Paths that don't require session check
        self.excluded_paths = [
            "/api/v1/auth/login",
            "/api/v1/auth/sso/login",
            "/api/v1/auth/refresh",
            "/api/v1/auth/logout",
            # NOTE: /api/v1/auth/me is NOT excluded - session activity must be updated
            # to properly enforce session timeout
            "/health",
            "/docs",
            "/openapi.json",
            "/redoc",
            "/api/v1/vmperformance/internal",
        ]
    
    async def dispatch(self, request: Request, call_next):
        # Skip session check for excluded paths
        if any(request.url.path.startswith(path) for path in self.excluded_paths):
            return await call_next(request)
        
        # Try to get session ID from header or cookie first
        session_id = request.headers.get("X-Session-ID")
        if not session_id:
            session_id = request.cookies.get("session_id")
        
        # Shared DB session for this request (to be used by endpoint dependencies)
        # This prevents opening 2 separate DB sessions (middleware + endpoint)
        db = None
        
        # If no session ID, try to get from token and find session by user_id
        if not session_id:
            # Get token from Authorization header
            auth_header = request.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                token = auth_header.split(" ")[1]
                payload = decode_access_token(token)
                if payload:
                    # Check token expiration
                    exp = payload.get("exp")
                    if exp and datetime.fromtimestamp(exp, tz=timezone.utc) >= datetime.now(timezone.utc):
                        username = payload.get("sub")
                        if username:
                            db = SessionLocal()
                            try:
                                # Get user_id from username
                                from app.repositories.user_repository import UserRepository
                                from app.repositories.ad_repository import ADUserRepository
                                
                                user_repo = UserRepository(db)
                                user = user_repo.get_by_username(username)
                                user_id = None
                                
                                if user:
                                    user_id = user.id if user.id <= 1000000 else user.id - 1000000
                                else:
                                    ad_user_repo = ADUserRepository(db)
                                    ad_user = ad_user_repo.get_by_username(username)
                                    if ad_user:
                                        user_id = ad_user.id
                                
                                if user_id:
                                    # Get most recent session for user (including expired ones)
                                    session_service = SessionService(db)
                                    from app.models.session import Session as SessionModel
                                    user_sessions = db.query(SessionModel).filter(
                                        SessionModel.user_id == user_id
                                    ).order_by(SessionModel.last_activity.desc()).limit(1).all()
                                    
                                    if user_sessions:
                                        # Use most recent session
                                        most_recent_session = user_sessions[0]
                                        
                                        # CRITICAL: Check if session is expired (expires_at)
                                        if most_recent_session.is_expired():
                                            logger.warning(f"Session expired (expires_at): {most_recent_session.session_id[:16]}... for user_id={user_id} (expires_at: {most_recent_session.expires_at}, current: {datetime.now(timezone.utc)})")
                                            db.close()
                                            return JSONResponse(
                                                status_code=status.HTTP_401_UNAUTHORIZED,
                                                content={
                                                    "detail": "Session expired due to inactivity. Please login again.",
                                                    "error_code": "SESSION_TIMEOUT"
                                                }
                                            )
                                        
                                        session_id = most_recent_session.session_id
                                    else:
                                        # No session found - this is OK for first-time login
                                        # But if user has a valid token, they should have a session
                                        # Don't create session here - let it be created on next request cycle
                                        # This prevents creating sessions for excluded paths
                                        logger.debug(f"No session found for user_id={user_id}, will create on next request")
                            except Exception as e:
                                logger.debug(f"Error getting session from token: {e}")
                                if db:
                                    db.close()
                                    db = None
        
        if session_id:
            # Reuse existing session if available, otherwise create new one
            if db is None:
                db = SessionLocal()
            
            try:
                session_service = SessionService(db)
                
                # Get session and check expires_at BEFORE update_activity
                session = session_service.get_session(session_id)
                if not session:
                    logger.warning(f"Session not found: {session_id[:16]}...")
                    if db:
                        db.close()
                    return JSONResponse(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        content={
                            "detail": "Session expired due to inactivity. Please login again.",
                            "error_code": "SESSION_TIMEOUT"
                        }
                    )
                
                # CRITICAL: Check if session is expired (expires_at) BEFORE updating activity
                if session.is_expired():
                    logger.warning(f"Session expired (expires_at): {session_id[:16]}...")
                    if db:
                        db.close()
                    return JSONResponse(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        content={
                            "detail": "Session expired due to inactivity. Please login again.",
                            "error_code": "SESSION_TIMEOUT"
                        }
                    )
                
                # Update session activity (this also checks idle timeout based on last_activity)
                if session_service.update_activity(session_id):
                    # Session is active, store DB session in context variable for endpoint to reuse
                    # This prevents opening 2 separate DB sessions (middleware + endpoint)
                    set_db_session_context(db)
                    
                    try:
                        # Continue to endpoint (session will be reused by get_db() dependency)
                        response = await call_next(request)
                        return response
                    finally:
                        # Close session after response is sent and clear context
                        if db:
                            db.close()
                        clear_db_session_context()
                else:
                    # Session expired or invalid - return 401 Unauthorized
                    logger.warning(f"Session expired or invalid: {session_id[:16]}...")
                    if db:
                        db.close()
                    return JSONResponse(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        content={
                            "detail": "Session expired due to inactivity. Please login again.",
                            "error_code": "SESSION_TIMEOUT"
                        }
                    )
            except Exception as e:
                logger.error(f"Session timeout middleware error: {e}")
                if db:
                    db.close()
                # Continue on error (don't block request)
        
        # Continue request (authentication will be checked by get_current_user)
        # No session found, endpoint will create its own session
        return await call_next(request)
        
        # Continue request (authentication will be checked by get_current_user)
        return await call_next(request)

