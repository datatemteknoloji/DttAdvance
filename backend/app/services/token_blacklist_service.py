"""
Token Blacklist Service
Manages blacklisted JWT tokens for logout functionality
"""
import hashlib
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import and_

from app.models.token_blacklist import TokenBlacklist
from app.core.security import decode_access_token
from app.core.logging import get_logger

logger = get_logger(__name__)


class TokenBlacklistService:
    """Service for managing blacklisted tokens"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def hash_token(self, token: str) -> str:
        """Hash a JWT token using SHA-256"""
        return hashlib.sha256(token.encode('utf-8')).hexdigest()
    
    def is_token_blacklisted(self, token: str) -> bool:
        """Check if a token is blacklisted"""
        token_hash = self.hash_token(token)
        
        # Get token expiration from payload
        payload = decode_access_token(token)
        if not payload:
            return False
        
        expires_at = datetime.fromtimestamp(payload.get('exp', 0), tz=timezone.utc)
        
        # Check if token is blacklisted
        blacklisted = self.db.query(TokenBlacklist).filter(
            and_(
                TokenBlacklist.token_hash == token_hash,
                TokenBlacklist.expires_at >= datetime.now(timezone.utc)
            )
        ).first()
        
        return blacklisted is not None
    
    def blacklist_token(self, token: str) -> None:
        """Add a token to the blacklist"""
        token_hash = self.hash_token(token)
        
        # Get token expiration from payload
        payload = decode_access_token(token)
        if not payload:
            logger.warning("Cannot blacklist token: invalid token payload")
            return
        
        expires_at = datetime.fromtimestamp(payload.get('exp', 0), tz=timezone.utc)
        
        # Check if already blacklisted
        existing = self.db.query(TokenBlacklist).filter(
            TokenBlacklist.token_hash == token_hash
        ).first()
        
        if existing:
            logger.debug(f"Token already blacklisted: {token_hash[:16]}...")
            return
        
        # Add to blacklist
        blacklist_entry = TokenBlacklist(
            token_hash=token_hash,
            expires_at=expires_at
        )
        self.db.add(blacklist_entry)
        self.db.commit()
        
        logger.info(f"Token blacklisted: {token_hash[:16]}...")
    
    def cleanup_expired_tokens(self) -> int:
        """Remove expired tokens from blacklist"""
        now = datetime.now(timezone.utc)
        deleted = self.db.query(TokenBlacklist).filter(
            TokenBlacklist.expires_at < now
        ).delete()
        self.db.commit()
        
        if deleted > 0:
            logger.info(f"Cleaned up {deleted} expired blacklist entries")
        
        return deleted

