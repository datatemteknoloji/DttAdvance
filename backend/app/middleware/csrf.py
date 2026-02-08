"""
CSRF Protection Middleware
Phase 3.1: CSRF Protection - Double Submit Cookie Pattern
"""
import secrets
import hashlib
from fastapi import Request, HTTPException, status
from fastapi.responses import Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp
from typing import Optional
from urllib.parse import urlparse

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# CSRF token cookie name
CSRF_TOKEN_COOKIE_NAME = "X-CSRF-Token"
# CSRF token header name
CSRF_TOKEN_HEADER_NAME = "X-CSRF-Token"
# CSRF token length (bytes)
CSRF_TOKEN_LENGTH = 32


class CSRFProtectionMiddleware(BaseHTTPMiddleware):
    """
    CSRF Protection Middleware using Double Submit Cookie Pattern
    
    How it works:
    1. On GET requests, generate CSRF token and set it as httpOnly cookie
    2. On state-changing requests (POST, PUT, DELETE, PATCH), validate:
       - CSRF token in cookie matches CSRF token in header
       - Origin/Referer header matches allowed origins
    3. SameSite cookie attribute prevents cross-site cookie access
    """
    
    # Safe methods that don't require CSRF protection
    SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
    
    # State-changing methods that require CSRF protection
    UNSAFE_METHODS = {"POST", "PUT", "DELETE", "PATCH"}
    
    def __init__(self, app: ASGIApp):
        super().__init__(app)
        self.app = app
    
    def generate_csrf_token(self) -> str:
        """Generate a random CSRF token"""
        return secrets.token_urlsafe(CSRF_TOKEN_LENGTH)
    
    def hash_token(self, token: str) -> str:
        """Hash token for storage (optional, for additional security)"""
        return hashlib.sha256(token.encode()).hexdigest()
    
    def is_safe_method(self, method: str) -> bool:
        """Check if HTTP method is safe (doesn't change state)"""
        return method.upper() in self.SAFE_METHODS
    
    def is_unsafe_method(self, method: str) -> bool:
        """Check if HTTP method is unsafe (changes state)"""
        return method.upper() in self.UNSAFE_METHODS
    
    def validate_origin(self, request: Request) -> bool:
        """
        Validate Origin/Referer header against allowed origins
        
        Returns:
            True if origin is valid, False otherwise
        """
        import re
        
        origin = request.headers.get("Origin")
        referer = request.headers.get("Referer")
        
        # If no origin or referer, check if it's a same-origin request
        if not origin and not referer:
            # Same-origin requests might not have Origin header
            # Check if request is from same host
            host = request.headers.get("Host")
            if host:
                # Allow same-origin requests
                return True
        
        # Get allowed origins from settings
        allowed_origins = settings.CORS_ORIGINS
        
        # CORS middleware'deki regex pattern'i de kontrol et
        # Pattern: r"(http://[^:]+:3000|https://[^:]+(:443)?)"
        cors_regex_pattern = r"(http://[^:]+:3000|https://[^:]+(:443)?)"
        
        # Parse origin
        if origin:
            try:
                parsed_origin = urlparse(origin)
                origin_host = f"{parsed_origin.scheme}://{parsed_origin.netloc}"
                
                # Check exact match
                if origin_host in allowed_origins:
                    return True
                
                # Check regex pattern (CORS middleware ile aynı)
                if re.match(cors_regex_pattern, origin_host):
                    return True
                
                # Check simple pattern matching (for development)
                for allowed in allowed_origins:
                    if isinstance(allowed, str):
                        # Simple pattern matching (for development)
                        if "*" in allowed or origin_host.startswith(allowed):
                            return True
            except Exception as e:
                logger.warning(f"Error parsing origin: {e}")
                return False
        
        # Check referer as fallback
        if referer:
            try:
                parsed_referer = urlparse(referer)
                referer_host = f"{parsed_referer.scheme}://{parsed_referer.netloc}"
                
                # Check exact match
                if referer_host in allowed_origins:
                    return True
                
                # Check regex pattern (CORS middleware ile aynı)
                if re.match(cors_regex_pattern, referer_host):
                    return True
            except Exception as e:
                logger.warning(f"Error parsing referer: {e}")
                return False
        
        return False
    
    def should_skip_csrf_check(self, request: Request) -> bool:
        """
        Check if CSRF protection should be skipped for this request
        
        Skip for:
        - Safe methods (GET, HEAD, OPTIONS)
        - Health check endpoints
        - WebSocket endpoints
        - Public endpoints (login, SSO login, MFA setup/verify) - CSRF token cookie yok
        - API docs
        """
        path = request.url.path
        
        # Skip for safe methods
        if self.is_safe_method(request.method):
            return True
        
        # Skip for health check
        if path in ["/health", "/"]:
            return True
        
        # Skip for WebSocket endpoints
        if path.startswith("/ws"):
            return True
        
        # Skip for API docs
        if path.startswith("/docs") or path.startswith("/openapi.json"):
            return True
        
        # Skip for public authentication endpoints (CSRF token cookie yok, login olmadan)
        public_endpoints = [
            "/api/v1/auth/login",
            "/api/v1/auth/sso/login",
            "/api/v1/auth/login/mfa",
            "/api/v1/mfa/setup",
            "/api/v1/mfa/setup/verify",
            "/api/v1/mfa/verify",
            "/api/v1/auth/sso/status",
            "/api/v1/auth/me",  # GET request zaten safe method
        ]
        if path in public_endpoints:
            return True
        
        # Skip for internal API endpoints (X-Internal-Token ile korunur)
        if "/internal/" in path:
            return True
        
        return False
    
    async def dispatch(self, request: Request, call_next):
        """Process request and add CSRF protection"""
        
        # Skip CSRF check for certain endpoints
        if self.should_skip_csrf_check(request):
            response = await call_next(request)
            
            # For GET requests, set CSRF token cookie if not present
            if self.is_safe_method(request.method):
                csrf_token_cookie = request.cookies.get(CSRF_TOKEN_COOKIE_NAME)
                if not csrf_token_cookie:
                    # Generate new CSRF token
                    csrf_token = self.generate_csrf_token()
                    
                    # Set CSRF token cookie
                    # Note: secure=False for HTTP compatibility (development and internal networks)
                    # In production with HTTPS, secure=True should be set via reverse proxy
                    response.set_cookie(
                        key=CSRF_TOKEN_COOKIE_NAME,
                        value=csrf_token,
                        httponly=False,  # Must be readable by JavaScript for Double Submit Cookie
                        secure=False,  # Allow HTTP for development and internal networks
                        samesite="strict",  # Prevent cross-site cookie access
                        max_age=3600 * 24,  # 24 hours
                        path="/",
                    )
                    logger.debug(f"CSRF token set for {request.url.path}")
            
            return response
        
        # For unsafe methods, validate CSRF token
        if self.is_unsafe_method(request.method):
            # Get CSRF token from cookie
            csrf_token_cookie = request.cookies.get(CSRF_TOKEN_COOKIE_NAME)
            
            # Get CSRF token from header
            csrf_token_header = request.headers.get(CSRF_TOKEN_HEADER_NAME)
            
            # Validate CSRF token
            if not csrf_token_cookie:
                logger.warning(f"CSRF token cookie missing for {request.method} {request.url.path}")
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "CSRF token cookie missing", "error_code": "CSRF_ERROR"}
                )
            
            if not csrf_token_header:
                logger.warning(f"CSRF token header missing for {request.method} {request.url.path}")
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "CSRF token header missing", "error_code": "CSRF_ERROR"}
                )
            
            # Compare tokens (Double Submit Cookie pattern)
            if csrf_token_cookie != csrf_token_header:
                logger.warning(
                    f"CSRF token mismatch for {request.method} {request.url.path}. "
                    f"Cookie: {csrf_token_cookie[:8]}..., Header: {csrf_token_header[:8]}..."
                )
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "CSRF token mismatch", "error_code": "CSRF_ERROR"}
                )
            
            # Validate Origin/Referer header
            if not self.validate_origin(request):
                logger.warning(
                    f"Invalid origin for {request.method} {request.url.path}. "
                    f"Origin: {request.headers.get('Origin')}, "
                    f"Referer: {request.headers.get('Referer')}"
                )
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Invalid origin", "error_code": "CSRF_ERROR"}
                )
            
            logger.debug(f"CSRF validation passed for {request.method} {request.url.path}")
        
        # Process request
        response = await call_next(request)
        
        # For GET requests, ensure CSRF token cookie is set
        if self.is_safe_method(request.method):
            csrf_token_cookie = request.cookies.get(CSRF_TOKEN_COOKIE_NAME)
            if not csrf_token_cookie:
                # Generate new CSRF token
                csrf_token = self.generate_csrf_token()
                
                # Set CSRF token cookie
                response.set_cookie(
                    key=CSRF_TOKEN_COOKIE_NAME,
                    value=csrf_token,
                    httponly=False,  # Must be readable by JavaScript
                    secure=not settings.DEBUG,  # HTTPS only in production
                    samesite="strict",  # Prevent cross-site cookie access
                    max_age=3600 * 24,  # 24 hours
                    path="/",
                )
        
        return response

