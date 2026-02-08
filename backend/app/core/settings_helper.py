"""
Settings Helper Functions
Helper functions to get settings from IAMSettings with fallback to config defaults
"""
from typing import Optional
from sqlalchemy.orm import Session
from app.models.iam_settings import IAMSettings
from app.core.config import settings as app_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def get_iam_setting(db: Session, key: str, default_value: int) -> int:
    """
    Get setting value from IAMSettings table, fallback to config default
    
    Args:
        db: Database session
        key: Setting key (e.g., "access_token_expire_minutes")
        default_value: Default value from config if setting not found
        
    Returns:
        Setting value (integer)
    """
    try:
        setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
        if setting and setting.value:
            try:
                return int(setting.value)
            except (ValueError, TypeError):
                logger.warning(f"Failed to parse IAMSettings value for key '{key}': {setting.value}, using default: {default_value}")
                return default_value
    except Exception as e:
        logger.warning(f"Error getting IAMSettings for key '{key}': {e}, using default: {default_value}")
    return default_value


def get_access_token_expire_minutes(db: Session) -> int:
    """Get access token expiration in minutes from IAMSettings"""
    return get_iam_setting(db, "access_token_expire_minutes", app_settings.ACCESS_TOKEN_EXPIRE_MINUTES)


def get_refresh_token_expire_days(db: Session) -> int:
    """Get refresh token expiration in days from IAMSettings"""
    return get_iam_setting(db, "refresh_token_expire_days", app_settings.REFRESH_TOKEN_EXPIRE_DAYS)


def get_session_timeout_minutes(db: Session) -> int:
    """Get session timeout in minutes from IAMSettings"""
    return get_iam_setting(db, "session_timeout_minutes", app_settings.SESSION_TIMEOUT_MINUTES)


def get_max_concurrent_sessions(db: Session) -> int:
    """Get max concurrent sessions from IAMSettings"""
    return get_iam_setting(db, "max_concurrent_sessions", app_settings.MAX_CONCURRENT_SESSIONS)

