import os
import structlog
import logging
import sys
from typing import Any, Dict


def _resolve_log_level() -> int:
    """LOG_LEVEL ortam değişkenini (DEBUG/INFO/WARNING/ERROR/CRITICAL) logging seviyesine çevirir.

    Geçersiz veya boş değer INFO'ya düşer. settings import edilmez: logging, config'ten önce
    kurulabildiği için doğrudan ortam değişkeni okunur.
    """
    name = (os.getenv("LOG_LEVEL") or "INFO").strip().upper()
    level = logging.getLevelName(name)
    return level if isinstance(level, int) else logging.INFO


def setup_logging() -> None:
    """Structured logging yapılandırması"""
    level = _resolve_log_level()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.JSONRenderer()
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    # Standard logging yapılandırması
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=level,
    )


def get_logger(name: str = __name__) -> structlog.BoundLogger:
    """Logger instance döndürme"""
    return structlog.get_logger(name)
