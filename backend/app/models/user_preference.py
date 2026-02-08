from sqlalchemy import Column, Integer, String, DateTime, Index
from sqlalchemy.sql import func
from app.core.database import Base


class UserPreference(Base):
    __tablename__ = "user_preferences"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, nullable=False, index=True)  # AD users için username-based lookup
    user_id = Column(Integer, nullable=True, unique=True)  # Normal users için (optional)
    language = Column(String, nullable=True)  # 'tr' or 'en'
    theme_mode = Column(String, nullable=True)  # 'light', 'dark', or 'system'
    items_per_page = Column(Integer, nullable=True, default=20)  # VM list items per page (default: 20)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Index for username lookup (AD users)
    __table_args__ = (
        Index('ix_user_preferences_username', 'username'),
    )

