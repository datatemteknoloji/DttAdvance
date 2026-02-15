"""
License Service
License validation, activation, and status checking
"""
from typing import Optional, Dict
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
import json
import hashlib
import base64
import re
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.exceptions import InvalidSignature
from app.models.license import License
from app.models.iam_settings import IAMSettings
from app.repositories.license_repository import LicenseRepository
from app.core.security import encrypt_secret, decrypt_secret, encrypt_json, decrypt_json, get_encryption_key
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Supported license versions
SUPPORTED_LICENSE_VERSIONS = ["1.0"]
GRACE_PERIOD_DAYS = 30


class LicenseService:
    """License Service for license validation, activation, and status checking"""
    
    @staticmethod
    def get_license_public_key() -> Optional[bytes]:
        """Get RSA public key from environment variable"""
        public_key_str = getattr(settings, 'LICENSE_PUBLIC_KEY', None)
        if not public_key_str:
            logger.warning("LICENSE_PUBLIC_KEY not set in environment variables")
            return None
        
        try:
            # Decode base64 if needed
            if public_key_str.startswith('-----BEGIN'):
                # Already PEM format
                return public_key_str.encode()
            else:
                # Base64 encoded, decode first
                public_key_bytes = base64.b64decode(public_key_str)
                return public_key_bytes
        except Exception as e:
            logger.error(f"Failed to decode LICENSE_PUBLIC_KEY: {e}", exc_info=True)
            return None
    
    @staticmethod
    def validate_license_version(license_json: dict) -> None:
        """Check if license version is supported"""
        version = license_json.get("license_version", "1.0")
        if version not in SUPPORTED_LICENSE_VERSIONS:
            raise ValueError(
                f"License version {version} not supported. "
                f"Supported versions: {', '.join(SUPPORTED_LICENSE_VERSIONS)}"
            )
    
    @staticmethod
    def verify_signature(license_json: dict, public_key_bytes: bytes) -> bool:
        """Verify RSA-SHA256 signature of license JSON"""
        try:
            # Extract signature
            signature_data = license_json.get("signature", {})
            signature_value = signature_data.get("value")
            algorithm = signature_data.get("algorithm", "RSA-SHA256")
            
            if not signature_value:
                logger.error("License signature value is missing")
                return False
            
            if algorithm != "RSA-SHA256":
                logger.error(f"Unsupported signature algorithm: {algorithm}")
                return False
            
            # Decode signature
            signature_bytes = base64.b64decode(signature_value)
            
            # Create license JSON without signature for verification
            license_copy = license_json.copy()
            license_copy.pop("signature", None)
            
            # Sort keys for deterministic JSON
            license_json_str = json.dumps(license_copy, sort_keys=True, separators=(',', ':'))
            license_bytes = license_json_str.encode('utf-8')
            
            # Load public key
            public_key = serialization.load_pem_public_key(public_key_bytes)
            
            # Verify signature
            public_key.verify(
                signature_bytes,
                license_bytes,
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.MAX_LENGTH
                ),
                hashes.SHA256()
            )
            
            logger.debug("License signature verified successfully")
            return True
            
        except InvalidSignature:
            logger.error("License signature verification failed: Invalid signature")
            return False
        except Exception as e:
            logger.error(f"License signature verification failed: {e}", exc_info=True)
            return False
    
    @staticmethod
    def validate_license_file(license_json: dict) -> Dict:
        """Validate license file structure, version, signature, and expiration"""
        # Check version
        LicenseService.validate_license_version(license_json)
        
        # Get public key
        public_key_bytes = LicenseService.get_license_public_key()
        if not public_key_bytes:
            raise ValueError("LICENSE_PUBLIC_KEY not configured")
        
        # Verify signature
        if not LicenseService.verify_signature(license_json, public_key_bytes):
            raise ValueError("License signature verification failed")
        
        # Validate required fields
        required_fields = [
            "license_id", "license_type", "subscription_period",
            "customer", "validity", "signature"
        ]
        for field in required_fields:
            if field not in license_json:
                raise ValueError(f"Missing required field: {field}")
        
        # Validate license ID format (security: prevent invalid IDs)
        license_id = license_json.get("license_id", "")
        if not license_id or len(license_id) < 5:
            raise ValueError("Invalid license ID format: License ID must be at least 5 characters")
        
        # Validate customer
        customer = license_json.get("customer", {})
        if "name" not in customer:
            raise ValueError("Missing customer.name field")
        
        if not customer.get("name") or len(customer.get("name", "").strip()) < 2:
            raise ValueError("Invalid customer name: Customer name must be at least 2 characters")
        
        # Validate validity
        validity = license_json.get("validity", {})
        required_validity_fields = ["issued_at", "starts_at", "expires_at"]
        for field in required_validity_fields:
            if field not in validity:
                raise ValueError(f"Missing validity.{field} field")
        
        # Parse dates (support both Z and +00:00 formats)
        def parse_iso_date(date_str: str) -> datetime:
            """Parse ISO 8601 date string, handling both Z and +00:00 formats"""
            # Remove trailing Z if present and replace with +00:00
            if date_str.endswith('Z'):
                date_str = date_str[:-1] + '+00:00'
            # Check for duplicate timezone (e.g., +00:00+00:00)
            # Match timezone pattern at the end: +HH:MM or -HH:MM
            timezone_pattern = r'([+-]\d{2}:\d{2})$'
            matches = list(re.finditer(timezone_pattern, date_str))
            if len(matches) > 1:
                # Multiple timezones found, keep only the first one (remove duplicates)
                # Remove all but the first timezone
                first_tz_end = matches[0].end()
                date_str = date_str[:first_tz_end]
            return datetime.fromisoformat(date_str)
        
        try:
            issued_at = parse_iso_date(validity["issued_at"])
            starts_at = parse_iso_date(validity["starts_at"])
            expires_at = parse_iso_date(validity["expires_at"])
        except Exception as e:
            raise ValueError(f"Invalid date format: {e}")
        
        # Check expiration
        now = datetime.now(timezone.utc)
        if expires_at < now:
            raise ValueError("License has expired")
        
        if starts_at > now:
            raise ValueError("License has not started yet")
        
        return {
            "valid": True,
            "license_id": license_json["license_id"],
            "license_type": license_json["license_type"],
            "customer_name": customer["name"],
            "expires_at": expires_at.isoformat(),
            "starts_at": starts_at.isoformat(),
            "issued_at": issued_at.isoformat()
        }
    
    @staticmethod
    def get_installation_date(db: Session) -> Optional[datetime]:
        """Get first installation date (create if not exists - migration-safe)"""
        from sqlalchemy.exc import ProgrammingError, OperationalError, InvalidRequestError
        
        try:
            setting = db.query(IAMSettings).filter(
                IAMSettings.key == "installation_date"
            ).first()
            
            if not setting:
                # First time or migration sonrası - set installation date
                installation_date = datetime.now(timezone.utc)
                setting = IAMSettings(
                    key="installation_date",
                    value=installation_date.isoformat(),
                    value_type="datetime"
                )
                db.add(setting)
                db.commit()
                logger.info(f"Set installation date: {installation_date.isoformat()}")
                return installation_date
            
            try:
                return datetime.fromisoformat(setting.value)
            except Exception as e:
                logger.error(f"Failed to parse installation_date: {e}", exc_info=True)
                # Reset if corrupted
                installation_date = datetime.now(timezone.utc)
                setting.value = installation_date.isoformat()
                db.commit()
                return installation_date
        except (ProgrammingError, OperationalError) as e:
            # Handle missing table errors (e.g., during migration)
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"get_installation_date: iam_settings table missing (likely during migration): {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                return None  # Return None if table is missing
            # Check for transaction abort
            error_str_full = str(e).lower()
            if "infailedsqltransaction" in error_str_full or "current transaction is aborted" in error_str_full:
                logger.warning(f"get_installation_date: Transaction abort detected. Rolling back: {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                return None  # Return None on transaction abort
            raise
        except (InvalidRequestError, Exception) as e:
            # Check for transaction abort
            error_str = str(e).lower()
            if "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                logger.warning(f"get_installation_date: Transaction abort detected. Rolling back: {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                return None  # Return None on transaction abort
            raise
    
    @staticmethod
    def ensure_installation_date(db: Session) -> datetime:
        """Ensure installation_date exists (migration-safe)"""
        return LicenseService.get_installation_date(db)
    
    @staticmethod
    def get_grace_period_end(db: Session) -> Optional[datetime]:
        """Get grace period end (calculate and save if not exists)"""
        from sqlalchemy.exc import ProgrammingError, OperationalError, InvalidRequestError
        
        try:
            setting = db.query(IAMSettings).filter(
                IAMSettings.key == "grace_period_end"
            ).first()
            
            if setting:
                try:
                    return datetime.fromisoformat(setting.value)
                except Exception as e:
                    logger.error(f"Failed to parse grace_period_end: {e}", exc_info=True)
                    # Recalculate if corrupted
                    setting = None
            
            # Calculate from installation_date and save
            installation_date = LicenseService.get_installation_date(db)
            if installation_date:
                grace_period_end = installation_date + timedelta(days=GRACE_PERIOD_DAYS)
                if not setting:
                    setting = IAMSettings(
                        key="grace_period_end",
                        value=grace_period_end.isoformat(),
                        value_type="datetime"
                    )
                    db.add(setting)
                else:
                    setting.value = grace_period_end.isoformat()
                db.commit()
                logger.info(f"Set grace period end: {grace_period_end.isoformat()}")
                return grace_period_end
            
            return None
        except (ProgrammingError, OperationalError) as e:
            # Handle missing table errors (e.g., during migration)
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"get_grace_period_end: iam_settings table missing (likely during migration): {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                return None  # Return None if table is missing
            # Check for transaction abort
            error_str_full = str(e).lower()
            if "infailedsqltransaction" in error_str_full or "current transaction is aborted" in error_str_full:
                logger.warning(f"get_grace_period_end: Transaction abort detected. Rolling back: {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                return None  # Return None on transaction abort
            raise
        except (InvalidRequestError, Exception) as e:
            # Check for transaction abort
            error_str = str(e).lower()
            if "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                logger.warning(f"get_grace_period_end: Transaction abort detected. Rolling back: {e}")
                try:
                    db.rollback()
                except Exception:
                    pass
                return None  # Return None on transaction abort
            raise
    
    @staticmethod
    def get_grace_period_status(db: Session) -> Dict:
        """Get grace period status"""
        grace_period_end = LicenseService.get_grace_period_end(db)
        if not grace_period_end:
            return {
                "status": "unknown",
                "days_remaining": None
            }
        
        now = datetime.now(timezone.utc)
        days_remaining = (grace_period_end - now).days
        
        if days_remaining <= 0:
            return {
                "status": "expired",
                "days_remaining": 0
            }
        
        return {
            "status": "active",
            "days_remaining": days_remaining,
            "grace_period_end": grace_period_end.isoformat()
        }
    
    @staticmethod
    def check_license_status(db: Session) -> Dict:
        """Get current license status"""
        from sqlalchemy.exc import ProgrammingError, OperationalError, InvalidRequestError
        
        try:
            license_repo = LicenseRepository(db)
            active_license = license_repo.get_active_license()
            
            if not active_license:
                # No license, check grace period
                grace_status = LicenseService.get_grace_period_status(db)
                return {
                    "status": "grace_period" if grace_status["status"] == "active" else "locked",
                    "grace_period_days": grace_status.get("days_remaining"),
                    "grace_period_end": grace_status.get("grace_period_end"),
                    "license": None
                }
            
            # Check expiration
            now = datetime.now(timezone.utc)
            if active_license.expires_at < now:
                # License expired, system is locked (no grace period after expiration)
                return {
                    "status": "locked",
                    "expires_at": active_license.expires_at.isoformat(),
                    "days_remaining": 0,
                    "license": {
                        "license_type": active_license.license_type,
                        "subscription_period": active_license.subscription_period
                    }
                }
            
            days_until_expiry = (active_license.expires_at - now).days
            return {
                "status": "active",
                "expires_at": active_license.expires_at.isoformat(),
                "days_until_expiry": days_until_expiry,
                "license": {
                    "license_type": active_license.license_type,
                    "subscription_period": active_license.subscription_period
                }
            }
        except (ProgrammingError, OperationalError) as e:
            # Handle all database errors - always fail-open to prevent blocking legitimate requests
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"check_license_status: Database table missing (likely during migration): {e}")
            elif "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                logger.warning(f"check_license_status: Transaction abort detected. Rolling back and returning grace_period: {e}")
            else:
                # Other database errors - fail-open to prevent blocking legitimate requests
                logger.warning(f"check_license_status: Database error detected ({e}). Returning grace_period status (fail-open).")
            try:
                db.rollback()
            except Exception:
                pass
            # Always return grace_period status on database errors (fail-open)
            return {
                "status": "grace_period",
                "grace_period_days": GRACE_PERIOD_DAYS,
                "grace_period_end": None,
                "license": None
            }
        except (InvalidRequestError, Exception) as e:
            # Handle all other errors - always fail-open to prevent blocking legitimate requests
            error_str = str(e).lower()
            if "infailedsqltransaction" in error_str or "current transaction is aborted" in error_str:
                logger.warning(f"check_license_status: Transaction abort detected. Rolling back and returning grace_period: {e}")
            elif any(keyword in error_str for keyword in ["undefinedtable", "does not exist", "relation", "no such table"]):
                logger.warning(f"check_license_status: Missing table detected ({e}). Returning grace_period status (fail-open).")
            else:
                # Other errors - fail-open to prevent blocking legitimate requests
                logger.warning(f"check_license_status: Unexpected error ({e}). Returning grace_period status (fail-open).")
            try:
                db.rollback()
            except Exception:
                pass
            # Always return grace_period status on errors (fail-open)
            return {
                "status": "grace_period",
                "grace_period_days": GRACE_PERIOD_DAYS,
                "grace_period_end": None,
                "license": None
            }
    
    @staticmethod
    def is_license_valid(db: Session) -> bool:
        """Check if system should be operational (active or grace_period)"""
        status = LicenseService.check_license_status(db)
        return status["status"] in ["active", "grace_period"]
    
    @staticmethod
    def activate_license(db: Session, license_json: dict) -> License:
        """Activate license (save encrypted to DB)"""
        # Validate first
        validation_result = LicenseService.validate_license_file(license_json)
        
        # Calculate license_id hash
        license_id = license_json["license_id"]
        license_key_hash = hashlib.sha256(license_id.encode()).hexdigest()
        
        # Encrypt license data (needed for both new and existing licenses)
        license_data_encrypted = encrypt_json(license_json)
        customer_name_encrypted = encrypt_secret(license_json["customer"]["name"])
        
        # Parse dates (needed for both new and existing licenses)
        # Use the same parse_iso_date function defined in validate_license_file
        def parse_iso_date(date_str: str) -> datetime:
            """Parse ISO 8601 date string, handling both Z and +00:00 formats"""
            # Remove trailing Z if present and replace with +00:00
            if date_str.endswith('Z'):
                date_str = date_str[:-1] + '+00:00'
            # Check for duplicate timezone (e.g., +00:00+00:00)
            # Match timezone pattern at the end: +HH:MM or -HH:MM
            timezone_pattern = r'([+-]\d{2}:\d{2})$'
            matches = list(re.finditer(timezone_pattern, date_str))
            if len(matches) > 1:
                # Multiple timezones found, keep only the first one (remove duplicates)
                # Remove all but the first timezone
                first_tz_end = matches[0].end()
                date_str = date_str[:first_tz_end]
            return datetime.fromisoformat(date_str)
        
        validity = license_json["validity"]
        issued_at = parse_iso_date(validity["issued_at"])
        starts_at = parse_iso_date(validity["starts_at"])
        expires_at = parse_iso_date(validity["expires_at"])
        grace_period_days = validity.get("grace_period_days", 30)  # Default 30 days
        
        # Check if license already exists
        license_repo = LicenseRepository(db)
        existing_license = license_repo.get_by_license_id_hash(license_key_hash)
        if existing_license:
            # Update existing license with new data
            existing_license.license_data = license_data_encrypted
            existing_license.customer_name = customer_name_encrypted
            existing_license.license_type = license_json["license_type"]
            existing_license.subscription_period = license_json["subscription_period"]
            existing_license.issued_at = issued_at
            existing_license.starts_at = starts_at
            existing_license.expires_at = expires_at
            existing_license.grace_period_days = grace_period_days
            existing_license.is_active = True
            existing_license.activated_at = datetime.now(timezone.utc)
            existing_license.last_validated_at = datetime.now(timezone.utc)
            license_repo.update(existing_license)
            logger.info(f"Updated and reactivated existing license: {license_id}")
            return existing_license
        
        # Deactivate all other licenses
        license_repo.deactivate_all_licenses()
        
        # Create license record
        license = License(
            license_key_hash=license_key_hash,
            license_data=license_data_encrypted,
            customer_name=customer_name_encrypted,
            license_type=license_json["license_type"],
            subscription_period=license_json["subscription_period"],
            issued_at=issued_at,
            starts_at=starts_at,
            expires_at=expires_at,
            grace_period_days=grace_period_days,
            is_active=True,
            activated_at=datetime.now(timezone.utc),
            last_validated_at=datetime.now(timezone.utc)
        )
        
        license_repo.create(license)
        logger.info(f"Activated license: {license_id}")
        return license
    
    @staticmethod
    def get_license_info(db: Session) -> Optional[Dict]:
        """Get decrypted license information"""
        license_repo = LicenseRepository(db)
        active_license = license_repo.get_active_license()
        
        if not active_license:
            return None
        
        try:
            # Decrypt license data
            license_data = decrypt_json(active_license.license_data)
            customer_name = decrypt_secret(active_license.customer_name)
            
            return {
                "license_id": license_data.get("license_id"),
                "license_type": active_license.license_type,
                "subscription_period": active_license.subscription_period,
                "customer_name": customer_name,
                "issued_at": active_license.issued_at.isoformat(),
                "starts_at": active_license.starts_at.isoformat(),
                "expires_at": active_license.expires_at.isoformat(),
                "grace_period_days": active_license.grace_period_days,
                "license_version": license_data.get("license_version"),
                "is_active": active_license.is_active,
                "activated_at": active_license.activated_at.isoformat() if active_license.activated_at else None,
                "last_validated_at": active_license.last_validated_at.isoformat() if active_license.last_validated_at else None
            }
        except Exception as e:
            logger.error(f"Failed to decrypt license info: {e}", exc_info=True)
            return None

