"""
License Repository
License database operations
"""
from sqlalchemy.orm import Session
from typing import Optional
from app.models.license import License


class LicenseRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_by_id(self, license_id: int) -> Optional[License]:
        """Get license by ID"""
        return self.db.query(License).filter(License.id == license_id).first()
    
    def get_by_license_id_hash(self, license_key_hash: str) -> Optional[License]:
        """Get license by license_id hash"""
        return self.db.query(License).filter(License.license_key_hash == license_key_hash).first()
    
    def get_active_license(self) -> Optional[License]:
        """Get currently active license"""
        from sqlalchemy.exc import ProgrammingError, OperationalError
        from app.core.logging import get_logger
        
        logger = get_logger(__name__)
        
        try:
            return self.db.query(License).filter(License.is_active == True).order_by(License.created_at.desc()).first()
        except (ProgrammingError, OperationalError) as e:
            # Handle missing table errors (e.g., during migration)
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"get_active_license: licenses table missing (likely during migration): {e}")
                return None  # Return None if table is missing
            raise
    
    def create(self, license: License) -> License:
        """Create new license record"""
        self.db.add(license)
        self.db.commit()
        self.db.refresh(license)
        return license
    
    def update(self, license: License) -> License:
        """Update license record"""
        self.db.commit()
        self.db.refresh(license)
        return license
    
    def deactivate_license(self, license_id: int) -> bool:
        """Deactivate license by ID"""
        license = self.get_by_id(license_id)
        if license:
            license.is_active = False
            self.db.commit()
            return True
        return False
    
    def deactivate_all_licenses(self) -> int:
        """Deactivate all licenses (when activating a new one)"""
        count = self.db.query(License).filter(License.is_active == True).update({"is_active": False})
        self.db.commit()
        return count

