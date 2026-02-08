"""
License Routes
License upload, status, and validation endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.dependencies import get_current_admin, get_current_root_user
from app.services.license_service import LicenseService
from app.core.logging import get_logger
from app.core.audit import AuditService
from typing import Dict
import json

logger = get_logger(__name__)

router = APIRouter(prefix="/license", tags=["license"])


@router.post("/upload")
async def upload_license(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_root_user)
):
    """
    Upload and activate license file
    Root only
    """
    try:
        # Check file extension
        if not file.filename.endswith('.json'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="License file must be a JSON file (.json)"
            )
        
        # Read file content
        content = await file.read()
        
        # Parse JSON
        try:
            license_json = json.loads(content.decode('utf-8'))
        except json.JSONDecodeError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid JSON format: {str(e)}"
            )
        
        # Validate and activate license
        try:
            license = LicenseService.activate_license(db, license_json)
            
            # Get license info for response
            license_info = LicenseService.get_license_info(db)
            
            license_id = license_json.get('license_id', 'unknown')
            customer_name = license_json.get('customer', {}).get('name', 'unknown')
            license_type = license_json.get('license_type', 'unknown')
            expires_at = license_json.get('validity', {}).get('expires_at', 'unknown')
            
            logger.info(f"License uploaded and activated by {current_user.username}: {license_id}")
            
            # Audit log: License upload
            AuditService.log_action(
                db=db,
                user_id=current_user.id,
                action="license_uploaded",
                resource_type="license",
                resource_id=license_id,
                details={
                    "license_id": license_id,
                    "customer_name": customer_name,
                    "license_type": license_type,
                    "expires_at": expires_at,
                    "uploaded_by": current_user.username
                }
            )
            
            return {
                "message": "License uploaded and activated successfully",
                "license": license_info
            }
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e)
            )
        except Exception as e:
            logger.error(f"Failed to activate license: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to activate license: {str(e)}"
            )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"License upload error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"License upload failed: {str(e)}"
        )


@router.get("/status")
async def get_license_status(
    db: Session = Depends(get_db)
):
    """
    Get current license status
    Public endpoint (no auth required for status check)
    """
    try:
        status = LicenseService.check_license_status(db)
        return status
    except Exception as e:
        logger.error(f"Failed to get license status: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get license status: {str(e)}"
        )


@router.get("/info")
async def get_license_info(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_admin)
):
    """
    Get detailed license information
    Admin only
    """
    try:
        license_info = LicenseService.get_license_info(db)
        if not license_info:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active license found"
            )
        return license_info
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get license info: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get license info: {str(e)}"
        )


@router.post("/validate")
async def validate_license_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_root_user)
):
    """
    Validate license file without activating
    Root only
    """
    try:
        # Check file extension
        if not file.filename.endswith('.json'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="License file must be a JSON file (.json)"
            )
        
        # Read file content
        content = await file.read()
        
        # Parse JSON
        try:
            license_json = json.loads(content.decode('utf-8'))
        except json.JSONDecodeError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid JSON format: {str(e)}"
            )
        
        # Validate license
        try:
            validation_result = LicenseService.validate_license_file(license_json)
            
            return {
                "valid": True,
                "message": "License file is valid",
                "validation": validation_result
            }
        except ValueError as e:
            return {
                "valid": False,
                "message": str(e),
                "validation": None
            }
        except Exception as e:
            logger.error(f"License validation error: {e}", exc_info=True)
            return {
                "valid": False,
                "message": f"Validation error: {str(e)}",
                "validation": None
            }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"License validate error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"License validation failed: {str(e)}"
        )

