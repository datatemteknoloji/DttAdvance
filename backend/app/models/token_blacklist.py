"""
Token Blacklist Model
Stores blacklisted JWT tokens (for logout functionality)
"""
from sqlalchemy import Column, Integer, String, DateTime, Index
from sqlalchemy.sql import func
from app.core.database import Base


class TokenBlacklist(Base):
    __tablename__ = "token_blacklist"
    
    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), nullable=False, index=True)  # SHA-256 hash of token
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)  # Token expiration time
    blacklisted_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Composite index for efficient lookup
    __table_args__ = (
        Index('ix_token_blacklist_hash_expires', 'token_hash', 'expires_at'),
    )
    
    def __repr__(self):
        return f"<TokenBlacklist(token_hash={self.token_hash[:16]}..., expires_at={self.expires_at})>"

