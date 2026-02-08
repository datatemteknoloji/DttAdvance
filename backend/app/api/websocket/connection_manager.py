from typing import Dict, List, Optional, Tuple
from fastapi import WebSocket
from app.core.logging import get_logger
from app.core.config import settings
import json
import redis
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
    """WebSocket bağlantılarını yöneten sınıf"""
    
    # Configuration
    MAX_CONNECTIONS_PER_USER = 5  # Maximum connections per user
    MESSAGE_RATE_LIMIT = 30  # messages per minute per user
    MESSAGE_RATE_WINDOW = 60  # seconds
    
    def __init__(self):
        # Her kullanıcı için aktif bağlantılar (username -> List[WebSocket])
        self.active_connections: Dict[str, List[WebSocket]] = {}
        # Her kullanıcı için son mesaj zamanları (rate limiting için)
        self.user_message_times: Dict[str, List[float]] = {}
        self.redis_client = get_redis_client()
    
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
    
    async def send_personal_message(self, message: dict, username: str):
        """Belirli bir kullanıcıya mesaj gönder"""
        if username in self.active_connections:
            logger.info(f"Sending message to {username}, active connections: {len(self.active_connections[username])}, message: {message}")
            disconnected = []
            for i, connection in enumerate(self.active_connections[username]):
                try:
                    # WebSocket bağlantısının durumunu kontrol et
                    logger.info(f"Attempting to send message to connection {i+1}/{len(self.active_connections[username])} for {username}")
                    await connection.send_json(message)
                    logger.info(f"Message sent successfully to {username} via connection {i+1}")
                except Exception as e:
                    logger.warning(f"Failed to send message to {username} via connection {i+1}: {e}", exc_info=True)
                    disconnected.append(connection)
            
            # Bağlantısı kopan socket'leri temizle
            for conn in disconnected:
                self.disconnect(conn, username)
        else:
            logger.warning(f"No active WebSocket connections found for user: {username}")
    
    async def broadcast_to_user(self, username: str, event_type: str, data: dict):
        """Kullanıcıya broadcast mesajı gönder"""
        message = {
            "type": event_type,
            "data": data
        }
        logger.info(f"Broadcasting to user {username}: {event_type}", extra={"username": username, "event_type": event_type, "data": data})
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

