"""
Rate Limiting Middleware
Global rate limiting for API endpoints (Redis-based)
"""
from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp
from typing import Callable
import redis
import hashlib
from app.core.security import decode_access_token
from app.core.config import settings
from app.core.redis_client import redis_connection_kwargs
from app.core.logging import get_logger

logger = get_logger(__name__)

# Redis connection pool
_redis_client = None


def get_redis_client():
    """Get Redis client (singleton)"""
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = redis.Redis(
                **redis_connection_kwargs(
                    decode_responses=True,
                    socket_connect_timeout=5,
                    socket_timeout=5,
                )
            )
            # Test connection
            _redis_client.ping()
            logger.info("Redis client initialized for rate limiting")
        except Exception as e:
            logger.warning(f"Redis connection failed for rate limiting: {e}. Rate limiting will be disabled.")
            _redis_client = None
    return _redis_client


class RateLimitingMiddleware(BaseHTTPMiddleware):
    """Rate limiting middleware for API endpoints"""
    
    # Rate limit configuration
    RATE_LIMIT_REQUESTS = 100  # requests per window
    RATE_LIMIT_WINDOW = 60  # seconds
    
    # Endpoint-specific rate limits (more restrictive for sensitive endpoints).
    # Longer paths first: startswith matches first hit.
    ENDPOINT_LIMITS = {
        "/api/v1/auth/login": {"requests": 5, "window": 60},  # 5 requests per minute
        "/api/v1/auth/login/mfa": {"requests": 10, "window": 60},  # 10 requests per minute
        "/api/v1/auth/sso/login": {"requests": 10, "window": 60},  # 10 requests per minute
        "/api/v1/vcenters": {"requests": 50, "window": 60},  # 50 requests per minute
        "/api/v1/vms": {"requests": 200, "window": 60},  # 200 requests per minute
        "/api/v1/vms/monitoring/metrics/batch": {"requests": 30, "window": 60},
        "/api/v1/vms/monitoring/metrics": {"requests": 180, "window": 60},
        "/api/v1/vms/monitoring": {"requests": 240, "window": 60},
        "/api/v1/dev-tools": {"requests": 300, "window": 60},  # 300 requests per minute (log viewing needs)
    }
    
    # Endpoints to skip rate limiting (whitelist)
    SKIP_RATE_LIMIT_PATHS = [
        "/api/v1/vms/snapshot/status",  # Snapshot status endpoint (progress polling için çok fazla request)
        "/api/v1/vms/upload-iso",  # ISO upload progress polling + cancel (büyük dosyada uzun süre polling)
        "/api/v1/vmperformance/internal/vcenter-metrics",  # Prometheus scrape (60s)
    ]
    
    def __init__(self, app: ASGIApp):
        super().__init__(app)
        self.redis_client = get_redis_client()
        self.fail_closed = settings.RATE_LIMIT_FAIL_CLOSED
    
    async def dispatch(self, request: Request, call_next: Callable):
        # Skip rate limiting for health check and public endpoints
        if request.url.path in ["/health", "/", "/api/v1/auth/sso/status"]:
            return await call_next(request)

        # Redis yoksa fail-open/fail-closed davranışı ayara bağlıdır.
        if not self.redis_client:
            if self.fail_closed:
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={"detail": "Rate limiting backend unavailable"},
                )
            return await call_next(request)
        
        # Skip rate limiting for whitelisted paths
        for skip_path in self.SKIP_RATE_LIMIT_PATHS:
            if request.url.path.startswith(skip_path):
                return await call_next(request)
        
        # Get client identifier (IP + authenticated user/session when possible)
        client_id = self._get_client_id(request)
        
        # Get rate limit config for this endpoint
        rate_limit_config = self._get_rate_limit_config(request.url.path)
        
        # Check rate limit
        is_allowed, remaining, reset_time = self._check_rate_limit(
            client_id,
            f"{request.method}:{request.url.path}",
            rate_limit_config["requests"],
            rate_limit_config["window"],
        )
        
        if not is_allowed:
            if reset_time == -1:
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={"detail": "Rate limiting check failed"},
                )
            logger.warning(f"Rate limit exceeded for {client_id} on {request.url.path}")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": "Rate limit exceeded. Please try again later.",
                    "retry_after": reset_time
                },
                headers={
                    "X-RateLimit-Limit": str(rate_limit_config["requests"]),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_time),
                    "Retry-After": str(reset_time)
                }
            )
        
        # Add rate limit headers to response
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(rate_limit_config["requests"])
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(reset_time)
        
        return response
    
    def _get_client_id(self, request: Request) -> str:
        """Get client identifier (IP + user/session hint if available)."""
        client_host = request.client.host if request.client else "unknown"
        
        # Get X-Forwarded-For header if behind proxy
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            # Take the first IP (original client)
            client_host = forwarded_for.split(",")[0].strip()
        
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            payload = decode_access_token(token)
            if payload:
                user_key = (
                    payload.get("sub")
                    or payload.get("user_id")
                    or payload.get("username")
                )
                if user_key is not None:
                    return f"user:{user_key}|ip:{client_host}"

            # Fallback to token fingerprint so same IP users don't share one bucket.
            token_fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
            return f"token:{token_fingerprint}|ip:{client_host}"

        return f"ip:{client_host}"
    
    def _get_rate_limit_config(self, path: str) -> dict:
        """Get rate limit configuration for endpoint"""
        # Check endpoint-specific limits
        for endpoint, config in self.ENDPOINT_LIMITS.items():
            if path.startswith(endpoint):
                return config
        
        # Default rate limit
        return {
            "requests": self.RATE_LIMIT_REQUESTS,
            "window": self.RATE_LIMIT_WINDOW
        }
    
    def _check_rate_limit(
        self,
        client_id: str,
        path: str,
        max_requests: int,
        window: int,
    ) -> tuple[bool, int, int]:
        """
        Check rate limit using Redis sliding window
        
        Returns:
            (is_allowed, remaining_requests, reset_time)
        """
        try:
            key = f"rate_limit:{client_id}:{path}"
            
            # Get current count
            current = self.redis_client.get(key)
            current_count = int(current) if current else 0
            
            # Check if limit exceeded
            if current_count >= max_requests:
                # Get TTL to calculate reset time
                ttl = self.redis_client.ttl(key)
                reset_time = ttl if ttl > 0 else window
                return (False, 0, reset_time)
            
            # Increment counter
            pipe = self.redis_client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window)
            pipe.execute()
            
            remaining = max(0, max_requests - current_count - 1)
            ttl = self.redis_client.ttl(key)
            reset_time = ttl if ttl > 0 else window
            
            return (True, remaining, reset_time)
        except Exception as e:
            logger.error(f"Rate limit check failed: {e}")
            if self.fail_closed:
                return (False, 0, -1)
            # On error, allow request (fail open)
            return (True, max_requests, window)
