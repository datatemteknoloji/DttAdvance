"""
License Middleware
Check license status on every request
"""
from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp
from typing import Callable
from app.core.database import get_db
from app.services.license_service import LicenseService
from app.core.logging import get_logger

logger = get_logger(__name__)


class LicenseMiddleware(BaseHTTPMiddleware):
    """License middleware to check license status on every request"""
    
    # Endpoints to skip license check
    SKIP_LICENSE_CHECK_PATHS = [
        "/health",
        "/",
        "/api/v1/auth/login",
        "/api/v1/auth/sso/login",
        "/api/v1/auth/sso/status",
        "/api/v1/license/upload",
        "/api/v1/license/status",
        "/api/v1/license/validate",
    ]
    
    def __init__(self, app: ASGIApp):
        super().__init__(app)
    
    async def dispatch(self, request: Request, call_next: Callable):
        # Skip license check for whitelisted paths (exact match)
        if request.url.path in self.SKIP_LICENSE_CHECK_PATHS:
            logger.info(f"License check skipped (whitelist exact): {request.url.path}")
            return await call_next(request)
        
        # Check if path starts with any skip path (but not "/" which matches everything)
        for skip_path in self.SKIP_LICENSE_CHECK_PATHS:
            # Skip "/" path in startswith check (it matches everything)
            if skip_path == "/":
                continue
            if request.url.path.startswith(skip_path):
                logger.info(f"License check skipped (whitelist prefix): {request.url.path} (matches {skip_path})")
                return await call_next(request)
        
        # Get database session using SessionLocal directly (middleware pattern)
        from app.core.database import SessionLocal
        from sqlalchemy.exc import ProgrammingError, OperationalError
        db = SessionLocal()
        try:
            # Check license status
            license_status = LicenseService.check_license_status(db)
            logger.info(f"License check for {request.url.path}: status={license_status['status']}, method={request.method}")
            
            # Handle different license statuses
            if license_status["status"] == "locked":
                # System is completely locked
                error_message = "System is locked. Grace period has expired. Please upload a valid license."
                logger.warning(f"License check failed - BLOCKING REQUEST for {request.url.path}: {license_status['status']}")
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "detail": error_message,
                        "license_status": license_status["status"]
                    }
                )
            elif license_status["status"] not in ["active", "grace_period"]:
                # Other invalid statuses
                error_message = "License validation failed. Please contact support."
                logger.warning(f"License check failed for {request.url.path}: {license_status['status']}")
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "detail": error_message,
                        "license_status": license_status["status"]
                    }
                )
            
            # License is valid (active or grace_period), continue
            return await call_next(request)
        except (ProgrammingError, OperationalError) as e:
            # Database table missing errors (e.g., during migration or fresh install)
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"License middleware: Database table missing (likely during migration). Allowing request: {e}")
                # Fail-open: Allow request if tables are missing (migration scenario)
                return await call_next(request)
            else:
                # Other database errors - fail closed for security
                logger.error(f"License middleware database error: {e}", exc_info=True)
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "detail": "License validation error. Please contact support.",
                        "error": "License check failed"
                    }
                )
        except Exception as e:
            logger.error(f"License middleware error: {e}", exc_info=True)
            # Fail closed: On error, block request for security
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "detail": "License validation error. Please contact support.",
                    "error": "License check failed"
                }
            )
        finally:
            db.close()

