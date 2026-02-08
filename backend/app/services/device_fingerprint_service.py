"""
Device Fingerprinting Service
Generates and validates device fingerprints for security purposes
"""
import hashlib
import json
from typing import Optional, Dict
from app.core.logging import get_logger

logger = get_logger(__name__)


class DeviceFingerprintService:
    """Service for device fingerprinting operations"""
    
    def generate_fingerprint_hash(self, fingerprint_data: Dict) -> str:
        """
        Generate a hash from device fingerprint data.
        
        Args:
            fingerprint_data: Dictionary containing device characteristics
                Expected keys: user_agent, screen_resolution, timezone, 
                language, platform, canvas_hash, webgl_hash (optional)
        
        Returns:
            SHA-256 hash of the fingerprint data
        """
        # Normalize and sort the data for consistent hashing
        normalized_data = {
            "user_agent": fingerprint_data.get("user_agent", "").lower().strip(),
            "screen_resolution": fingerprint_data.get("screen_resolution", ""),
            "timezone": fingerprint_data.get("timezone", ""),
            "language": fingerprint_data.get("language", "").lower(),
            "platform": fingerprint_data.get("platform", "").lower(),
        }
        
        # Optional advanced fingerprints (if available)
        if fingerprint_data.get("canvas_hash"):
            normalized_data["canvas_hash"] = fingerprint_data.get("canvas_hash")
        if fingerprint_data.get("webgl_hash"):
            normalized_data["webgl_hash"] = fingerprint_data.get("webgl_hash")
        
        # Sort keys for consistent hashing
        sorted_data = json.dumps(normalized_data, sort_keys=True, separators=(',', ':'))
        
        # Generate SHA-256 hash
        fingerprint_hash = hashlib.sha256(sorted_data.encode()).hexdigest()
        
        logger.debug(f"Generated fingerprint hash: {fingerprint_hash[:16]}...")
        return fingerprint_hash
    
    def validate_fingerprint(self, stored_hash: str, current_fingerprint: Dict) -> bool:
        """
        Validate current device fingerprint against stored hash.
        
        Args:
            stored_hash: Previously stored fingerprint hash
            current_fingerprint: Current device fingerprint data
        
        Returns:
            True if fingerprints match, False otherwise
        """
        if not stored_hash or not current_fingerprint:
            return False
        
        current_hash = self.generate_fingerprint_hash(current_fingerprint)
        return current_hash == stored_hash
    
    def extract_fingerprint_from_device_info(self, device_info: str) -> Optional[Dict]:
        """
        Extract basic fingerprint data from device_info string (User-Agent).
        This is a fallback method when full fingerprint is not available.
        
        Args:
            device_info: User-Agent string or similar device info
        
        Returns:
            Basic fingerprint dictionary or None
        """
        if not device_info:
            return None
        
        # Basic fingerprint from User-Agent only
        return {
            "user_agent": device_info,
            "screen_resolution": "unknown",
            "timezone": "unknown",
            "language": "unknown",
            "platform": "unknown",
        }

