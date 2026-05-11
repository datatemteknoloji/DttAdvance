from sqlalchemy import Column, Integer, String, Boolean, Enum, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from typing import Optional
import enum
from datetime import datetime, timezone
from app.core.database import Base
from app.core.security import decrypt_secret


class UserRole(str, enum.Enum):
    NONE = "NONE"
    ADMIN = "ADMIN"
    CUSTOMER = "CUSTOMER"


class UserType(str, enum.Enum):
    ROOT = "ROOT"
    LOCAL = "LOCAL"
    AD = "AD"  # Metadata-only; actual AD users remain in ad_users table


class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=True)  # Deprecated - use encrypted_email
    encrypted_email = Column(String, nullable=True)  # Şifrelenmiş email
    hashed_password = Column(String, nullable=False)
    role = Column(Enum(UserRole), default=UserRole.CUSTOMER, nullable=False)
    user_type = Column(Enum(UserType), default=UserType.LOCAL, nullable=False)
    is_active = Column(Boolean, default=True)
    is_unlimited_access = Column(Boolean, nullable=False, default=False, server_default="false")
    access_expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    customer_id = Column(String, nullable=True)  # Customer için tag eşleştirme
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    audit_logs = relationship("AuditLog", back_populates="user")
    host_targets = relationship(
        "UserHostTarget",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    host_target_exclusions = relationship(
        "UserHostTargetExclusion",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    host_permissions = relationship(
        "UserHostPermissions",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    local_groups = relationship(
        "LocalGroup",
        secondary="local_group_members",
        back_populates="users",
    )
    
    @property
    def get_email(self) -> Optional[str]:
        """Şifrelenmiş email'i çöz"""
        if self.encrypted_email:
            return decrypt_secret(self.encrypted_email)
        return self.email

    @property
    def is_access_expired(self) -> bool:
        """Return True when local user access period is over."""
        if self.user_type != UserType.LOCAL:
            return False
        if self.is_unlimited_access:
            return False
        if not self.access_expires_at:
            return False
        return datetime.now(timezone.utc) >= self.access_expires_at










