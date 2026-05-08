from typing import Dict, List, Optional, Tuple
from fastapi import WebSocket
from app.core.logging import get_logger
from app.core.config import settings
import asyncio
import json
import redis
from redis import asyncio as aioredis
import time

logger = get_logger(__name__)

# Redis connection for WebSocket rate limiting
_redis_client = None


def get_redis_client():
    """Get Redis client for WebSocket rate limiting (singleton)"""
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5
            )
            # Test connection
            _redis_client.ping()
            logger.info("Redis client initialized for WebSocket rate limiting")
        except Exception as e:
            logger.warning(f"Redis connection failed for WebSocket rate limiting: {e}. Rate limiting will be disabled.")
            _redis_client = None
    return _redis_client


class ConnectionManager:
    """WebSocket bağlantılarını yöneten sınıf.

    Multi-worker (uvicorn --workers N) ortamda WebSocket state worker başına izole
    olduğundan, bir worker üzerinden tetiklenen broadcast diğer worker'da bulunan
    bağlantıya ulaşamaz. Bu sınıf bunu çözmek için her broadcast'i Redis pub/sub
    kanalına yayınlar; her worker subscribe loop'u üzerinden mesajı alır ve
    kendi local connection map'ine düşen kullanıcıya iletir.
    """

    # Configuration
    MAX_CONNECTIONS_PER_USER = 5  # Maximum connections per user
    MESSAGE_RATE_LIMIT = 30  # messages per minute per user
    MESSAGE_RATE_WINDOW = 60  # seconds
    BROADCAST_CHANNEL = "datacop:ws:broadcast"

    def __init__(self):
        # Her kullanıcı için aktif bağlantılar (username -> List[WebSocket])
        self.active_connections: Dict[str, List[WebSocket]] = {}
        # Her kullanıcı için son mesaj zamanları (rate limiting için)
        self.user_message_times: Dict[str, List[float]] = {}
        self.redis_client = get_redis_client()
        # Async Redis client for pub/sub (initialized in init_pubsub)
        self._async_redis: Optional[aioredis.Redis] = None
        self._subscriber_task: Optional[asyncio.Task] = None
        self._pubsub_ready: bool = False

    async def init_pubsub(self) -> None:
        """Initialize async Redis client and start subscriber loop.

        Idempotent: safe to call multiple times. Starts a background task per
        worker process so every worker can deliver broadcasts to its locally
        connected WebSocket clients.
        """
        if self._subscriber_task and not self._subscriber_task.done():
            return
        try:
            # NOT: socket_timeout pub/sub için ayarlanmamalı; listen() bloklayıcıdır
            # ve mesaj yokken socket_timeout'a takılıp sürekli reconnect döngüsüne
            # girer. socket_keepalive + health_check_interval kullanıyoruz.
            self._async_redis = aioredis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_keepalive=True,
                health_check_interval=30,
            )
            await self._async_redis.ping()
            self._subscriber_task = asyncio.create_task(self._subscribe_loop())
            self._pubsub_ready = True
            logger.info(
                f"WebSocket pub/sub initialized on channel '{self.BROADCAST_CHANNEL}'"
            )
        except Exception as e:
            self._pubsub_ready = False
            self._async_redis = None
            logger.error(
                f"Failed to initialize WebSocket pub/sub: {e}. "
                f"Falling back to local-only delivery (multi-worker broadcasts will be unreliable).",
                exc_info=True,
            )

    async def shutdown_pubsub(self) -> None:
        """Cancel subscriber task and close async Redis client. Called at app shutdown."""
        if self._subscriber_task:
            self._subscriber_task.cancel()
            try:
                await self._subscriber_task
            except (asyncio.CancelledError, Exception):
                pass
            self._subscriber_task = None
        if self._async_redis is not None:
            try:
                await self._async_redis.aclose()
            except Exception:
                pass
            self._async_redis = None
        self._pubsub_ready = False

    async def _subscribe_loop(self) -> None:
        """Background loop subscribing to BROADCAST_CHANNEL with auto-reconnect."""
        backoff_s = 1
        while True:
            pubsub = None
            try:
                pubsub = self._async_redis.pubsub()
                await pubsub.subscribe(self.BROADCAST_CHANNEL)
                logger.info(f"Subscribed to Redis channel: {self.BROADCAST_CHANNEL}")
                backoff_s = 1
                async for raw in pubsub.listen():
                    if raw is None or raw.get("type") != "message":
                        continue
                    try:
                        payload = json.loads(raw["data"])
                        username = payload.get("username")
                        envelope = payload.get("message")
                        if username and isinstance(envelope, dict):
                            delivered = await self._send_local(envelope, username)
                            local_conn_count = len(self.active_connections.get(username, []))
                            event_type = envelope.get("type") if isinstance(envelope, dict) else "?"
                            logger.info(
                                f"PubSub deliver: user={username} event={event_type} "
                                f"local_connections={local_conn_count} delivered={delivered}"
                            )
                    except Exception as e:
                        logger.error(
                            f"Pub/sub message handling error: {e}", exc_info=True
                        )
            except asyncio.CancelledError:
                if pubsub is not None:
                    try:
                        await pubsub.unsubscribe(self.BROADCAST_CHANNEL)
                        await pubsub.aclose()
                    except Exception:
                        pass
                raise
            except Exception as e:
                logger.warning(
                    f"Pub/sub loop error: {e}. Reconnecting in {backoff_s}s",
                    exc_info=True,
                )
                if pubsub is not None:
                    try:
                        await pubsub.aclose()
                    except Exception:
                        pass
                try:
                    await asyncio.sleep(backoff_s)
                except asyncio.CancelledError:
                    raise
                backoff_s = min(backoff_s * 2, 30)
    
    async def connect(self, websocket: WebSocket, username: str, already_accepted: bool = False):
        """
        Yeni bir WebSocket bağlantısı ekle
        
        Args:
            websocket: WebSocket connection
            username: Username
            already_accepted: Whether WebSocket is already accepted
            
        Raises:
            Exception: If connection limit exceeded
        """
        # Check connection limit per user
        current_connections = len(self.active_connections.get(username, []))
        if current_connections >= self.MAX_CONNECTIONS_PER_USER:
            logger.warning(f"Connection limit exceeded for user {username}: {current_connections}/{self.MAX_CONNECTIONS_PER_USER}")
            raise Exception(f"Maximum connection limit ({self.MAX_CONNECTIONS_PER_USER}) exceeded for user {username}")
        
        if not already_accepted:
            await websocket.accept()
        if username not in self.active_connections:
            self.active_connections[username] = []
            self.user_message_times[username] = []
        self.active_connections[username].append(websocket)
        logger.info(f"WebSocket connected for user: {username} ({current_connections + 1}/{self.MAX_CONNECTIONS_PER_USER})")
    
    def disconnect(self, websocket: WebSocket, username: str):
        """WebSocket bağlantısını kaldır"""
        if username in self.active_connections:
            if websocket in self.active_connections[username]:
                self.active_connections[username].remove(websocket)
            if not self.active_connections[username]:
                del self.active_connections[username]
                # Clean up message times
                if username in self.user_message_times:
                    del self.user_message_times[username]
        logger.info(f"WebSocket disconnected for user: {username}")
    
    async def _send_local(self, message: dict, username: str) -> bool:
        """Send a message to all locally-tracked WebSocket connections for the user.

        Returns True if at least one connection received the message, False otherwise.
        Used by both the pub/sub subscriber and the local fallback path.
        """
        if username not in self.active_connections:
            return False
        delivered = False
        disconnected: List[WebSocket] = []
        connections = list(self.active_connections[username])
        for i, connection in enumerate(connections):
            try:
                await connection.send_json(message)
                delivered = True
            except Exception as e:
                logger.warning(
                    f"Failed to send message to {username} via connection {i + 1}: {e}",
                    exc_info=True,
                )
                disconnected.append(connection)
        for conn in disconnected:
            self.disconnect(conn, username)
        return delivered

    async def send_personal_message(self, message: dict, username: str):
        """Belirli bir kullanıcıya mesaj gönder.

        Multi-worker uyumu için her zaman Redis pub/sub üzerinden yayınlar; tüm
        worker'lar (publisher dahil) subscribe loop üzerinden mesajı alır ve
        kendi local connection map'lerine düşen kullanıcıya iletir.

        Pub/sub kullanılamıyorsa local-only fallback uygulanır (tek worker veya
        Redis erişilemediği durumlarda doğru çalışır, çoklu worker'da kısmen
        çalışır - log uyarısı verir).
        """
        if self._pubsub_ready and self._async_redis is not None:
            try:
                payload = json.dumps({"username": username, "message": message})
                await self._async_redis.publish(self.BROADCAST_CHANNEL, payload)
                return
            except Exception as e:
                logger.warning(
                    f"Pub/sub publish failed for {username}: {e}. "
                    f"Falling back to local-only delivery.",
                    exc_info=True,
                )
        # Fallback: local-only delivery (single-worker or pub/sub unavailable)
        delivered = await self._send_local(message, username)
        if not delivered:
            logger.warning(f"No active WebSocket connections found for user: {username}")

    async def broadcast_to_user(self, username: str, event_type: str, data: dict):
        """Kullanıcıya broadcast mesajı gönder"""
        message = {
            "type": event_type,
            "data": data
        }
        logger.info(
            f"Broadcasting to user {username}: {event_type}",
            extra={"username": username, "event_type": event_type, "data": data},
        )
        await self.send_personal_message(message, username)
    
    def check_rate_limit(self, username: str) -> Tuple[bool, int, int]:
        """
        Check WebSocket message rate limit for user
        
        Args:
            username: Username
            
        Returns:
            (is_allowed, remaining, reset_time)
        """
        if not self.redis_client:
            # Redis not available, allow all
            return True, self.MESSAGE_RATE_LIMIT, self.MESSAGE_RATE_WINDOW
        
        # Use Redis for rate limiting
        key = f"ws:rate_limit:{username}"
        current_time = int(time.time())
        window_start = current_time - self.MESSAGE_RATE_WINDOW
        
        try:
            # Get current count
            count = self.redis_client.zcount(key, window_start, current_time)
            
            if count >= self.MESSAGE_RATE_LIMIT:
                # Rate limit exceeded
                # Get oldest timestamp in window
                oldest = self.redis_client.zrange(key, 0, 0, withscores=True)
                if oldest:
                    reset_time = int(oldest[0][1]) + self.MESSAGE_RATE_WINDOW
                else:
                    reset_time = current_time + self.MESSAGE_RATE_WINDOW
                return False, 0, reset_time
            
            # Add current timestamp
            self.redis_client.zadd(key, {str(current_time): current_time})
            # Set expiration (cleanup old entries)
            self.redis_client.expire(key, self.MESSAGE_RATE_WINDOW)
            
            remaining = self.MESSAGE_RATE_LIMIT - count - 1
            reset_time = current_time + self.MESSAGE_RATE_WINDOW
            
            return True, remaining, reset_time
        except Exception as e:
            logger.warning(f"Redis rate limit check failed for {username}: {e}")
            # On error, allow (fail open)
            return True, self.MESSAGE_RATE_LIMIT, self.MESSAGE_RATE_WINDOW
    
    def validate_message(self, message: str) -> Tuple[bool, Optional[str]]:
        """
        Validate WebSocket message format and content
        
        Args:
            message: Message string
            
        Returns:
            (is_valid, error_message)
        """
        # Check message length (prevent DoS)
        MAX_MESSAGE_LENGTH = 10000  # 10KB
        if len(message) > MAX_MESSAGE_LENGTH:
            return False, f"Message too long (max {MAX_MESSAGE_LENGTH} bytes)"
        
        # Check if message is valid JSON (if it's JSON)
        if message.strip().startswith("{"):
            try:
                json.loads(message)
            except json.JSONDecodeError:
                return False, "Invalid JSON format"
        
        # Check for malicious patterns (basic)
        malicious_patterns = [
            "<script",
            "javascript:",
            "onerror=",
            "onload=",
        ]
        message_lower = message.lower()
        for pattern in malicious_patterns:
            if pattern in message_lower:
                return False, f"Malicious pattern detected: {pattern}"
        
        return True, None


# Global connection manager instance
connection_manager = ConnectionManager()

