"""
Refresh Token Repository
Database operations for refresh tokens
"""
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy import and_
from datetime import datetime, timezone

from app.models.refresh_token import RefreshToken
from app.core.security import get_token_hash


class RefreshTokenRepository:
    """Repository for refresh token operations"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def create(
        self,
        user_id: int,
        token: str,
        expires_at: datetime,
        session_id: Optional[str] = None
    ) -> RefreshToken:
        """Create a new refresh token"""
        token_hash = get_token_hash(token)
        
        refresh_token = RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            session_id=session_id,
            expires_at=expires_at,
            is_revoked=False
        )
        
        self.db.add(refresh_token)
        self.db.commit()
        self.db.refresh(refresh_token)
        
        return refresh_token
    
    def get_by_token(self, token: str) -> Optional[RefreshToken]:
        """Get refresh token by token string"""
        token_hash = get_token_hash(token)
        
        return self.db.query(RefreshToken).filter(
            and_(
                RefreshToken.token_hash == token_hash,
                RefreshToken.is_revoked == False
            )
        ).first()
    
    def get_by_user_id(self, user_id: int) -> List[RefreshToken]:
        """Get all refresh tokens for a user"""
        return self.db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id
        ).all()
    
    def revoke_token(self, token: str) -> bool:
        """Revoke a refresh token"""
        refresh_token = self.get_by_token(token)
        if not refresh_token:
            return False
        
        refresh_token.is_revoked = True
        self.db.commit()
        
        return True
    
    def revoke_user_tokens(self, user_id: int, exclude_token: Optional[str] = None) -> int:
        """Revoke all refresh tokens for a user (except optionally one token)"""
        query = self.db.query(RefreshToken).filter(
            and_(
                RefreshToken.user_id == user_id,
                RefreshToken.is_revoked == False
            )
        )
        
        if exclude_token:
            exclude_hash = get_token_hash(exclude_token)
            query = query.filter(RefreshToken.token_hash != exclude_hash)
        
        tokens = query.all()
        count = len(tokens)
        
        for token in tokens:
            token.is_revoked = True
        
        self.db.commit()
        
        return count
    
    def cleanup_expired_tokens(self) -> int:
        """Remove expired refresh tokens"""
        now = datetime.now(timezone.utc)
        deleted = self.db.query(RefreshToken).filter(
            RefreshToken.expires_at < now
        ).delete(synchronize_session=False)
        
        self.db.commit()
        
        return deleted
    
    def get_session_id_by_token(self, token: str, include_revoked: bool = False) -> Optional[str]:
        """Get session ID by refresh token"""
        token_hash = get_token_hash(token)
        
        query = self.db.query(RefreshToken).filter(
            RefreshToken.token_hash == token_hash
        )
        
        if not include_revoked:
            query = query.filter(RefreshToken.is_revoked == False)
        
        refresh_token = query.first()
        if not refresh_token:
            return None
        
        return refresh_token.session_id
    
    def revoke_token_by_session_id(self, session_id: str) -> bool:
        """Revoke refresh token by session ID"""
        refresh_token = self.db.query(RefreshToken).filter(
            and_(
                RefreshToken.session_id == session_id,
                RefreshToken.is_revoked == False
            )
        ).first()
        
        if not refresh_token:
            return False
        
        refresh_token.is_revoked = True
        self.db.commit()
        
        return True

