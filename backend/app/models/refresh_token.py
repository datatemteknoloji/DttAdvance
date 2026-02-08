"""
Refresh Token Model
Stores refresh tokens for token rotation and security
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Boolean, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime, timezone
from app.core.database import Base
from app.core.security import get_token_hash


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)  # No foreign key - can reference both users.id and ad_users.id
    token_hash = Column(String(64), nullable=False, index=True)  # SHA-256 hash of refresh token
    session_id = Column(String(64), nullable=True, index=True)  # Session ID associated with this refresh token
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    is_revoked = Column(Boolean, default=False, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_used_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships - removed because user_id can reference both users and ad_users
    # user = relationship("User", backref="refresh_tokens")
    
    # Composite indexes for efficient lookup
    __table_args__ = (
        Index('ix_refresh_token_user_expires', 'user_id', 'expires_at'),
        Index('ix_refresh_token_hash_revoked', 'token_hash', 'is_revoked'),
        Index('ix_refresh_token_session_id', 'session_id'),
    )
    
    def __repr__(self):
        return f"<RefreshToken(user_id={self.user_id}, token_hash={self.token_hash[:16]}..., expires_at={self.expires_at})>"
    
    def is_expired(self) -> bool:
        """Check if token is expired"""
        return datetime.now(timezone.utc) > self.expires_at
    
    def is_valid(self) -> bool:
        """Check if token is valid (not expired and not revoked)"""
        return not self.is_expired() and not self.is_revoked

