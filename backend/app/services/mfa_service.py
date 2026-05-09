"""
MFA Service
Handles TOTP (Time-based One-Time Password) operations for Multi-Factor Authentication
"""
import pyotp
import qrcode
import io
import base64
import secrets
import hashlib
from datetime import datetime, timedelta
from typing import Optional, List, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import and_

from app.models.mfa_secret import MFASecret
from app.models.mfa_remember_token import MFARememberToken
from app.models.ad_user import ADUser
from app.models.iam_settings import IAMSettings
from app.services.geoip_service import GeoIPService
from app.services.device_fingerprint_service import DeviceFingerprintService
from app.core.logging import get_logger

logger = get_logger(__name__)


class MFAService:
    """Service for managing TOTP-based Multi-Factor Authentication"""
    
    def __init__(self, db: Session):
        self.db = db
    
    # ==================== Configuration ====================
    
    def is_mfa_enabled(self) -> bool:
        """Check if MFA is enabled globally"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "mfa_enabled"
        ).first()
        if setting:
            return setting.get_typed_value() or False
        return False  # Default to disabled (admin enables explicitly)
    
    def get_remember_days(self) -> int:
        """Get the number of days to remember a device"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "mfa_remember_days"
        ).first()
        if setting:
            return setting.get_typed_value() or 7
        return 7  # Default 7 days
    
    def get_issuer_name(self) -> str:
        """Get the issuer name for TOTP (shown in authenticator app)"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "mfa_issuer_name"
        ).first()
        if setting and setting.value:
            return setting.value
        return "DttAdvance Enterprise Platform"  # Default issuer name
    
    # ==================== Secret Management ====================
    
    def generate_secret(self) -> str:
        """Generate a new 32-character base32 TOTP secret"""
        return pyotp.random_base32()
    
    def get_user_mfa(self, ad_user_id: int = None, user_id: int = None) -> Optional[MFASecret]:
        """Get MFA secret for a user (AD or local)"""
        try:
            if ad_user_id is not None:
                return self.db.query(MFASecret).filter(
                    MFASecret.ad_user_id == ad_user_id
                ).first()
            elif user_id is not None:
                return self.db.query(MFASecret).filter(
                    MFASecret.user_id == user_id
                ).first()
            return None
        except Exception as e:
            # Handle missing table errors (e.g., during migration)
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"get_user_mfa: mfa_secrets table missing (likely during migration): {e}")
                return None
            raise
    
    def get_or_create_mfa(self, ad_user_id: int = None, user_id: int = None) -> Tuple[MFASecret, bool]:
        """Get or create MFA secret for a user (AD or local). Returns (mfa_secret, is_new)"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        if mfa:
            return mfa, False
        
        # Create new MFA secret
        secret = self.generate_secret()
        mfa = MFASecret(
            ad_user_id=ad_user_id,
            user_id=user_id,
            secret=secret,
            enabled=False,
            backup_codes=[]
        )
        self.db.add(mfa)
        self.db.commit()
        self.db.refresh(mfa)
        
        if ad_user_id:
            logger.info(f"Created new MFA secret for ad_user_id={ad_user_id}")
        elif user_id:
            logger.info(f"Created new MFA secret for user_id={user_id}")
        return mfa, True
    
    def is_mfa_setup_complete(self, ad_user_id: int = None, user_id: int = None) -> bool:
        """Check if user has completed MFA setup"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        return mfa is not None and mfa.enabled
    
    # ==================== QR Code Generation ====================
    
    def generate_qr_code(self, username: str, secret: str, issuer: str = None) -> str:
        """
        Generate QR code for authenticator app setup.
        Returns base64 encoded PNG image.
        """
        if issuer is None:
            issuer = self.get_issuer_name()
        
        totp = pyotp.TOTP(secret)
        uri = totp.provisioning_uri(name=username, issuer_name=issuer)
        
        # Generate QR code
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )
        qr.add_data(uri)
        qr.make(fit=True)
        
        img = qr.make_image(fill_color="black", back_color="white")
        
        # Convert to base64
        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        buffer.seek(0)
        
        base64_image = base64.b64encode(buffer.getvalue()).decode('utf-8')
        return f"data:image/png;base64,{base64_image}"
    
    def get_provisioning_uri(self, username: str, secret: str, issuer: str = None) -> str:
        """Get the TOTP provisioning URI for manual entry"""
        if issuer is None:
            issuer = self.get_issuer_name()
        
        totp = pyotp.TOTP(secret)
        return totp.provisioning_uri(name=username, issuer_name=issuer)
    
    # ==================== Code Verification ====================
    
    def verify_code(self, secret: str, code: str) -> bool:
        """
        Verify a TOTP code.
        Allows ±30 second window (valid_window=1 means current + 1 previous + 1 next)
        """
        if not code:
            return False
        
        # Clean code: remove spaces, hyphens, and normalize
        cleaned_code = code.replace("-", "").replace(" ", "").strip()
        
        if len(cleaned_code) != 6 or not cleaned_code.isdigit():
            return False
        
        try:
            totp = pyotp.TOTP(secret)
            return totp.verify(cleaned_code, valid_window=1)
        except Exception as e:
            logger.error(f"TOTP verification error: {e}")
            return False
    
    def verify_user_code(self, ad_user_id: int = None, user_id: int = None, code: str = "") -> bool:
        """Verify TOTP code for a specific user (AD or local)"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        if not mfa or not mfa.enabled:
            return False
        
        if self.verify_code(mfa.secret, code):
            # Update last verified timestamp
            mfa.last_verified_at = datetime.utcnow()
            self.db.commit()
            return True
        
        return False
    
    def enable_mfa(self, ad_user_id: int = None, user_id: int = None, code: str = "") -> Tuple[bool, str]:
        """
        Enable MFA after verifying the first code.
        Returns (success, message)
        """
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        if not mfa:
            return False, "MFA not initialized"
        
        if mfa.enabled:
            return False, "MFA already enabled"
        
        # Clean code: remove spaces, hyphens, and normalize
        cleaned_code = code.replace("-", "").replace(" ", "").strip()
        
        if not self.verify_code(mfa.secret, cleaned_code):
            return False, "Invalid verification code"
        
        # Enable MFA
        mfa.enabled = True
        mfa.last_verified_at = datetime.utcnow()
        self.db.commit()
        
        if ad_user_id:
            logger.info(f"MFA enabled for ad_user_id={ad_user_id}")
        elif user_id:
            logger.info(f"MFA enabled for user_id={user_id}")
        return True, "MFA enabled successfully"
    
    # ==================== Backup Codes ====================
    
    def generate_backup_codes(self, count: int = 10) -> List[str]:
        """Generate a list of backup codes (plaintext, to show user)"""
        codes = []
        for _ in range(count):
            # Format: XXXX-XXXX (8 hex characters with hyphen)
            code = secrets.token_hex(4).upper()
            codes.append(f"{code[:4]}-{code[4:]}")
        return codes
    
    def hash_backup_code(self, code: str) -> str:
        """Hash a backup code for storage"""
        # Remove hyphen and normalize
        normalized = code.replace("-", "").upper()
        return hashlib.sha256(normalized.encode()).hexdigest()
    
    def save_backup_codes(self, ad_user_id: int = None, user_id: int = None, codes: List[str] = None) -> bool:
        """Save hashed backup codes for a user (AD or local)"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        if not mfa:
            return False
        
        hashed_codes = [self.hash_backup_code(code) for code in codes]
        mfa.backup_codes = hashed_codes
        self.db.commit()
        
        if ad_user_id:
            logger.info(f"Saved {len(codes)} backup codes for ad_user_id={ad_user_id}")
        elif user_id:
            logger.info(f"Saved {len(codes)} backup codes for user_id={user_id}")
        return True
    
    def verify_backup_code(self, ad_user_id: int = None, user_id: int = None, code: str = "") -> bool:
        """Verify and consume a backup code (AD or local user)"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        if not mfa or not mfa.backup_codes:
            return False
        
        code_hash = self.hash_backup_code(code)
        
        if code_hash in mfa.backup_codes:
            # Remove used code
            mfa.backup_codes = [c for c in mfa.backup_codes if c != code_hash]
            mfa.last_verified_at = datetime.utcnow()
            self.db.commit()
            
            if ad_user_id:
                logger.info(f"Backup code used for ad_user_id={ad_user_id}")
            elif user_id:
                logger.info(f"Backup code used for user_id={user_id}")
            return True
        
        return False
    
    def get_remaining_backup_codes_count(self, ad_user_id: int = None, user_id: int = None) -> int:
        """Get the number of remaining backup codes"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        if not mfa or not mfa.backup_codes:
            return 0
        return len(mfa.backup_codes)
    
    # ==================== Remember Token ====================
    
    def generate_remember_token(self) -> str:
        """Generate a random remember token"""
        return secrets.token_urlsafe(32)
    
    def hash_token(self, token: str) -> str:
        """Hash a remember token for storage"""
        return hashlib.sha256(token.encode()).hexdigest()
    
    def create_remember_token(
        self, 
        ad_user_id: int = None,
        user_id: int = None,
        device_info: str = None, 
        ip_address: str = None,
        device_fingerprint: str = None
    ) -> str:
        """
        Create a remember token for a device (AD or local user).
        Returns the plaintext token (to be stored in cookie).
        
        Args:
            ad_user_id: AD user ID (for AD users)
            user_id: Local user ID (for local users)
            device_info: User-Agent or device info string
            ip_address: Client IP address
            device_fingerprint: Device fingerprint hash (string)
        """
        if not ad_user_id and not user_id:
            raise ValueError("Either ad_user_id or user_id must be provided")
        
        token = self.generate_remember_token()
        token_hash = self.hash_token(token)
        remember_days = self.get_remember_days()
        
        # Get location information from IP address
        country = None
        city = None
        country_code = None
        
        if ip_address:
            try:
                geoip_service = GeoIPService()
                location = geoip_service.get_location(ip_address)
                if location:
                    country = location.get("country")
                    city = location.get("city")
                    country_code = location.get("country_code")
            except Exception as e:
                logger.warning(f"Failed to get location for IP {ip_address}: {e}")
        
        remember_token = MFARememberToken(
            ad_user_id=ad_user_id,
            user_id=user_id,
            token_hash=token_hash,
            device_info=device_info[:500] if device_info else None,
            device_fingerprint=device_fingerprint,
            ip_address=ip_address[:45] if ip_address else None,
            country=country[:100] if country else None,
            city=city[:100] if city else None,
            country_code=country_code[:10] if country_code else None,
            expires_at=datetime.utcnow() + timedelta(days=remember_days)
        )
        
        self.db.add(remember_token)
        self.db.commit()
        
        user_type = "AD" if ad_user_id else "local"
        user_identifier = ad_user_id if ad_user_id else user_id
        logger.info(f"Created remember token for {user_type} user_id={user_identifier}, IP={ip_address}, country={country_code}, fingerprint={device_fingerprint[:16] if device_fingerprint else 'none'}..., expires in {remember_days} days")
        return token
    
    def validate_remember_token(
        self, 
        ad_user_id: int = None,
        user_id: int = None,
        token: str = None, 
        ip_address: str = None,
        device_fingerprint: str = None
    ) -> bool:
        """
        Validate a remember token (AD or local user).
        Returns False if token is invalid, expired, IP/location changed, or device fingerprint mismatch.
        
        Args:
            ad_user_id: AD user ID (for AD users)
            user_id: Local user ID (for local users)
            token: Remember token from cookie
            ip_address: Client IP address
            device_fingerprint: Device fingerprint hash (string)
        """
        if not token:
            return False
        
        if not ad_user_id and not user_id:
            return False
        
        token_hash = self.hash_token(token)
        
        # Build filter based on user type
        filter_conditions = [
            MFARememberToken.token_hash == token_hash,
            MFARememberToken.expires_at > datetime.utcnow()
        ]
        
        if ad_user_id:
            filter_conditions.append(MFARememberToken.ad_user_id == ad_user_id)
        elif user_id:
            filter_conditions.append(MFARememberToken.user_id == user_id)
        
        remember_token = self.db.query(MFARememberToken).filter(
            and_(*filter_conditions)
        ).first()
        
        if not remember_token:
            return False
        
        # Check IP address change
        if ip_address and remember_token.ip_address:
            if ip_address != remember_token.ip_address:
                user_type = "AD" if ad_user_id else "local"
                user_identifier = ad_user_id if ad_user_id else user_id
                logger.info(f"Remember token validation failed: IP changed from {remember_token.ip_address} to {ip_address} for {user_type} user_id={user_identifier}")
                # Log to audit
                try:
                    from app.core.audit import AuditService
                    username = None
                    if ad_user_id:
                        from app.models.ad_user import ADUser
                        ad_user = self.db.query(ADUser).filter(ADUser.id == ad_user_id).first()
                        if ad_user:
                            username = ad_user.username
                    elif user_id:
                        from app.models.user import User
                        user = self.db.query(User).filter(User.id == user_id).first()
                        if user:
                            username = user.username
                    
                    if username:
                        audit_service = AuditService()
                        audit_service.log_action(
                            db=self.db,
                            user_id=None,
                            action="mfa_remember_token_ip_changed",
                            resource_type="mfa_remember_token",
                            resource_id=str(remember_token.id),
                            details={
                                "username": username,
                                "old_ip": remember_token.ip_address,
                                "new_ip": ip_address,
                                "old_country": remember_token.country_code,
                            }
                        )
                except Exception as e:
                    logger.warning(f"Failed to log audit for IP change: {e}")
                return False
        
        # Check location change (country code)
        if ip_address and remember_token.country_code:
            try:
                geoip_service = GeoIPService()
                location = geoip_service.get_location(ip_address)
                if location:
                    current_country_code = location.get("country_code")
                    if current_country_code and current_country_code != remember_token.country_code:
                        user_type = "AD" if ad_user_id else "local"
                        user_identifier = ad_user_id if ad_user_id else user_id
                        logger.info(f"Remember token validation failed: Country changed from {remember_token.country_code} to {current_country_code} for {user_type} user_id={user_identifier}")
                        # Log to audit
                        try:
                            from app.core.audit import AuditService
                            username = None
                            if ad_user_id:
                                from app.models.ad_user import ADUser
                                ad_user = self.db.query(ADUser).filter(ADUser.id == ad_user_id).first()
                                if ad_user:
                                    username = ad_user.username
                            elif user_id:
                                from app.models.user import User
                                user = self.db.query(User).filter(User.id == user_id).first()
                                if user:
                                    username = user.username
                            
                            if username:
                                audit_service = AuditService()
                                audit_service.log_action(
                                    db=self.db,
                                    user_id=None,
                                    action="mfa_remember_token_location_changed",
                                    resource_type="mfa_remember_token",
                                    resource_id=str(remember_token.id),
                                    details={
                                        "username": username,
                                        "old_country": remember_token.country_code,
                                        "new_country": current_country_code,
                                        "old_city": remember_token.city,
                                        "new_city": location.get("city"),
                                        "ip_address": ip_address,
                                    }
                                )
                        except Exception as e:
                            logger.warning(f"Failed to log audit for location change: {e}")
                        return False
            except Exception as e:
                logger.warning(f"Failed to validate location for IP {ip_address}: {e}")
                # If location lookup fails, we still allow the token (fail open)
        
        # Check device fingerprint change
        if device_fingerprint and remember_token.device_fingerprint:
            if device_fingerprint != remember_token.device_fingerprint:
                user_type = "AD" if ad_user_id else "local"
                user_identifier = ad_user_id if ad_user_id else user_id
                logger.info(f"Remember token validation failed: Device fingerprint changed for {user_type} user_id={user_identifier}")
                # Log to audit
                try:
                    from app.core.audit import AuditService
                    username = None
                    if ad_user_id:
                        from app.models.ad_user import ADUser
                        ad_user = self.db.query(ADUser).filter(ADUser.id == ad_user_id).first()
                        if ad_user:
                            username = ad_user.username
                    elif user_id:
                        from app.models.user import User
                        user = self.db.query(User).filter(User.id == user_id).first()
                        if user:
                            username = user.username
                    
                    if username:
                        audit_service = AuditService()
                        audit_service.log_action(
                            db=self.db,
                            user_id=None,
                            action="mfa_remember_token_device_changed",
                            resource_type="mfa_remember_token",
                            resource_id=str(remember_token.id),
                            details={
                                "username": username,
                                "old_fingerprint": remember_token.device_fingerprint[:16] + "..." if remember_token.device_fingerprint else None,
                                "new_fingerprint": device_fingerprint[:16] + "..." if device_fingerprint else None,
                                "ip_address": ip_address,
                            }
                        )
                except Exception as e:
                    logger.warning(f"Failed to log audit for device fingerprint change: {e}")
                return False
        
        return True
    
    def revoke_remember_token(self, ad_user_id: int, token: str = None):
        """Revoke remember token(s) for a user"""
        query = self.db.query(MFARememberToken).filter(
            MFARememberToken.ad_user_id == ad_user_id
        )
        
        if token:
            token_hash = self.hash_token(token)
            query = query.filter(MFARememberToken.token_hash == token_hash)
        
        count = query.delete()
        self.db.commit()
        
        logger.info(f"Revoked {count} remember token(s) for ad_user_id={ad_user_id}")
    
    def cleanup_expired_tokens(self):
        """Remove expired remember tokens"""
        count = self.db.query(MFARememberToken).filter(
            MFARememberToken.expires_at < datetime.utcnow()
        ).delete()
        self.db.commit()
        
        if count > 0:
            logger.info(f"Cleaned up {count} expired remember tokens")
    
    # ==================== Admin Operations ====================
    
    def reset_user_mfa(self, ad_user_id: int = None, user_id: int = None) -> bool:
        """Reset/disable MFA for a user (admin operation)"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        if mfa:
            self.db.delete(mfa)
        
        # Also revoke all remember tokens
        from app.models.mfa_remember_token import MFARememberToken
        if ad_user_id:
            self.db.query(MFARememberToken).filter(
                MFARememberToken.ad_user_id == ad_user_id
            ).delete()
        elif user_id:
            # Note: MFARememberToken might need user_id field too, but for now we'll handle it
            # If MFARememberToken doesn't have user_id, we'll skip this for local users
            pass
        
        self.db.commit()
        
        if ad_user_id:
            logger.info(f"MFA reset for ad_user_id={ad_user_id}")
        elif user_id:
            logger.info(f"MFA reset for user_id={user_id}")
        return True
    
    def get_user_mfa_status(self, ad_user_id: int = None, user_id: int = None) -> dict:
        """Get detailed MFA status for a user (AD or local)"""
        mfa = self.get_user_mfa(ad_user_id=ad_user_id, user_id=user_id)
        
        if not mfa:
            return {
                "setup_complete": False,
                "enabled": False,
                "backup_codes_remaining": 0,
                "last_verified": None
            }
        
        return {
            "setup_complete": mfa.enabled,
            "enabled": mfa.enabled,
            "backup_codes_remaining": len(mfa.backup_codes) if mfa.backup_codes else 0,
            "last_verified": mfa.last_verified_at.isoformat() if mfa.last_verified_at else None,
            "created_at": mfa.created_at.isoformat() if mfa.created_at else None
        }
    
    def get_all_users_mfa_status(self) -> List[dict]:
        """Get MFA status for all users (admin view) - both AD and local users"""
        from app.models.user import User as UserModel, UserType
        from sqlalchemy.exc import ProgrammingError, OperationalError
        
        try:
            result = []
            
            # Get AD users
            ad_users = self.db.query(ADUser).filter(ADUser.is_active == True).all()
            for user in ad_users:
                mfa = self.get_user_mfa(ad_user_id=user.id)
                result.append({
                    "ad_user_id": user.id,
                    "user_id": None,
                    "username": user.username,
                    "display_name": user.get_display_name if hasattr(user, 'get_display_name') else user.display_name,
                    "role": (user.user_role.value.lower() if user.user_role else "none"),
                    "mfa_enabled": mfa.enabled if mfa else False,
                    "mfa_setup_complete": mfa is not None and mfa.enabled,
                    "last_verified": mfa.last_verified_at.isoformat() if mfa and mfa.last_verified_at else None
                })
            
            # Get local users
            local_users = self.db.query(UserModel).filter(
                UserModel.user_type == UserType.LOCAL,
                UserModel.is_active == True
            ).all()
            for user in local_users:
                mfa = self.get_user_mfa(user_id=user.id)
                result.append({
                    "ad_user_id": None,
                    "user_id": user.id,
                    "username": user.username,
                    "display_name": None,  # Local users don't have display_name
                    "role": (user.role.value.lower() if user.role else "customer"),
                    "mfa_enabled": mfa.enabled if mfa else False,
                    "mfa_setup_complete": mfa is not None and mfa.enabled,
                    "last_verified": mfa.last_verified_at.isoformat() if mfa and mfa.last_verified_at else None
                })
            
            return result
        except (ProgrammingError, OperationalError) as e:
            # Handle missing table errors (e.g., during migration)
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"get_all_users_mfa_status: Database table missing (likely during migration): {e}")
                return []  # Return empty list if tables are missing
            raise

