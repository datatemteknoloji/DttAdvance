from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from contextlib import asynccontextmanager
from app.core.config import settings
from app.core.logging import setup_logging, get_logger
from app.core.exceptions import (
    BaseAPIException,
    get_error_response,
    mask_sensitive_data
)
from app.api.v1 import api_router

logger = get_logger(__name__)
from app.api.websocket import router as websocket_router
from app.middleware.websocket_cors import WebSocketCORSMiddleware
from app.middleware.rate_limiting import RateLimitingMiddleware
from app.middleware.session_timeout import SessionTimeoutMiddleware
from app.middleware.csrf import CSRFProtectionMiddleware
from app.middleware.cors_validation import CORSValidationMiddleware
from app.middleware.license_middleware import LicenseMiddleware
import asyncio
import traceback
import re

# Logging setup
setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan context manager - startup ve shutdown event'leri"""
    # Startup
    from app.services.vcenter_session_manager import session_manager
    from app.services.license_service import LicenseService
    from app.core.database import SessionLocal
    from app.api.websocket.connection_manager import connection_manager

    # WebSocket Redis pub/sub subscriber - multi-worker broadcast support.
    # Her worker kendi subscriber loop'unu açar; yayınlanan mesajları kendi
    # local connection map'ine düşen kullanıcıya iletir.
    try:
        await connection_manager.init_pubsub()
    except Exception as e:
        logger.error(f"Failed to start WebSocket pub/sub subscriber: {e}", exc_info=True)

    # Ensure installation date exists (migration-safe)
    try:
        db = SessionLocal()
        try:
            LicenseService.ensure_installation_date(db)
            logger.info("Installation date ensured (migration-safe)")
        finally:
            db.close()
    except Exception as e:
        logger.error(f"Failed to ensure installation date: {e}", exc_info=True)

    # Prometheus-vmware.yml: VMware scrape + datacop-vcenter-catalog (DB ile Grafana vCenter listesi)
    try:
        db = SessionLocal()
        try:
            from app.services.prometheus_vmware_config_service import PrometheusVMwareConfigService

            svc = PrometheusVMwareConfigService(db)
            ok = await asyncio.to_thread(svc.update_and_reload)
            if ok:
                logger.info("Prometheus VMware config synced at startup")
            else:
                logger.warning("Prometheus VMware config sync at startup returned false")
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Prometheus VMware config sync at startup skipped: {e}", exc_info=True)

    async def refresh_loop():
        """Background task - expired session'ları temizle ve refresh et"""
        while True:
            try:
                await asyncio.sleep(60)  # Her 60 saniyede bir kontrol et
                # Cleanup expired sessions
                async with session_manager._lock:
                    expired_vcenters = []
                    for vcenter_id, session in list(session_manager._sessions.items()):
                        if not session.is_valid():
                            expired_vcenters.append(vcenter_id)
                    
                    for vcenter_id in expired_vcenters:
                        del session_manager._sessions[vcenter_id]
                        from app.core.logging import get_logger
                        logger = get_logger(__name__)
                        logger.info(f"Expired session removed for vCenter ID: {vcenter_id}")
            except Exception as e:
                from app.core.logging import get_logger
                logger = get_logger(__name__)
                logger.error(f"Session refresh loop error: {e}")
    
    async def exporter_config_watch_loop():
        """vmware-exporter config'ini periyodik doğrula (DNS-önce, hosts-yedek çözümleme).

        vCenter IP'si değiştiyse (veya ilk kez IP sabitlenecekse) config yeniden yazılır
        ve exporter yeniden başlatılır. Değişiklik yoksa hiçbir şey yapılmaz.
        Çoklu worker'da yalnızca biri çalışsın diye Redis kilidi kullanılır.
        """
        import os
        from app.services.cache_service import try_set_lock

        try:
            interval = int(os.getenv("VMWARE_EXPORTER_CONFIG_CHECK_SECONDS", "600"))
        except ValueError:
            interval = 600
        if interval <= 0:
            return  # devre dışı

        def _check_once() -> None:
            db = SessionLocal()
            try:
                from app.services.vmware_exporter_service import VMwareExporterService

                svc = VMwareExporterService(db)
                if svc.config_file_service.is_config_stale():
                    logger.info("VMware Exporter config eski (IP/DB değişti), güncelleniyor")
                    svc.update_exporter_config()
            finally:
                db.close()

        await asyncio.sleep(120)  # açılışta yük bindirme
        while True:
            try:
                if try_set_lock("vmware_exporter_config_watch", "1", max(30, interval - 30)):
                    await asyncio.to_thread(_check_once)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"Exporter config watch error: {e}")
            await asyncio.sleep(interval)

    # Background task'ları başlat
    refresh_task = asyncio.create_task(refresh_loop())
    exporter_watch_task = asyncio.create_task(exporter_config_watch_loop())
    
    yield
    
    # Shutdown
    exporter_watch_task.cancel()
    try:
        await exporter_watch_task
    except asyncio.CancelledError:
        pass
    refresh_task.cancel()
    try:
        await refresh_task
    except asyncio.CancelledError:
        pass

    try:
        await connection_manager.shutdown_pubsub()
    except Exception as e:
        logger.warning(f"WebSocket pub/sub shutdown error: {e}")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Enterprise Full-Stack Platform - vCenter Management & Automation",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
)

# CORS
# Phase 3.5: CORS Hardening - Whitelist-based CORS (no regex)
# Build explicit whitelist of allowed origins
cors_origins = list(set(list(settings.CORS_ORIGINS) + [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://frontend:3000",
]))

# Add HTTPS versions for all HTTP origins
cors_origins_with_https = cors_origins.copy()
for origin in cors_origins:
    if origin.startswith("http://"):
        https_origin = origin.replace("http://", "https://")
        # Remove port if it's 443 (default HTTPS port)
        if ":443" in https_origin:
            https_origin = https_origin.replace(":443", "")
        cors_origins_with_https.append(https_origin)

# Remove duplicates
cors_origins_with_https = list(set(cors_origins_with_https))

# License Middleware - Check license status on every request
# ÖNEMLİ: License middleware'i authentication'dan önce çalışmalı
# NOT: FastAPI middleware'leri ters sırada çalışır (son eklenen ilk çalışır)
# Bu yüzden LicenseMiddleware'i en son ekliyoruz (ilk çalışacak)
app.add_middleware(LicenseMiddleware)

# CSRF Protection Middleware - Double Submit Cookie Pattern
# ÖNEMLİ: CSRF middleware'i CORS'dan önce eklenmeli (ilk çalışmalı)
# NOT: FastAPI middleware'leri ters sırada çalışır (son eklenen ilk çalışır)
# Bu yüzden CSRFProtectionMiddleware'i en son ekliyoruz (ilk çalışacak)
app.add_middleware(CSRFProtectionMiddleware)

# Session Timeout Middleware - Session activity check and timeout
# ÖNEMLİ: Session timeout middleware'i authentication kontrolünden önce çalışmalı
# NOT: FastAPI middleware'leri ters sırada çalışır (son eklenen ilk çalışır)
app.add_middleware(SessionTimeoutMiddleware)

# Rate Limiting Middleware - Global API rate limiting (Redis-based)
# ÖNEMLİ: Rate limiting middleware'i CORS'dan önce eklenmeli (ilk çalışmalı)
# NOT: FastAPI middleware'leri ters sırada çalışır (son eklenen ilk çalışır)
# Bu yüzden RateLimitingMiddleware'i en son ekliyoruz (ilk çalışacak)
app.add_middleware(RateLimitingMiddleware)

# Phase 3.5: CORS Hardening - Origin Validation Middleware
# CORS validation middleware (validates origin against whitelist and subdomain patterns)
# ÖNEMLİ: CORS validation middleware'i CORS middleware'den önce eklenmeli
# NOT: FastAPI middleware'leri ters sırada çalışır (son eklenen ilk çalışır)
# Bu yüzden CORSValidationMiddleware'i CORS middleware'den SONRA ekliyoruz (ilk çalışacak)
app.add_middleware(CORSValidationMiddleware)

# CORS middleware - WebSocket path'lerini bypass etmek için özel bir middleware kullanıyoruz
# WebSocket CORS middleware (CORS middleware'den önce eklenmeli, WebSocket'i bypass eder)
# ÖNEMLİ: Middleware sırası önemli - WebSocketCORSMiddleware CORS middleware'den ÖNCE olmalı
# NOT: FastAPI middleware'leri ters sırada çalışır (son eklenen ilk çalışır)
# Bu yüzden WebSocketCORSMiddleware'i CORS middleware'den SONRA ekliyoruz
# Böylece WebSocket istekleri CORS middleware'den ÖNCE yakalanacak
app.add_middleware(WebSocketCORSMiddleware)

# Phase 3.5: CORS Hardening - Whitelist-based CORS with subdomain support
# Note: allow_credentials=True cannot be used with allow_origins=["*"]
# WebSocket path'leri için CORS middleware'i bypass edilir (WebSocketCORSMiddleware sayesinde)
# CORS validation middleware whitelist kontrolü yapar ve subdomain'leri de kabul eder
# CORS middleware'e subdomain'leri de eklemek için allow_origin_regex kullanıyoruz
# (sadece subdomain pattern için, explicit whitelist hala kullanılıyor)

# Build regex pattern for subdomain validation from config
# Extract base domains from CORS_ORIGINS config
subdomain_patterns = []
for origin in cors_origins_with_https:
    try:
        from urllib.parse import urlparse
        parsed = urlparse(origin)
        hostname = parsed.hostname
        if hostname:
            # Extract base domain (e.g., datatem.local from datacop.datatem.local)
            parts = hostname.split('.')
            if len(parts) >= 2:
                # Get last 2 parts (domain.tld)
                base_domain = '.'.join(parts[-2:])
                # Match subdomains of allowed domains (e.g., *.datatem.local)
                # Also match exact domain
                pattern = rf"https?://([^.]+\.)?{re.escape(base_domain)}(:\d+)?$"
                if pattern not in subdomain_patterns:
                    subdomain_patterns.append(pattern)
    except Exception:
        pass

# Combine patterns with OR operator
subdomain_regex = "|".join(subdomain_patterns) if subdomain_patterns else None

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins_with_https,  # Explicit whitelist
    allow_origin_regex=subdomain_regex if subdomain_regex else None,  # Subdomain pattern (e.g., *.datatem.local)
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Type", "WWW-Authenticate", "*"],
    max_age=3600,  # Cache preflight requests for 1 hour
)

# CSP Headers Middleware - XSS Prevention
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Add security headers including CSP for XSS prevention"""
    response = await call_next(request)
    
    # Content Security Policy - XSS prevention
    # Allow same-origin, inline styles (Material-UI), and data URIs
    # Block inline scripts and eval() for security
    csp_policy = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "  # React and Material-UI need unsafe-inline/eval
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "  # Material-UI inline styles
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: https:; "
        "connect-src 'self' ws: wss:; "  # WebSocket connections
        "frame-src 'self' https:; "  # iframe for Grafana, console
        "object-src 'none'; "
        "base-uri 'self'; "
        "form-action 'self'; "
        "frame-ancestors 'self'; "
        "upgrade-insecure-requests;"
    )
    
    # Permissions-Policy - Restrict browser features for security
    # Disable all features by default (empty parentheses = disabled)
    permissions_policy = (
        "geolocation=(), "
        "camera=(), "
        "microphone=(), "
        "payment=(), "
        "usb=(), "
        "magnetometer=(), "
        "gyroscope=(), "
        "accelerometer=(), "
        "ambient-light-sensor=(), "
        "autoplay=(), "
        "encrypted-media=(), "
        "fullscreen=(self), "  # Allow fullscreen for same-origin (Grafana iframe)
        "picture-in-picture=(), "
        "screen-wake-lock=(), "
        "web-share=(), "
        "xr-spatial-tracking=()"
    )
    
    response.headers["Content-Security-Policy"] = csp_policy
    response.headers["Permissions-Policy"] = permissions_policy
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    
    return response

# Global Exception Handlers
# Phase 3.3: Error Handling & Information Disclosure

@app.exception_handler(BaseAPIException)
async def base_api_exception_handler(request: Request, exc: BaseAPIException):
    """Handle custom API exceptions"""
    response_data = get_error_response(
        status_code=exc.status_code,
        detail=exc.detail,
        error_code=exc.error_code,
        internal_detail=exc.internal_detail,
        exception=exc
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=response_data
    )


@app.exception_handler(StarletteHTTPException)
async def starlette_http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Handle Starlette HTTPException (including 404 Not Found for non-existent routes)"""
    # Determine error code and detail based on status code
    error_code = None
    if exc.status_code == 400:
        error_code = "BAD_REQUEST"
    elif exc.status_code == 401:
        error_code = "UNAUTHORIZED"
    elif exc.status_code == 403:
        error_code = "FORBIDDEN"
    elif exc.status_code == 404:
        error_code = "NOT_FOUND"
        # For 404, use a more user-friendly message
        detail = "Resource not found"
    elif exc.status_code == 405:
        error_code = "METHOD_NOT_ALLOWED"
        detail = "Method not allowed"
    elif exc.status_code == 409:
        error_code = "CONFLICT"
    elif exc.status_code == 422:
        error_code = "VALIDATION_ERROR"
    elif exc.status_code == 429:
        error_code = "TOO_MANY_REQUESTS"
    elif exc.status_code >= 500:
        error_code = "INTERNAL_ERROR"
    
    # Use custom detail for specific status codes, otherwise use exception detail
    if exc.status_code not in [404, 405]:
        detail = exc.detail if hasattr(exc, 'detail') else "An error occurred"
    
    response_data = get_error_response(
        status_code=exc.status_code,
        detail=detail,
        error_code=error_code,
        exception=exc
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=response_data
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle FastAPI HTTPException"""
    # Determine error code based on status code
    error_code = None
    if exc.status_code == 400:
        error_code = "BAD_REQUEST"
    elif exc.status_code == 401:
        error_code = "UNAUTHORIZED"
    elif exc.status_code == 403:
        error_code = "FORBIDDEN"
    elif exc.status_code == 404:
        error_code = "NOT_FOUND"
    elif exc.status_code == 405:
        error_code = "METHOD_NOT_ALLOWED"
    elif exc.status_code == 409:
        error_code = "CONFLICT"
    elif exc.status_code == 422:
        error_code = "VALIDATION_ERROR"
    elif exc.status_code == 429:
        error_code = "TOO_MANY_REQUESTS"
    elif exc.status_code >= 500:
        error_code = "INTERNAL_ERROR"
    
    response_data = get_error_response(
        status_code=exc.status_code,
        detail=exc.detail,
        error_code=error_code,
        exception=exc
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=response_data
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle request validation errors"""
    # Extract validation errors
    errors = exc.errors()
    error_messages = []
    
    for error in errors:
        field = " -> ".join(str(loc) for loc in error.get("loc", []))
        message = error.get("msg", "Validation error")
        error_messages.append(f"{field}: {message}")
    
    detail = "Validation error: " + "; ".join(error_messages)
    
    # Mask sensitive data in validation errors
    masked_detail = mask_sensitive_data(detail) if not settings.DEBUG else detail
    
    response_data = {
        "detail": masked_detail,
        "error_code": "VALIDATION_ERROR"
    }
    
    # Include full errors in debug mode
    if settings.DEBUG:
        response_data["debug"] = {
            "errors": errors,
            "body": str(exc.body) if hasattr(exc, 'body') else None
        }
    
    logger.warning(
        f"Validation error: {detail}",
        extra={
            "path": request.url.path,
            "method": request.method,
            "errors": errors
        }
    )
    
    return JSONResponse(
        status_code=422,
        content=response_data
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle all other exceptions"""
    # Log full exception details (server-side only)
    logger.error(
        f"Unhandled exception: {type(exc).__name__}",
        extra={
            "path": request.url.path,
            "method": request.method,
            "exception_type": type(exc).__name__,
            "exception_message": str(exc),
            "traceback": traceback.format_exc()
        },
        exc_info=settings.DEBUG
    )
    
    # Return generic error message (production) or detailed (development)
    if settings.DEBUG:
        detail = f"Internal server error: {str(exc)}"
    else:
        detail = "An internal server error occurred. Please try again later."
    
    response_data = get_error_response(
        status_code=500,
        detail=detail,
        error_code="INTERNAL_ERROR",
        internal_detail=str(exc),
        exception=exc
    )
    
    return JSONResponse(
        status_code=500,
        content=response_data
    )


# Routers
app.include_router(api_router, prefix="/api/v1")
app.include_router(websocket_router)


@app.get("/")
async def root():
    return {
        "message": f"{settings.APP_NAME} API",
        "version": settings.APP_VERSION,
    }


@app.get("/health")
async def health():
    return {"status": "healthy"}


# Test endpoint for CSRF protection
@app.post("/test/csrf")
async def test_csrf():
    """Test endpoint for CSRF protection - requires CSRF token"""
    return {"message": "CSRF protection working", "status": "success"}

