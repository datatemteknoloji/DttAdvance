"""
Session Management Service
Manages user sessions (timeout, concurrent limit, invalidation)
"""
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, List
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_

from app.models.session import Session as SessionModel
from app.models.user import User
from app.core.config import settings
from app.core.security import generate_session_id
from app.core.logging import get_logger
from app.core.settings_helper import get_session_timeout_minutes, get_max_concurrent_sessions

logger = get_logger(__name__)


class SessionService:
    """Service for managing user sessions"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def create_session(
        self,
        user_id: int,
        device_fingerprint: Optional[Dict] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> SessionModel:
        """Create a new session for a user"""
        # Check concurrent session limit
        self._enforce_concurrent_limit(user_id)
        
        # Generate session ID
        session_id = generate_session_id()
        
        # Calculate expiration (session timeout from last activity)
        session_timeout_minutes = get_session_timeout_minutes(self.db)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=session_timeout_minutes)
        
        # Create session
        session = SessionModel(
            user_id=user_id,
            session_id=session_id,
            device_fingerprint=str(device_fingerprint) if device_fingerprint else None,
            ip_address=ip_address,
            user_agent=user_agent,
            last_activity=datetime.now(timezone.utc),
            expires_at=expires_at
        )
        
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        
        logger.info(f"Session created for user {user_id}: {session_id[:16]}...")
        return session
    
    def get_session(self, session_id: str) -> Optional[SessionModel]:
        """Get a session by session ID"""
        session = self.db.query(SessionModel).filter(
            SessionModel.session_id == session_id
        ).first()
        
        if session and session.is_expired():
            logger.debug(f"Session expired: {session_id[:16]}...")
            return None
        
        return session
    
    def update_activity(self, session_id: str) -> bool:
        """Update last activity timestamp (DO NOT extend expiration - expires_at is absolute and should not be updated)"""
        session = self.db.query(SessionModel).filter(
            SessionModel.session_id == session_id
        ).first()
        
        if not session:
            return False
        
        # CRITICAL: Check if session is expired (expires_at) BEFORE any updates
        if session.is_expired():
            logger.warning(f"Session expired (expires_at): {session_id[:16]}... (expires_at: {session.expires_at})")
            return False
        
        # Check if session has timed out based on last_activity (idle timeout) BEFORE updating
        session_timeout_minutes = get_session_timeout_minutes(self.db)
        now = datetime.now(timezone.utc)
        time_since_last_activity = (now - session.last_activity).total_seconds() / 60
        
        if time_since_last_activity >= session_timeout_minutes:
            # Session has timed out due to inactivity
            logger.warning(f"Session timed out due to inactivity: {session_id[:16]}... (last activity: {time_since_last_activity:.1f} minutes ago, timeout: {session_timeout_minutes} minutes)")
            return False
        
        # Update last activity timestamp and extend expiration time (only if not timed out)
        # NOTE: expires_at is extended when user is active (sliding window)
        session.update_activity(session_timeout_minutes)
        
        self.db.commit()
        return True
    
    def invalidate_session(self, session_id: str) -> bool:
        """Invalidate a specific session"""
        session = self.db.query(SessionModel).filter(
            SessionModel.session_id == session_id
        ).first()
        
        if not session:
            return False
        
        # Delete session
        self.db.delete(session)
        self.db.commit()
        
        logger.info(f"Session invalidated: {session_id[:16]}...")
        return True
    
    def invalidate_user_sessions(self, user_id: int, exclude_session_id: Optional[str] = None) -> int:
        """Invalidate all sessions for a user (except optionally one session)"""
        query = self.db.query(SessionModel).filter(
            SessionModel.user_id == user_id
        )
        
        if exclude_session_id:
            query = query.filter(SessionModel.session_id != exclude_session_id)
        
        sessions = query.all()
        count = len(sessions)
        
        for session in sessions:
            self.db.delete(session)
        
        self.db.commit()
        
        logger.info(f"Invalidated {count} sessions for user {user_id}")
        return count
    
    def cleanup_expired_sessions(self) -> int:
        """Remove expired sessions"""
        now = datetime.now(timezone.utc)
        deleted = self.db.query(SessionModel).filter(
            SessionModel.expires_at < now
        ).delete(synchronize_session=False)
        
        self.db.commit()
        
        if deleted > 0:
            logger.info(f"Cleaned up {deleted} expired sessions")
        
        return deleted
    
    def get_user_sessions(self, user_id: int) -> List[SessionModel]:
        """Get all active sessions for a user"""
        now = datetime.now(timezone.utc)
        sessions = self.db.query(SessionModel).filter(
            and_(
                SessionModel.user_id == user_id,
                SessionModel.expires_at >= now
            )
        ).order_by(SessionModel.last_activity.desc()).all()
        
        return sessions
    
    def get_all_active_sessions(self) -> List[Dict]:
        """Get all active sessions with user information"""
        from app.models.user import User
        from app.models.ad_user import ADUser
        
        now = datetime.now(timezone.utc)
        sessions = self.db.query(SessionModel).filter(
            SessionModel.expires_at >= now
        ).order_by(SessionModel.last_activity.desc()).all()
        
        result = []
        for session in sessions:
            # Try to find user in users table
            user = self.db.query(User).filter(User.id == session.user_id).first()
            username = None
            user_type = None
            user_role = None
            
            if user:
                username = user.username
                user_type = "local"
                # Convert role to lowercase for consistency with AD users
                user_role = user.role.value.lower() if user.role else None
            else:
                # Try to find in ad_users table
                ad_user = self.db.query(ADUser).filter(ADUser.id == session.user_id).first()
                if ad_user:
                    username = ad_user.username
                    user_type = "ad"
                    # Map ADUserRole to string
                    if ad_user.user_role:
                        from app.models.ad_user import ADUserRole
                        if ad_user.user_role == ADUserRole.ADMIN:
                            user_role = "admin"
                        elif ad_user.user_role == ADUserRole.CUSTOMER:
                            user_role = "customer"
                        else:
                            user_role = "none"
            
            result.append({
                "id": session.id,
                "session_id": session.session_id,
                "user_id": session.user_id,
                "username": username or f"Unknown ({session.user_id})",
                "user_type": user_type or "unknown",
                "user_role": user_role or "unknown",
                "ip_address": session.ip_address,
                "user_agent": session.user_agent,
                "last_activity": session.last_activity.isoformat() if session.last_activity else None,
                "expires_at": session.expires_at.isoformat() if session.expires_at else None,
                "created_at": session.created_at.isoformat() if session.created_at else None,
            })
        
        return result
    
    def _enforce_concurrent_limit(self, user_id: int) -> None:
        """Enforce concurrent session limit by removing oldest sessions"""
        active_sessions = self.get_user_sessions(user_id)
        max_concurrent = get_max_concurrent_sessions(self.db)
        
        if len(active_sessions) >= max_concurrent:
            # Remove oldest sessions (keep newest ones)
            sessions_to_remove = active_sessions[max_concurrent - 1:]
            
            for session in sessions_to_remove:
                self.db.delete(session)
                logger.info(f"Removed oldest session for user {user_id}: {session.session_id[:16]}...")
            
            self.db.commit()

