"""
Email Notification Preferences Repository
Database operations for system-wide email notification preferences
"""
from typing import Optional
from sqlalchemy.orm import Session

from app.models.email_notification_preferences import EmailNotificationPreferences
from app.core.logging import get_logger

logger = get_logger(__name__)


class EmailNotificationPreferencesRepository:
    """Repository for system-wide email notification preferences"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_system_preferences(self) -> Optional[EmailNotificationPreferences]:
        """Get system-wide notification preferences (single record)"""
        return self.db.query(EmailNotificationPreferences).first()
    
    def create_or_update(
        self,
        vm_power_state: bool = False,
        problem_alerts: bool = False,
        backup_completion: bool = False,
        security_events: bool = False,
        vcenter_sync_failures: bool = False,
        announcement_created: bool = False
    ) -> EmailNotificationPreferences:
        """Create or update system-wide email notification preferences"""
        # Get existing preferences (should be only one record)
        prefs = self.get_system_preferences()
        
        if prefs:
            # Update existing
            prefs.vm_power_state = vm_power_state
            prefs.problem_alerts = problem_alerts
            prefs.backup_completion = backup_completion
            prefs.security_events = security_events
            prefs.vcenter_sync_failures = vcenter_sync_failures
            prefs.announcement_created = announcement_created
        else:
            # Create new (first time)
            prefs = EmailNotificationPreferences(
                vm_power_state=vm_power_state,
                problem_alerts=problem_alerts,
                backup_completion=backup_completion,
                security_events=security_events,
                vcenter_sync_failures=vcenter_sync_failures,
                announcement_created=announcement_created
            )
            self.db.add(prefs)
        
        self.db.commit()
        self.db.refresh(prefs)
        return prefs

