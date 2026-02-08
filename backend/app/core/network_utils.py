"""
Network Utilities
Auto-detection of hostname, IP address, and domain from various sources.
"""
import os
import socket
import ipaddress
from typing import Optional
from app.core.logging import get_logger

logger = get_logger(__name__)


def get_app_hostname() -> str:
    """
    Get application hostname with auto-detection.
    Priority: Environment variable → Request headers → System hostname → Fallback
    
    Note: Request headers are not available in this context, so we use:
    Environment variable → System hostname → Fallback
    
    Returns:
        str: Hostname
    """
    # 1. Environment variable (highest priority)
    hostname = os.getenv("APP_HOSTNAME")
    if hostname:
        logger.debug(f"Hostname from environment variable: {hostname}")
        return hostname
    
    # 2. System hostname
    try:
        hostname = socket.gethostname()
        if hostname and hostname != "localhost":
            logger.debug(f"Hostname from system: {hostname}")
            return hostname
    except Exception as e:
        logger.warning(f"Failed to get system hostname: {e}")
    
    # 3. Fallback
    logger.debug("Using fallback hostname: localhost")
    return "localhost"


def get_app_ip() -> str:
    """
    Get application IP address with auto-detection.
    Priority: Environment variable → Network interface scan → DNS lookup → Fallback
    
    Returns:
        str: IP address
    """
    # 1. Environment variable (highest priority)
    ip = os.getenv("APP_IP")
    if ip:
        logger.debug(f"IP from environment variable: {ip}")
        return ip
    
    # 2. Network interface scan (find first private IP)
    try:
        hostname = get_app_hostname()
        if hostname and hostname != "localhost":
            # Try DNS lookup first
            try:
                resolved_ip = socket.gethostbyname(hostname)
                if _is_private_ip(resolved_ip):
                    logger.debug(f"IP from DNS lookup: {resolved_ip}")
                    return resolved_ip
            except socket.gaierror:
                pass
        
        # Scan network interfaces (optional, requires netifaces package)
        try:
            import netifaces
            for interface in netifaces.interfaces():
                addrs = netifaces.ifaddresses(interface)
                if netifaces.AF_INET in addrs:
                    for addr_info in addrs[netifaces.AF_INET]:
                        ip = addr_info.get('addr')
                        if ip and _is_private_ip(ip) and not ip.startswith('127.'):
                            logger.debug(f"IP from network interface {interface}: {ip}")
                            return ip
        except ImportError:
            logger.debug("netifaces not available, skipping network interface scan")
    except Exception as e:
        logger.warning(f"Failed to scan network interfaces: {e}")
    
    # 3. Fallback
    logger.debug("Using fallback IP: 127.0.0.1")
    return "127.0.0.1"


def get_app_domain() -> Optional[str]:
    """
    Get application domain with auto-detection.
    Priority: Environment variable → Derived from hostname → None
    
    Returns:
        Optional[str]: Domain name or None
    """
    # 1. Environment variable (highest priority)
    domain = os.getenv("APP_DOMAIN")
    if domain:
        logger.debug(f"Domain from environment variable: {domain}")
        return domain
    
    # 2. Derive from hostname
    hostname = get_app_hostname()
    if hostname and '.' in hostname and hostname != "localhost":
        # Extract domain from FQDN (e.g., datacop.datatem.local -> datatem.local)
        parts = hostname.split('.')
        if len(parts) >= 2:
            domain = '.'.join(parts[1:])
            logger.debug(f"Domain derived from hostname: {domain}")
            return domain
    
    # 3. No domain
    logger.debug("No domain detected")
    return None


def _is_private_ip(ip: str) -> bool:
    """
    Check if IP address is private/localhost.
    
    Args:
        ip: IP address string
    
    Returns:
        bool: True if IP is private/localhost
    """
    try:
        ip_obj = ipaddress.ip_address(ip)
        return ip_obj.is_private or ip_obj.is_loopback
    except ValueError:
        return False


def normalize_app_name_for_path(app_name: str) -> str:
    """
    Normalize application name for use in file paths.
    Converts to lowercase, replaces spaces/special chars with hyphens.
    
    Args:
        app_name: Application name
    
    Returns:
        str: Normalized name (e.g., "DataCop Enterprise Platform" -> "datacop-enterprise-platform")
    """
    import re
    normalized = app_name.lower()
    normalized = re.sub(r'[^a-z0-9]+', '-', normalized)  # Replace special chars with hyphens
    normalized = re.sub(r'-+', '-', normalized)  # Replace multiple hyphens with single
    normalized = normalized.strip('-')  # Remove leading/trailing hyphens
    return normalized or 'datacop'  # Fallback

