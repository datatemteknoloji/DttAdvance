from sqlalchemy.orm import Session
from sqlalchemy import or_, cast, String, func
from typing import List, Optional
from datetime import datetime
from app.models.audit import AuditLog
from app.models.user import User, UserRole


class AuditRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(
        self,
        skip: int = 0,
        limit: int = 100,
        user_id: Optional[int] = None,
        action: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        user_role: Optional[str] = None,
        username_search: Optional[str] = None,
        details_search: Optional[str] = None,
    ) -> List[AuditLog]:
        # Use outer join to include logs with NULL user_id (AD users)
        query = self.db.query(AuditLog).outerjoin(User, AuditLog.user_id == User.id)
        
        if user_id:
            query = query.filter(AuditLog.user_id == user_id)
        if action:
            query = query.filter(AuditLog.action == action)
        if start_date:
            query = query.filter(AuditLog.timestamp >= start_date)
        if end_date:
            query = query.filter(AuditLog.timestamp <= end_date)
        if user_role:
            # Filter by user role - handle NULL user_id (AD users)
            try:
                role_enum = UserRole(user_role.upper())
                if role_enum == UserRole.ADMIN:
                    # Admin: users with ADMIN role OR AD users (user_id is NULL)
                    from app.repositories.ad_repository import ADUserRepository
                    ad_repo = ADUserRepository(self.db)
                    from app.models.ad_user import ADUserRole
                    admin_ad_user_ids = [u.id + 1000000 for u in ad_repo.get_all() if u.user_role.value == 'admin']
                    query = query.filter(
                        (User.role == role_enum) | 
                        (AuditLog.user_id.in_(admin_ad_user_ids)) |
                        (AuditLog.user_id.is_(None))
                    )
                elif role_enum == UserRole.CUSTOMER:
                    # Customer: users with CUSTOMER role OR AD users with customer role
                    # AD kullanıcıları için user_id NULL olabilir, bu durumda details'ten username alıp AD tablosunda kontrol et
                    from app.repositories.ad_repository import ADUserRepository
                    ad_repo = ADUserRepository(self.db)
                    customer_ad_users = [u for u in ad_repo.get_all() if u.user_role.value == 'customer']
                    customer_ad_user_ids = [u.id + 1000000 for u in customer_ad_users]
                    customer_usernames = [u.username.lower() for u in customer_ad_users]
                    
                    # Customer filter: normal users with CUSTOMER role OR AD users with customer role (by ID or by username in details)
                    conditions = [User.role == role_enum]
                    if customer_ad_user_ids:
                        conditions.append(AuditLog.user_id.in_(customer_ad_user_ids))
                    # For NULL user_id logs, check if username in details matches customer AD users
                    if customer_usernames:
                        # Use OR condition for multiple usernames
                        username_conditions = []
                        for username in customer_usernames:
                            username_conditions.append(
                                func.lower(AuditLog.details['username'].astext) == username
                            )
                        if username_conditions:
                            conditions.append(
                                AuditLog.user_id.is_(None) & or_(*username_conditions)
                            )
                    query = query.filter(or_(*conditions))
            except ValueError:
                # Invalid role, ignore filter
                pass
        if username_search:
            # Search in username from User table or details
            query = query.filter(
                (User.username.ilike(f'%{username_search}%')) |
                (AuditLog.details['username'].astext.ilike(f'%{username_search}%'))
            )
        if details_search:
            # Search in details JSON
            from sqlalchemy import cast, String
            query = query.filter(
                cast(AuditLog.details, String).ilike(f'%{details_search}%')
            )
        
        return query.order_by(AuditLog.timestamp.desc()).offset(skip).limit(limit).all()
    
    def get_by_id(self, log_id: int) -> Optional[AuditLog]:
        return self.db.query(AuditLog).filter(AuditLog.id == log_id).first()
    
    def create(self, audit_log: AuditLog) -> AuditLog:
        self.db.add(audit_log)
        self.db.commit()
        self.db.refresh(audit_log)
        return audit_log





