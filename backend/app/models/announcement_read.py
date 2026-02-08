from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.core.database import Base


class AnnouncementRead(Base):
    __tablename__ = "announcement_reads"
    
    id = Column(Integer, primary_key=True, index=True)
    announcement_id = Column(Integer, ForeignKey('announcements.id', ondelete='CASCADE'), nullable=False)
    username = Column(String, nullable=False)  # Kullanıcı adı (User veya AD User)
    read_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    # Relationship
    announcement = relationship("Announcement", backref="reads")





