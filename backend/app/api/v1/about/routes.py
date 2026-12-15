"""
About Routes
Application information endpoint (version, license, system info)
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.config import settings
from app.services.license_service import LicenseService
from app.core.logging import get_logger
from datetime import datetime
import os

logger = get_logger(__name__)

router = APIRouter(prefix="/about", tags=["about"])


@router.get("")
async def get_about_info(
    db: Session = Depends(get_db)
):
    """
    Get application information (version, license, system info)
    Public endpoint (no auth required)
    """
    try:
        # Get license status
        license_status = LicenseService.check_license_status(db)
        
        # Get installation date
        installation_date = LicenseService.get_installation_date(db)
        
        # Get license info (if available)
        license_info = None
        try:
            license_info = LicenseService.get_license_info(db)
        except Exception:
            # License info not available (no license or not admin)
            pass
        
        # Get build date from environment or use current time as fallback
        build_date = os.getenv("BUILD_DATE")
        if not build_date:
            # Try to get from VERSION file if exists
            version_file = os.path.join(settings.APP_BASE_DIR, "VERSION")
            if os.path.exists(version_file):
                try:
                    stat = os.stat(version_file)
                    build_date = datetime.fromtimestamp(stat.st_mtime).isoformat() + "Z"
                except Exception:
                    pass
        
        # Get frontend version from package.json (if available)
        frontend_version = settings.APP_VERSION  # Default: frontend/package.json backend container'da yok; sürümler birlikte çıkar
        package_json_path = os.path.join(settings.APP_BASE_DIR, "frontend", "package.json")
        if os.path.exists(package_json_path):
            try:
                import json
                with open(package_json_path, 'r', encoding='utf-8') as f:
                    package_data = json.load(f)
                    frontend_version = package_data.get("version", frontend_version)
            except Exception:
                pass
        
        # Determine environment
        environment = "production"
        if settings.DEBUG:
            environment = "development"
        
        return {
            "app_name": settings.APP_NAME,
            "app_version": settings.APP_VERSION,
            "backend_version": settings.APP_VERSION,
            "frontend_version": frontend_version,
            "build_date": build_date,
            "license_status": license_status.get("status", "unknown"),
            "license_type": license_info.get("license_type") if license_info and isinstance(license_info, dict) else None,
            "license_expires_at": license_info.get("expires_at") if license_info and isinstance(license_info, dict) else None,
            "installation_date": installation_date.isoformat() + "Z" if installation_date else None,
            "environment": environment,
            "debug_mode": settings.DEBUG
        }
    except Exception as e:
        logger.error(f"Failed to get about info: {e}", exc_info=True)
        # Return basic info even if license check fails
        return {
            "app_name": settings.APP_NAME,
            "app_version": settings.APP_VERSION,
            "backend_version": settings.APP_VERSION,
            "frontend_version": settings.APP_VERSION,
            "build_date": None,
            "license_status": "unknown",
            "license_type": None,
            "license_expires_at": None,
            "installation_date": None,
            "environment": "production" if not settings.DEBUG else "development",
            "debug_mode": settings.DEBUG
        }

