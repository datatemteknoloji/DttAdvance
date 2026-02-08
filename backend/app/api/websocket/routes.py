from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, HTTPException, status
from app.core.logging import get_logger
from app.core.security import decode_access_token
from app.api.websocket.connection_manager import connection_manager
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.repositories.user_repository import UserRepository
from app.repositories.ad_repository import ADUserRepository
from app.models.user import User, UserRole
import asyncio
import re

router = APIRouter()
logger = get_logger(__name__)


def is_allowed_origin(origin: str) -> bool:
    """WebSocket origin kontrolü - CORS middleware'i WebSocket'i handle etmediği için manuel kontrol"""
    if not origin:
        return True  # Origin yoksa kabul et (bazı client'lar göndermeyebilir)
    
    # CORS ayarlarıyla uyumlu origin kontrolü
    # Nginx üzerinden gelen istekler için daha esnek kontrol
    allowed_patterns = [
        r"http://localhost:3000",
        r"http://127\.0\.0\.1:3000",
        r"http://192\.168\.\d+\.\d+:3000",  # 192.168.x.x:3000
        r"http://[^:]+:3000",  # Herhangi bir host:3000
        r"https://[^:]+",  # HTTPS ile gelen tüm origin'ler (Nginx üzerinden)
        r"http://[^:]+",  # HTTP ile gelen tüm origin'ler (development)
    ]
    
    for pattern in allowed_patterns:
        if re.match(pattern, origin):
            return True
    
    return False


async def get_user_from_token(token: str, db: Session) -> User:
    """Token'dan kullanıcı bilgisini al"""
    payload = decode_access_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Geçersiz token",
        )
    username: str = payload.get("sub")
    if username is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token'da kullanıcı bilgisi bulunamadı",
        )
    
    # Önce normal kullanıcı tablosunda ara
    user_repo = UserRepository(db)
    user = user_repo.get_by_username(username)
    
    # Bulunamazsa AD kullanıcı tablosunda ara
    if user is None:
        ad_user_repo = ADUserRepository(db)
        ad_user = ad_user_repo.get_by_username(username)
        
        if ad_user and ad_user.is_active:
            role = UserRole.ADMIN if ad_user.user_role.value == "admin" else UserRole.CUSTOMER
            if ad_user.user_role.value == "none":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Kullanıcı yetkisi yok",
                )
            # AD kullanıcısı için geçici User objesi oluştur
            user = User(
                id=1000000 + ad_user.id,  # Sentetik ID
                username=ad_user.username,
                email=ad_user.email,
                role=role,
                customer_id=None,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Kullanıcı bulunamadı veya aktif değil",
            )
    
    return user


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str = Query(...),
):
    """WebSocket endpoint - Host target değişikliklerini dinlemek için"""
    origin = websocket.headers.get("origin") or websocket.headers.get("Origin")
    logger.debug(f"WebSocket connection attempt, origin: {origin}, token length: {len(token) if token else 0}")
    
    # Origin kontrolü (CORS middleware WebSocket'i handle etmediği için manuel kontrol)
    # Ancak önce accept et, sonra kontrol et (FastAPI'nin CORS middleware'i WebSocket'i handle etmez)
    db = None
    try:
        # Bağlantıyı kabul et (origin kontrolünden önce, çünkü CORS middleware WebSocket'i handle etmez)
        await websocket.accept()
        logger.info(f"WebSocket connection accepted, origin: {origin}")
        
        # Phase 3.4: WebSocket Security - Origin kontrolü (sıkı)
        if origin and not is_allowed_origin(origin):
            logger.warning(f"WebSocket connection from non-allowed origin: {origin}")
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Origin not allowed")
            return
        
        # Phase 3.4: WebSocket Security - Authentication hardening
        # DB session'ı sadece authentication için kullan, sonra hemen kapat
        # WebSocket connection uzun süre açık kalabilir, DB session açık tutulmamalı
        db = next(get_db())
        user = None
        try:
            logger.info("Validating token...")
            user = await get_user_from_token(token, db)
            logger.info(f"Token validated, user: {user.username}")
        except HTTPException as e:
            logger.warning(f"WebSocket authentication failed: {e.detail}")
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication failed")
            if db:
                db.close()
            return
        except Exception as e:
            logger.error(f"WebSocket authentication error: {e}", exc_info=True)
            await websocket.close(code=status.WS_1011_INTERNAL_ERROR, reason="Authentication error")
            if db:
                db.close()
            return
        finally:
            # Authentication tamamlandı - DB session'ı hemen kapat
            # WebSocket loop'unda DB session kullanılmıyor, uzun süre açık tutmak "idle in transaction" sorununa yol açar
            if db:
                db.close()
                db = None
        
        # Phase 3.4: WebSocket Security - Connection limit check
        # Connection manager'a ekle (websocket zaten accept edildi)
        # DB session artık kapalı, WebSocket connection DB'ye bağımlı değil
        logger.info(f"Adding WebSocket to connection manager for user: {user.username}")
        try:
            await connection_manager.connect(websocket, user.username, already_accepted=True)
            logger.info(f"WebSocket connected successfully for user: {user.username}, total connections: {len(connection_manager.active_connections[user.username])}")
        except Exception as e:
            logger.warning(f"Connection limit exceeded for {user.username}: {e}")
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Connection limit exceeded")
            return
        
        try:
            # Bağlantı açık kaldığı sürece bekle
            # Client'tan mesaj beklemek yerine sadece bağlantıyı canlı tut
            while True:
                # Ping/pong için mesaj dinle (opsiyonel, timeout ile)
                try:
                    # 30 saniye timeout ile mesaj bekle (heartbeat için)
                    data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                    logger.debug(f"Received message from {user.username}: {data}")
                    
                    # Phase 3.4: WebSocket Security - Message validation
                    is_valid, error_msg = connection_manager.validate_message(data)
                    if not is_valid:
                        logger.warning(f"Invalid message from {user.username}: {error_msg}")
                        await websocket.send_json({
                            "type": "error",
                            "data": {"message": error_msg}
                        })
                        continue
                    
                    # Phase 3.4: WebSocket Security - Rate limiting
                    is_allowed, remaining, reset_time = connection_manager.check_rate_limit(user.username)
                    if not is_allowed:
                        logger.warning(f"Rate limit exceeded for {user.username}")
                        await websocket.send_json({
                            "type": "error",
                            "data": {
                                "message": "Rate limit exceeded. Please slow down.",
                                "retry_after": reset_time
                            }
                        })
                        # Close connection after rate limit exceeded
                        await websocket.close(code=1008, reason="Rate limit exceeded")
                        break
                    
                    # Eğer ping mesajı gelirse pong gönder
                    if data == "ping":
                        await websocket.send_text("pong")
                except asyncio.TimeoutError:
                    # Timeout oldu, bağlantı hala açık, devam et
                    # Heartbeat gönder
                    try:
                        await websocket.send_json({"type": "heartbeat", "data": {}})
                    except Exception:
                        # Bağlantı kopmuş olabilir
                        break
        except WebSocketDisconnect:
            logger.info(f"WebSocket disconnected for user: {user.username if user else 'unknown'}")
        except Exception as e:
            logger.error(f"Error in WebSocket loop for {user.username if user else 'unknown'}: {e}", exc_info=True)
        finally:
            # DB session zaten authentication sonrası kapatıldı, burada kapatmaya gerek yok
            if user:
                connection_manager.disconnect(websocket, user.username)
    except HTTPException as e:
        logger.warning(f"WebSocket connection failed (HTTPException): {e.detail}")
        try:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        except Exception:
            pass
        if db:
            db.close()
    except Exception as e:
        logger.error(f"WebSocket error: {e}", exc_info=True)
        try:
            await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        except Exception:
            pass
        if db:
            db.close()










