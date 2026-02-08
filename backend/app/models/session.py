"""
Session Model
Stores user sessions for session management (timeout, concurrent limit, etc.)
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Text, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime, timezone, timedelta
from app.core.database import Base


class Session(Base):
    __tablename__ = "sessions"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)  # No foreign key - can reference both users.id and ad_users.id
    session_id = Column(String(64), unique=True, nullable=False, index=True)  # Unique session identifier
    device_fingerprint = Column(Text, nullable=True)  # Device fingerprint JSON
    ip_address = Column(String(45), nullable=True)  # IPv6 support (max 45 chars)
    user_agent = Column(Text, nullable=True)
    last_activity = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships - removed because user_id can reference both users and ad_users
    # user = relationship("User", backref="sessions")
    
    # Composite indexes for efficient lookup
    __table_args__ = (
        Index('ix_session_user_expires', 'user_id', 'expires_at'),
        Index('ix_session_user_activity', 'user_id', 'last_activity'),
        Index('ix_session_id_expires', 'session_id', 'expires_at'),
    )
    
    def __repr__(self):
        return f"<Session(user_id={self.user_id}, session_id={self.session_id[:16]}..., expires_at={self.expires_at})>"
    
    def is_expired(self) -> bool:
        """Check if session is expired"""
        return datetime.now(timezone.utc) > self.expires_at
    
    def is_active(self) -> bool:
        """Check if session is active (not expired)"""
        return not self.is_expired()
    
    def update_activity(self, session_timeout_minutes: int):
        """Update last activity timestamp and extend expiration time"""
        now = datetime.now(timezone.utc)
        self.last_activity = now
        # Extend expiration time when user is active
        self.expires_at = now + timedelta(minutes=session_timeout_minutes)

