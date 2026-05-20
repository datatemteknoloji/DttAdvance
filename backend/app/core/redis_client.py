"""Shared Redis connection settings for sync/async clients and Celery broker URLs."""
from __future__ import annotations

from typing import Any, Dict, Optional
from urllib.parse import quote_plus

from app.core.config import settings


def resolved_redis_password() -> Optional[str]:
    return settings.resolved_redis_password


def redis_connection_kwargs(**extra: Any) -> Dict[str, Any]:
    """Host/port/db/password kwargs for redis.Redis and aioredis.Redis."""
    kwargs: Dict[str, Any] = {
        "host": settings.REDIS_HOST,
        "port": settings.REDIS_PORT,
        "db": settings.REDIS_DB,
    }
    password = resolved_redis_password()
    if password:
        kwargs["password"] = password
    kwargs.update(extra)
    return kwargs


def build_redis_url() -> str:
    """Celery broker/result backend URL with optional AUTH."""
    password = resolved_redis_password()
    if password:
        return (
            f"redis://:{quote_plus(password)}@"
            f"{settings.REDIS_HOST}:{settings.REDIS_PORT}/{settings.REDIS_DB}"
        )
    return f"redis://{settings.REDIS_HOST}:{settings.REDIS_PORT}/{settings.REDIS_DB}"
