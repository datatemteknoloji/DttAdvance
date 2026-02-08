from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp
from app.core.logging import get_logger
import re

logger = get_logger(__name__)


def is_allowed_origin(origin: str) -> bool:
    """WebSocket origin kontrolü"""
    if not origin:
        return True  # Origin yoksa kabul et
    
    allowed_patterns = [
        r"http://localhost:3000",
        r"http://127\.0\.0\.1:3000",
        r"http://192\.168\.\d+\.\d+:3000",
        r"http://[^:]+:3000",
        r"http://datacop\.datatem\.local:3000",
        r"https://[^:]+",  # HTTPS ile gelen tüm origin'ler (Nginx üzerinden)
        r"http://[^:]+",  # HTTP ile gelen tüm origin'ler (development)
    ]
    
    for pattern in allowed_patterns:
        if re.match(pattern, origin):
            return True
    
    return False


class WebSocketCORSMiddleware(BaseHTTPMiddleware):
    """WebSocket için CORS desteği - FastAPI'nin CORS middleware'i WebSocket'i handle etmez"""
    
    async def dispatch(self, request: Request, call_next):
        # WebSocket upgrade istekleri için özel işlem
        # ÖNEMLİ: Path kontrolü önce yapılmalı, çünkü CORS middleware WebSocket upgrade isteklerini reddediyor
        if request.url.path.startswith("/ws"):
            # WebSocket path'i - CORS middleware'i bypass et
            upgrade_header = request.headers.get("upgrade", "").lower()
            connection_header = request.headers.get("connection", "").lower()
            origin = request.headers.get("origin") or request.headers.get("Origin")
            logger.info(f"[WebSocketCORSMiddleware] ✅ WebSocket path detected: {request.url.path}, origin: {origin}, upgrade: {upgrade_header}, connection: {connection_header}, method: {request.method}")
            
            # WebSocket upgrade isteği - CORS middleware'i bypass et
            # Origin kontrolü endpoint'te yapılacak
            # ÖNEMLİ: WebSocket upgrade istekleri için CORS kontrolü yapmıyoruz, direkt endpoint'e yönlendiriyoruz
            try:
                response = await call_next(request)
                logger.info(f"[WebSocketCORSMiddleware] ✅ Response created, status: {response.status_code if hasattr(response, 'status_code') else 'N/A'}")
                return response
            except Exception as e:
                logger.error(f"[WebSocketCORSMiddleware] ❌ Error in call_next: {e}", exc_info=True)
                raise
        
        # Normal HTTP istekleri için normal akış (CORS middleware'e bırak)
        return await call_next(request)

