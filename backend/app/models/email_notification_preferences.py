"""
Email Notification Preferences Model
Sistem geneli e-posta bildirim tercihleri (root/developer tarafından yönetilir)
"""
from sqlalchemy import Column, Integer, Boolean, DateTime
from sqlalchemy.sql import func
from app.core.database import Base


class EmailNotificationPreferences(Base):
    __tablename__ = "email_notification_preferences"
    
    id = Column(Integer, primary_key=True, index=True)
    
    # Bildirim tercihleri (sistem geneli)
    vm_power_state = Column(Boolean, default=False, nullable=False)
    problem_alerts = Column(Boolean, default=False, nullable=False)
    backup_completion = Column(Boolean, default=False, nullable=False)
    security_events = Column(Boolean, default=False, nullable=False)
    vcenter_sync_failures = Column(Boolean, default=False, nullable=False)
    announcement_created = Column(Boolean, default=False, nullable=False)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Constraint: Sadece 1 kayıt olabilir (sistem geneli)
    __table_args__ = (
        # Application level'da kontrol edilir - sadece 1 kayıt olmalı
    )

