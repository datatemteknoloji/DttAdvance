"""
Kerberos Service
Handles SPNEGO/Kerberos authentication for Single Sign-On (SSO)
"""
import os
import base64
from typing import Optional, Tuple
from sqlalchemy.orm import Session

from app.models.iam_settings import IAMSettings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Try to import gssapi, but don't fail if not available
try:
    import gssapi
    GSSAPI_AVAILABLE = True
except ImportError:
    GSSAPI_AVAILABLE = False
    logger.warning("gssapi not installed, Kerberos SSO will not be available")


class KerberosService:
    """Service for Kerberos/SPNEGO authentication"""
    
    def __init__(self, db: Session):
        self.db = db
        self._context = None
    
    # ==================== Configuration ====================
    
    def is_sso_enabled(self) -> bool:
        """Check if SSO is enabled globally"""
        if not GSSAPI_AVAILABLE:
            return False
        
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "sso_enabled"
        ).first()
        if setting:
            return setting.get_typed_value() or False
        return False  # Default to disabled
    
    def get_kerberos_realm(self) -> Optional[str]:
        """Get the Kerberos realm (e.g., DOMAIN.COM)"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "sso_kerberos_realm"
        ).first()
        return setting.value if setting else None
    
    def get_keytab_path(self) -> str:
        """Get the path to the keytab file"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "sso_keytab_path"
        ).first()
        if setting and setting.value:
            return setting.value
        return "/app/keytabs/http.keytab"  # Default path
    
    def get_service_principal(self) -> Optional[str]:
        """Get the Service Principal Name (SPN)"""
        setting = self.db.query(IAMSettings).filter(
            IAMSettings.key == "sso_spn"
        ).first()
        return setting.value if setting else None
    
    def is_keytab_valid(self) -> Tuple[bool, str]:
        """Check if the keytab file exists and is readable"""
        keytab_path = self.get_keytab_path()
        
        if not os.path.exists(keytab_path):
            return False, f"Keytab file not found: {keytab_path}"
        
        if not os.access(keytab_path, os.R_OK):
            return False, f"Keytab file not readable: {keytab_path}"
        
        return True, "Keytab file is valid"
    
    # ==================== SPNEGO Authentication ====================
    
    def validate_spnego_token(self, token_b64: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Validate a SPNEGO/Negotiate token from the Authorization header.
        
        Args:
            token_b64: Base64 encoded SPNEGO token
            
        Returns:
            Tuple of (success, username, response_token)
            - success: True if authentication succeeded
            - username: The authenticated username (if successful)
            - response_token: Base64 encoded response token for mutual auth (optional)
        """
        if not GSSAPI_AVAILABLE:
            logger.error("gssapi not available, cannot validate SPNEGO token")
            return False, None, None
        
        if not self.is_sso_enabled():
            logger.debug("SSO is disabled")
            return False, None, None
        
        # Check keytab
        keytab_valid, keytab_msg = self.is_keytab_valid()
        if not keytab_valid:
            logger.error(f"Keytab validation failed: {keytab_msg}")
            return False, None, None
        
        try:
            # Set environment variable for keytab
            keytab_path = self.get_keytab_path()
            os.environ['KRB5_KTNAME'] = keytab_path
            
            # Decode the token
            try:
                token = base64.b64decode(token_b64)
            except Exception as e:
                logger.error(f"Failed to decode SPNEGO token: {e}")
                return False, None, None
            
            # Use default credentials from keytab (don't specify SPN, let GSSAPI find it)
            # This allows GSSAPI to match any SPN in the keytab with the incoming token
            creds = gssapi.Credentials(usage='accept')
            
            # Create security context
            ctx = gssapi.SecurityContext(creds=creds, usage='accept')
            
            # Process the token
            output_token = ctx.step(token)
            
            if ctx.complete:
                # Authentication successful
                initiator = str(ctx.initiator_name)
                username = self._extract_username(initiator)
                
                logger.info(f"SPNEGO authentication successful for: {username}")
                
                # Prepare response token if any
                response_token = None
                if output_token:
                    response_token = base64.b64encode(output_token).decode('utf-8')
                
                return True, username, response_token
            else:
                # Authentication incomplete (shouldn't happen with SPNEGO)
                logger.warning("SPNEGO authentication incomplete")
                return False, None, None
                
        except Exception as e:
            # Log detailed error information for debugging
            error_msg = str(e)
            if hasattr(e, 'major') and hasattr(e, 'minor'):
                logger.error(f"SPNEGO authentication failed: Major ({e.major}): {error_msg}, Minor ({e.minor}): {getattr(e, 'minor_string', 'Unknown error')}")
            else:
                logger.error(f"SPNEGO authentication failed: {error_msg}")
            return False, None, None
    
    def _extract_username(self, principal: str) -> str:
        """
        Extract username from Kerberos principal.
        E.g., 'user@DOMAIN.COM' -> 'user'
        """
        if '@' in principal:
            return principal.split('@')[0].lower()
        return principal.lower()
    
    # ==================== SSO Configuration Management ====================
    
    def get_sso_config(self) -> dict:
        """Get all SSO configuration"""
        return {
            "sso_enabled": self.is_sso_enabled(),
            "kerberos_realm": self.get_kerberos_realm(),
            "keytab_path": self.get_keytab_path(),
            "service_principal": self.get_service_principal(),
            "keytab_exists": os.path.exists(self.get_keytab_path()),
            "gssapi_available": GSSAPI_AVAILABLE
        }
    
    def update_sso_config(
        self,
        sso_enabled: Optional[bool] = None,
        kerberos_realm: Optional[str] = None,
        keytab_path: Optional[str] = None,
        service_principal: Optional[str] = None
    ) -> dict:
        """Update SSO configuration"""
        updated = {}
        
        if sso_enabled is not None:
            self._update_setting("sso_enabled", sso_enabled, "boolean", "SSO enabled flag")
            updated["sso_enabled"] = sso_enabled
        
        if kerberos_realm is not None:
            self._update_setting("sso_kerberos_realm", kerberos_realm, "string", "Kerberos realm")
            updated["kerberos_realm"] = kerberos_realm
        
        if keytab_path is not None:
            self._update_setting("sso_keytab_path", keytab_path, "string", "Path to keytab file")
            updated["keytab_path"] = keytab_path
        
        if service_principal is not None:
            self._update_setting("sso_spn", service_principal, "string", "Service Principal Name")
            updated["service_principal"] = service_principal
        
        return updated
    
    def _update_setting(self, key: str, value, value_type: str, description: str):
        """Update or create an IAM setting"""
        setting = self.db.query(IAMSettings).filter(IAMSettings.key == key).first()
        
        if setting:
            setting.set_typed_value(value)
        else:
            setting = IAMSettings(
                key=key,
                value_type=value_type,
                description=description
            )
            setting.set_typed_value(value)
            self.db.add(setting)
        
        self.db.commit()
    
    # ==================== Testing ====================
    
    def test_sso_config(self) -> dict:
        """Test SSO configuration"""
        result = {
            "gssapi_available": GSSAPI_AVAILABLE,
            "sso_enabled": self.is_sso_enabled(),
            "keytab_valid": False,
            "keytab_message": "",
            "realm_configured": False,
            "spn_configured": False,
            "overall_status": "error"
        }
        
        if not GSSAPI_AVAILABLE:
            result["error"] = "gssapi library not installed"
            return result
        
        # Check keytab
        keytab_valid, keytab_msg = self.is_keytab_valid()
        result["keytab_valid"] = keytab_valid
        result["keytab_message"] = keytab_msg
        
        # Check realm
        realm = self.get_kerberos_realm()
        result["realm_configured"] = bool(realm)
        result["realm"] = realm
        
        # Check SPN
        spn = self.get_service_principal()
        result["spn_configured"] = bool(spn)
        result["spn"] = spn
        
        # Overall status
        if keytab_valid and result["realm_configured"]:
            result["overall_status"] = "ok"
        elif keytab_valid:
            result["overall_status"] = "partial"
        
        return result
    
    def save_keytab(self, content: bytes, filename: str = None) -> Tuple[bool, str]:
        """Save uploaded keytab file"""
        keytab_dir = "/app/keytabs"
        
        # Create directory if not exists
        os.makedirs(keytab_dir, exist_ok=True)
        
        # Determine filename
        if filename:
            # Sanitize filename
            filename = os.path.basename(filename)
            if not filename.endswith('.keytab'):
                filename += '.keytab'
        else:
            filename = "http.keytab"
        
        keytab_path = os.path.join(keytab_dir, filename)
        
        try:
            with open(keytab_path, 'wb') as f:
                f.write(content)
            
            # Set appropriate permissions
            os.chmod(keytab_path, 0o600)
            
            # Update the keytab path setting
            self._update_setting("sso_keytab_path", keytab_path, "string", "Path to keytab file")
            
            logger.info(f"Keytab file saved to: {keytab_path}")
            return True, keytab_path
            
        except Exception as e:
            logger.error(f"Failed to save keytab: {e}")
            return False, str(e)

