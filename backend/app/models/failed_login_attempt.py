"""
Failed Login Attempt Model
Tracks failed login attempts for rate limiting and account lockout
"""
from sqlalchemy import Column, Integer, String, DateTime, Index
from sqlalchemy.sql import func
from app.core.database import Base


class FailedLoginAttempt(Base):
    __tablename__ = "failed_login_attempts"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(255), nullable=False, index=True)
    ip_address = Column(String(45), nullable=True, index=True)  # IPv4 or IPv6
    attempted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    success = Column(Integer, default=0)  # 0 = failed, 1 = success (for tracking)
    
    # Composite index for efficient lookup
    __table_args__ = (
        Index('ix_failed_login_attempts_username_time', 'username', 'attempted_at'),
        Index('ix_failed_login_attempts_ip_time', 'ip_address', 'attempted_at'),
    )
    
    def __repr__(self):
        return f"<FailedLoginAttempt(username={self.username}, ip={self.ip_address}, attempted_at={self.attempted_at})>"

