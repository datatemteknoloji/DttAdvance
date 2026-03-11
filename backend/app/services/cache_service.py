import json
import redis
from typing import Any, Optional

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Redis client for lightweight cache usage
redis_client = redis.Redis(
    host=settings.REDIS_HOST,
    port=settings.REDIS_PORT,
    db=settings.REDIS_DB,
    decode_responses=True,
)


def set_json_cache(key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
    """Store JSON-serializable value in Redis with optional TTL."""
    try:
        payload = json.dumps(value, default=str)
        redis_client.set(key, payload, ex=ttl_seconds)
    except Exception as e:
        logger.warning(f"set_json_cache failed for key={key}: {e}")


def get_json_cache(key: str) -> Optional[Any]:
    """Read JSON value from Redis. Returns None on miss or error."""
    try:
        data = redis_client.get(key)
        if data is None:
            return None
        return json.loads(data)
    except Exception as e:
        logger.warning(f"get_json_cache failed for key={key}: {e}")
        return None


def delete_json_cache(key: str) -> None:
    """Delete a key from Redis cache."""
    try:
        redis_client.delete(key)
        logger.info(f"Cache key deleted: {key}")
    except Exception as e:
        logger.warning(f"delete_json_cache failed for key={key}: {e}")


def try_set_lock(key: str, value: str = "1", ttl_seconds: int = 60) -> bool:
    """Set a lock key only if it does not exist (NX). Returns True if lock was acquired."""
    try:
        return bool(redis_client.set(key, value, nx=True, ex=ttl_seconds))
    except Exception as e:
        logger.warning(f"try_set_lock failed for key={key}: {e}")
        return False







