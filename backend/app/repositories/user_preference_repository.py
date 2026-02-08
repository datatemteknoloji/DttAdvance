from sqlalchemy.orm import Session
from typing import Optional
from app.models.user_preference import UserPreference


class UserPreferenceRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_by_username(self, username: str) -> Optional[UserPreference]:
        """Get user preference by username (for AD users)"""
        return self.db.query(UserPreference).filter(UserPreference.username == username).first()
    
    def get_by_user_id(self, user_id: int) -> Optional[UserPreference]:
        """Get user preference by user_id (for normal users)"""
        return self.db.query(UserPreference).filter(UserPreference.user_id == user_id).first()
    
    def create_or_update(
        self, 
        username: str, 
        language: Optional[str] = None, 
        theme_mode: Optional[str] = None,
        items_per_page: Optional[int] = None,
        user_id: Optional[int] = None
    ) -> UserPreference:
        """Create or update user preference"""
        # First try to find by username (AD users)
        preference = self.get_by_username(username)
        
        # If not found and user_id provided, try by user_id
        if not preference and user_id:
            preference = self.get_by_user_id(user_id)
        
        # If still not found, create new
        if not preference:
            preference = UserPreference(
                username=username,
                user_id=user_id,
                language=language,
                theme_mode=theme_mode,
                items_per_page=items_per_page if items_per_page is not None else 20
            )
            self.db.add(preference)
        else:
            # Update existing
            if language is not None:
                preference.language = language
            if theme_mode is not None:
                preference.theme_mode = theme_mode
            if items_per_page is not None:
                preference.items_per_page = items_per_page
            if user_id is not None and preference.user_id is None:
                preference.user_id = user_id
        
        self.db.commit()
        self.db.refresh(preference)
        return preference

