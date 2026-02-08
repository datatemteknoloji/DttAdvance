"""
GeoIP Service
Handles IP geolocation lookups for security purposes
"""
import httpx
from typing import Optional, Dict
from app.core.logging import get_logger

logger = get_logger(__name__)


class GeoIPService:
    """Service for IP geolocation lookups"""
    
    def __init__(self):
        # Using ip-api.com (free tier: 45 requests/minute, no API key needed)
        # Alternative: ipapi.co (requires API key for production)
        self.base_url = "http://ip-api.com/json"
        self.timeout = 5.0  # 5 seconds timeout
    
    def get_location(self, ip_address: str) -> Optional[Dict[str, str]]:
        """
        Get location information for an IP address.
        Returns dict with country, city, country_code, or None if lookup fails.
        
        Args:
            ip_address: IP address to lookup
            
        Returns:
            Dict with keys: country, city, country_code, or None if failed
        """
        if not ip_address:
            return None
        
        try:
            # Skip lookup for localhost/private IPs
            if self._is_private_ip(ip_address):
                logger.debug(f"Skipping GeoIP lookup for private IP: {ip_address}")
                return {
                    "country": "Local",
                    "city": "Local",
                    "country_code": "LOCAL"
                }
            
            # Make request to ip-api.com
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(f"{self.base_url}/{ip_address}")
                response.raise_for_status()
                data = response.json()
            
            # Check if request was successful
            if data.get("status") == "success":
                return {
                    "country": data.get("country", ""),
                    "city": data.get("city", ""),
                    "country_code": data.get("countryCode", "")
                }
            else:
                logger.warning(f"GeoIP lookup failed for {ip_address}: {data.get('message', 'Unknown error')}")
                return None
                
        except httpx.TimeoutException:
            logger.warning(f"GeoIP lookup timeout for {ip_address}")
            return None
        except httpx.HTTPError as e:
            logger.error(f"GeoIP lookup HTTP error for {ip_address}: {e}")
            return None
        except Exception as e:
            logger.error(f"GeoIP lookup error for {ip_address}: {e}")
            return None
    
    def _is_private_ip(self, ip_address: str) -> bool:
        """Check if IP address is private/localhost"""
        if not ip_address:
            return True
        
        # Localhost
        if ip_address in ("127.0.0.1", "::1", "localhost"):
            return True
        
        # Private IP ranges
        parts = ip_address.split(".")
        if len(parts) == 4:
            try:
                first = int(parts[0])
                second = int(parts[1])
                
                # 10.0.0.0/8
                if first == 10:
                    return True
                # 172.16.0.0/12
                if first == 172 and 16 <= second <= 31:
                    return True
                # 192.168.0.0/16
                if first == 192 and second == 168:
                    return True
                # 169.254.0.0/16 (link-local)
                if first == 169 and second == 254:
                    return True
            except ValueError:
                pass
        
        return False


