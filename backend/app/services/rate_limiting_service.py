"""
Rate Limiting Service
Manages rate limiting and account lockout for failed login attempts
"""
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import and_, func

from app.models.failed_login_attempt import FailedLoginAttempt
from app.core.logging import get_logger

logger = get_logger(__name__)


class RateLimitingService:
    """Service for managing rate limits and account lockouts"""
    
    # Configuration constants
    MAX_FAILED_ATTEMPTS_LEVEL1 = 5  # Rate limiting threshold
    MAX_FAILED_ATTEMPTS_LEVEL2 = 10  # Account lockout threshold
    RATE_LIMIT_WINDOW_MINUTES = 15  # 15 minutes rate limit window
    ACCOUNT_LOCKOUT_MINUTES = 30  # 30 minutes account lockout
    
    def __init__(self, db: Session):
        self.db = db
    
    def record_failed_attempt(self, username: str, ip_address: Optional[str] = None) -> None:
        """
        Record a failed login attempt.
        
        Args:
            username: Username that failed to login
            ip_address: IP address of the attempt
        """
        try:
            attempt = FailedLoginAttempt(
                username=username,
                ip_address=ip_address[:45] if ip_address else None,
                success=0
            )
            self.db.add(attempt)
            self.db.commit()
            logger.info(f"Recorded failed login attempt for username={username}, IP={ip_address}")
        except Exception as e:
            logger.warning(f"Failed to record failed login attempt: {e}", exc_info=True)
            self.db.rollback()
    
    def record_successful_attempt(self, username: str, ip_address: Optional[str] = None) -> None:
        """
        Record a successful login attempt (clears recent failures).
        
        Args:
            username: Username that successfully logged in
            ip_address: IP address of the attempt
        """
        try:
            # Record success
            attempt = FailedLoginAttempt(
                username=username,
                ip_address=ip_address[:45] if ip_address else None,
                success=1
            )
            self.db.add(attempt)
            
            # Clean up old failed attempts for this user (older than lockout window)
            cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=self.ACCOUNT_LOCKOUT_MINUTES)
            self.db.query(FailedLoginAttempt).filter(
                and_(
                    FailedLoginAttempt.username == username,
                    FailedLoginAttempt.success == 0,
                    FailedLoginAttempt.attempted_at < cutoff_time
                )
            ).delete()
            
            self.db.commit()
            logger.info(f"Recorded successful login for username={username}, IP={ip_address}")
        except Exception as e:
            logger.warning(f"Failed to record successful login attempt: {e}", exc_info=True)
            self.db.rollback()
    
    def check_rate_limit(self, username: str, ip_address: Optional[str] = None) -> Tuple[bool, Optional[str], Optional[int]]:
        """
        Check if user is rate limited or account is locked.
        
        Args:
            username: Username to check
            ip_address: IP address (optional, for logging)
        
        Returns:
            Tuple of (is_allowed, error_message, wait_minutes)
            - is_allowed: True if login is allowed, False if blocked
            - error_message: Error message to show user (if blocked)
            - wait_minutes: Minutes to wait before retry (if blocked)
        """
        try:
            # Count failed attempts in the last lockout window
            cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=self.ACCOUNT_LOCKOUT_MINUTES)
            
            failed_count = self.db.query(FailedLoginAttempt).filter(
                and_(
                    FailedLoginAttempt.username == username,
                    FailedLoginAttempt.success == 0,
                    FailedLoginAttempt.attempted_at >= cutoff_time
                )
            ).count()
        except Exception as e:
            # If table doesn't exist or query fails, allow login (fail open for availability)
            logger.warning(f"Rate limiting check failed: {e}. Allowing login.")
            return (True, None, None)
        
        # Check for account lockout (10+ failed attempts)
        if failed_count >= self.MAX_FAILED_ATTEMPTS_LEVEL2:
            try:
                wait_minutes = self._get_remaining_lockout_time(username)
            except Exception as e:
                logger.warning(f"Failed to get remaining lockout time: {e}")
                wait_minutes = self.ACCOUNT_LOCKOUT_MINUTES
            
            logger.warning(f"Account locked for username={username}, IP={ip_address}, failed_count={failed_count}")
            return (
                False,
                f"Güvenlik nedeniyle hesabınız geçici olarak kilitlendi. Lütfen {wait_minutes} dakika sonra tekrar deneyin.",
                wait_minutes
            )
        
        # Check for rate limiting (5-9 failed attempts)
        if failed_count >= self.MAX_FAILED_ATTEMPTS_LEVEL1:
            try:
                # Check if we're still in the rate limit window
                last_attempt = self.db.query(FailedLoginAttempt).filter(
                    and_(
                        FailedLoginAttempt.username == username,
                        FailedLoginAttempt.success == 0
                    )
                ).order_by(FailedLoginAttempt.attempted_at.desc()).first()
                
                if last_attempt:
                    time_since_last = (datetime.now(timezone.utc) - last_attempt.attempted_at).total_seconds() / 60
                    remaining_minutes = max(0, self.RATE_LIMIT_WINDOW_MINUTES - int(time_since_last))
                    
                    if remaining_minutes > 0:
                        error_msg = f"Çok fazla başarısız deneme. Lütfen {remaining_minutes} dakika sonra tekrar deneyin."
                        logger.warning(f"Rate limit active for username={username}, IP={ip_address}, failed_count={failed_count}, wait={remaining_minutes} min, message={error_msg}")
                        return (
                            False,
                            error_msg,
                            remaining_minutes
                        )
            except Exception as e:
                logger.warning(f"Failed to check rate limit window: {e}", exc_info=True)
        
        # Login is allowed
        return (True, None, None)
    
    def _get_remaining_lockout_time(self, username: str) -> int:
        """
        Get remaining lockout time in minutes.
        
        Args:
            username: Username to check
        
        Returns:
            Remaining minutes until lockout expires
        """
        try:
            cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=self.ACCOUNT_LOCKOUT_MINUTES)
            
            oldest_failed = self.db.query(FailedLoginAttempt).filter(
                and_(
                    FailedLoginAttempt.username == username,
                    FailedLoginAttempt.success == 0,
                    FailedLoginAttempt.attempted_at >= cutoff_time
                )
            ).order_by(FailedLoginAttempt.attempted_at.asc()).first()
            
            if oldest_failed:
                elapsed_minutes = (datetime.now(timezone.utc) - oldest_failed.attempted_at).total_seconds() / 60
                remaining = max(0, self.ACCOUNT_LOCKOUT_MINUTES - int(elapsed_minutes))
                return remaining
        except Exception as e:
            logger.warning(f"Failed to get remaining lockout time: {e}", exc_info=True)
        
        return 0
    
    def get_failed_attempt_count(self, username: str) -> int:
        """
        Get the number of failed attempts in the last lockout window.
        
        Args:
            username: Username to check
        
        Returns:
            Number of failed attempts
        """
        try:
            cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=self.ACCOUNT_LOCKOUT_MINUTES)
            
            return self.db.query(FailedLoginAttempt).filter(
                and_(
                    FailedLoginAttempt.username == username,
                    FailedLoginAttempt.success == 0,
                    FailedLoginAttempt.attempted_at >= cutoff_time
                )
            ).count()
        except Exception as e:
            logger.warning(f"Failed to get failed attempt count: {e}", exc_info=True)
            return 0
    
    def cleanup_old_attempts(self, days: int = 7) -> int:
        """
        Clean up old failed login attempts (older than specified days).
        
        Args:
            days: Number of days to keep attempts
        
        Returns:
            Number of records deleted
        """
        try:
            cutoff_time = datetime.now(timezone.utc) - timedelta(days=days)
            
            deleted = self.db.query(FailedLoginAttempt).filter(
                FailedLoginAttempt.attempted_at < cutoff_time
            ).delete()
            
            self.db.commit()
            
            logger.info(f"Cleaned up {deleted} old failed login attempts (older than {days} days)")
            return deleted
        except Exception as e:
            logger.warning(f"Failed to cleanup old attempts: {e}", exc_info=True)
            self.db.rollback()
            return 0

