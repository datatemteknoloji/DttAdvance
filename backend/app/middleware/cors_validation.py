"""
Phase 3.5: CORS Hardening - Origin Validation Middleware
Whitelist-based CORS with subdomain validation
"""
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp
from typing import Callable, List, Set
from urllib.parse import urlparse
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class CORSValidationMiddleware(BaseHTTPMiddleware):
    """
    CORS Origin Validation Middleware
    Validates origin against whitelist and checks subdomain patterns
    """
    
    def __init__(self, app: ASGIApp):
        super().__init__(app)
        # Build allowed origins set from config
        self.allowed_origins: Set[str] = self._build_allowed_origins()
        # Build allowed domain patterns for subdomain validation
        self.allowed_domains: Set[str] = self._build_allowed_domains()
        logger.info(f"CORS Validation: {len(self.allowed_origins)} explicit origins, {len(self.allowed_domains)} domain patterns")
    
    def _build_allowed_origins(self) -> Set[str]:
        """Build explicit whitelist of allowed origins"""
        origins = set()
        
        # Add origins from config
        for origin in settings.CORS_ORIGINS:
            origins.add(origin.rstrip('/'))
        
        # Add common development origins
        origins.update([
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://frontend:3000",
        ])
        
        # Add HTTPS versions if HTTP exists
        https_origins = set()
        for origin in origins:
            if origin.startswith("http://"):
                https_origin = origin.replace("http://", "https://")
                # Remove port if it's 443 (default HTTPS port)
                if ":443" in https_origin:
                    https_origin = https_origin.replace(":443", "")
                https_origins.add(https_origin)
        origins.update(https_origins)
        
        return origins
    
    def _build_allowed_domains(self) -> Set[str]:
        """Build allowed domain patterns for subdomain validation"""
        domains = set()
        
        # Extract base domains from origins
        for origin in self.allowed_origins:
            try:
                parsed = urlparse(origin)
                hostname = parsed.hostname
                if hostname:
                    # Extract base domain (e.g., datatem.local from datacop.datatem.local)
                    parts = hostname.split('.')
                    if len(parts) >= 2:
                        # Get last 2 parts (domain.tld)
                        base_domain = '.'.join(parts[-2:])
                        domains.add(base_domain)
            except Exception as e:
                logger.warning(f"Failed to parse origin {origin}: {e}")
        
        return domains
    
    def _is_allowed_origin(self, origin: str) -> bool:
        """
        Check if origin is allowed (explicit whitelist or subdomain pattern)
        
        Args:
            origin: Origin header value
            
        Returns:
            True if origin is allowed, False otherwise
        """
        if not origin:
            return False
        
        origin = origin.rstrip('/')
        
        # Check explicit whitelist first
        if origin in self.allowed_origins:
            return True
        
        # Check subdomain pattern (e.g., *.datatem.local)
        try:
            parsed = urlparse(origin)
            hostname = parsed.hostname
            protocol = parsed.scheme
            
            if hostname:
                # Check if hostname matches any allowed domain pattern
                for allowed_domain in self.allowed_domains:
                    # Exact match
                    if hostname == allowed_domain:
                        # Check if base domain exists in whitelist with same protocol
                        for allowed_origin in self.allowed_origins:
                            allowed_parsed = urlparse(allowed_origin)
                            if allowed_parsed.hostname == allowed_domain and allowed_parsed.scheme == protocol:
                                return True
                    # Subdomain match (e.g., datacop.datatem.local or test.datatem.local matches datatem.local)
                    elif hostname.endswith('.' + allowed_domain):
                        # Check if base domain exists in whitelist with same protocol
                        for allowed_origin in self.allowed_origins:
                            allowed_parsed = urlparse(allowed_origin)
                            # Check if base domain matches and protocol matches
                            if allowed_parsed.hostname == allowed_domain and allowed_parsed.scheme == protocol:
                                logger.info(f"Subdomain validation: {origin} allowed (base domain: {allowed_domain}, protocol: {protocol})")
                                return True
        except Exception as e:
            logger.warning(f"Failed to validate origin {origin}: {e}")
            return False
        
        return False
    
    async def dispatch(self, request: Request, call_next: Callable):
        """Validate CORS origin before processing request"""
        
        # Skip validation for same-origin requests (no Origin header)
        origin = request.headers.get("Origin")
        if not origin:
            # Same-origin request, allow
            return await call_next(request)
        
        # Skip validation for WebSocket (handled by WebSocketCORSMiddleware)
        if request.url.path.startswith("/ws"):
            return await call_next(request)
        
        # Validate origin
        is_allowed = self._is_allowed_origin(origin)
        
        if not is_allowed:
            logger.warning(f"CORS validation failed: Origin '{origin}' not in whitelist")
            # For preflight requests, return 403
            if request.method == "OPTIONS":
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Origin not allowed"}
                )
            # For actual requests, process request but DO NOT add CORS headers
            # This will cause browser to block the response (CORS error)
            logger.warning(f"CORS violation: Origin '{origin}' not allowed - processing without CORS headers")
            response = await call_next(request)
            # Explicitly remove any CORS headers that might have been added
            # Note: MutableHeaders doesn't have pop(), use del instead
            if "Access-Control-Allow-Origin" in response.headers:
                del response.headers["Access-Control-Allow-Origin"]
            if "Access-Control-Allow-Credentials" in response.headers:
                del response.headers["Access-Control-Allow-Credentials"]
            if "Access-Control-Expose-Headers" in response.headers:
                del response.headers["Access-Control-Expose-Headers"]
            return response
        
        # Origin is allowed (explicit or subdomain)
        # If it's a subdomain (not in explicit whitelist), handle CORS headers ourselves
        # because CORS middleware doesn't support subdomain validation
        if origin not in self.allowed_origins:
            # Subdomain validation passed, handle CORS headers manually
            if request.method == "OPTIONS":
                # Preflight request - return CORS headers directly
                from fastapi.responses import Response
                response = Response(status_code=200)
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Access-Control-Allow-Credentials"] = "true"
                response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS, PATCH"
                response.headers["Access-Control-Allow-Headers"] = "*"
                response.headers["Access-Control-Expose-Headers"] = "Content-Disposition, Content-Type, WWW-Authenticate, *"
                response.headers["Access-Control-Max-Age"] = "3600"
                response.headers["Vary"] = "Origin"
                return response
            else:
                # Actual request - add CORS headers to response
                request.state.allowed_origin = origin
                response = await call_next(request)
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Access-Control-Allow-Credentials"] = "true"
                response.headers["Access-Control-Expose-Headers"] = "Content-Disposition, Content-Type, WWW-Authenticate, *"
                return response
        else:
            # Explicit whitelist origin, let CORS middleware handle it
            return await call_next(request)

