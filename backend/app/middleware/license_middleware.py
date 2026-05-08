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
        "/api/v1/auth/me",
        "/api/v1/auth/logout",
        "/api/v1/auth/refresh",
        "/api/v1/license/upload",
        "/api/v1/license/status",
        "/api/v1/license/validate",
        "/api/v1/vmperformance/internal/vcenter-metrics",
    ]
    
    def __init__(self, app: ASGIApp):
        super().__init__(app)
    
    async def dispatch(self, request: Request, call_next: Callable):
        # Skip license check for whitelisted paths (exact match)
        if request.url.path in self.SKIP_LICENSE_CHECK_PATHS:
            logger.debug(f"License check skipped (whitelist exact): {request.url.path}")
            return await call_next(request)
        
        # Check if path starts with any skip path (but not "/" which matches everything)
        for skip_path in self.SKIP_LICENSE_CHECK_PATHS:
            # Skip "/" path in startswith check (it matches everything)
            if skip_path == "/":
                continue
            if request.url.path.startswith(skip_path):
                logger.debug(f"License check skipped (whitelist prefix): {request.url.path} (matches {skip_path})")
                return await call_next(request)
        
        # Get database session using SessionLocal directly (middleware pattern)
        from app.core.database import SessionLocal
        from sqlalchemy.exc import ProgrammingError, OperationalError, InvalidRequestError
        db = SessionLocal()
        try:
            # Check license status
            license_status = LicenseService.check_license_status(db)
            logger.debug(f"License check for {request.url.path}: status={license_status['status']}, method={request.method}")
            
            # Handle different license statuses
            if license_status["status"] == "locked":
                # System is completely locked
                error_message = "System is locked. Grace period has expired. Please upload a valid license."
                logger.warning(f"License check failed - BLOCKING REQUEST for {request.url.path}: {license_status['status']}")
                try:
                    db.rollback()
                except Exception:
                    pass
                db.close()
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
                try:
                    db.rollback()
                except Exception:
                    pass
                db.close()
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "detail": error_message,
                        "license_status": license_status["status"]
                    }
                )
            
            # License is valid (active or grace_period), continue
            db.close()
            return await call_next(request)
        except (ProgrammingError, OperationalError) as e:
            # Database errors - always fail-open to prevent blocking legitimate requests
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"License middleware: Database table missing (likely during migration). Allowing request: {e}")
            elif "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                logger.warning(f"License middleware: Transaction abort detected. Rolling back and allowing request: {e}")
            else:
                # Other database errors - fail-open to prevent blocking legitimate requests
                logger.warning(f"License middleware: Database error detected ({e}). Allowing request but this should be investigated.")
            # Fail-open: Always allow request on database errors
            try:
                db.rollback()
            except Exception:
                pass
            db.close()
            return await call_next(request)
        except (InvalidRequestError, Exception) as e:
            # Check if error is related to transaction abort or missing tables
            error_str = str(e).lower()
            if "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                logger.warning(f"License middleware: Transaction abort detected. Rolling back and allowing request: {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                db.close()
                # Fail-open: Allow request after rollback
                return await call_next(request)
            elif any(keyword in error_str for keyword in ["undefinedtable", "does not exist", "relation", "no such table"]):
                # Missing table - likely migration issue, allow request but log warning
                logger.warning(f"License middleware: Missing table detected ({e}). Allowing request but this should be fixed.")
                try:
                    db.rollback()
                except Exception:
                    pass
                db.close()
                return await call_next(request)  # Fail-open
            # For other errors, still fail-open to prevent blocking legitimate requests
            logger.error(f"License middleware: Unexpected error ({e}). Allowing request but this should be investigated.", exc_info=True)
            try:
                db.rollback()
            except Exception:
                pass
            db.close()
            return await call_next(request)  # Fail-open
        finally:
            # Ensure session is closed even if exception occurs
            try:
                if db.is_active:
                    db.rollback()
            except Exception:
                pass
            try:
                db.close()
            except Exception:
                pass

