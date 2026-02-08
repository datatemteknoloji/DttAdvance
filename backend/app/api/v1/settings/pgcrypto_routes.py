"""
pgcrypto Extension Management Routes
Database-level encryption için pgcrypto extension kontrolü ve yönetimi
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.dependencies import get_current_admin
from app.models.user import User
from app.core.security import (
    check_pgcrypto_extension,
    create_pgcrypto_extension,
    encrypt_column_value,
    decrypt_column_value
)
from app.core.logging import get_logger
from app.core.audit import AuditService
from app.core.config import settings

logger = get_logger(__name__)

router = APIRouter(tags=["pgcrypto"])


@router.get("/pgcrypto/status")
async def get_pgcrypto_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """Check pgcrypto extension status (admin only)"""
    is_installed = check_pgcrypto_extension(db)
    
    return {
        "installed": is_installed,
        "message": "pgcrypto extension is installed" if is_installed else "pgcrypto extension is not installed"
    }


@router.post("/pgcrypto/install")
async def install_pgcrypto(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """Install pgcrypto extension (admin only)"""
    # Check if already installed
    if check_pgcrypto_extension(db):
        return {
            "success": True,
            "message": "pgcrypto extension is already installed"
        }
    
    # Install extension
    success = create_pgcrypto_extension(db)
    
    if success:
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="pgcrypto_extension_installed",
            resource_type="database",
            resource_id=None,
            details={
                "extension": "pgcrypto",
                "installed_by": current_user.username
            }
        )
        
        return {
            "success": True,
            "message": "pgcrypto extension installed successfully"
        }
    else:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to install pgcrypto extension"
        )


@router.post("/pgcrypto/test-encryption")
async def test_pgcrypto_encryption(
    test_value: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """Test pgcrypto encryption/decryption (admin only)"""
    # Check if extension is installed
    if not check_pgcrypto_extension(db):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="pgcrypto extension is not installed. Please install it first."
        )
    
    # Use ENCRYPTION_KEY as test key
    test_key = settings.ENCRYPTION_KEY or "test_key_12345"
    
    try:
        # Encrypt
        encrypted = encrypt_column_value(test_value, test_key, db)
        
        # Decrypt
        decrypted = decrypt_column_value(encrypted, test_key, db)
        
        # Verify
        success = decrypted == test_value
        
        return {
            "success": success,
            "original_value": test_value,
            "encrypted": encrypted.hex() if encrypted else None,  # Convert bytea to hex for display
            "decrypted": decrypted,
            "match": success
        }
    except Exception as e:
        logger.error(f"pgcrypto test failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"pgcrypto test failed: {str(e)}"
        )


