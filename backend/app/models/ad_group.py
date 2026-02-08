from sqlalchemy import Column, Integer, String, Enum, DateTime, Boolean, Table, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from typing import Optional
import enum
from app.core.database import Base
from app.core.security import decrypt_secret


class ADGroupRole(str, enum.Enum):
    NONE = "none"
    ADMIN = "admin"
    CUSTOMER = "customer"


# Many-to-many relationship table
ad_group_members = Table(
    'ad_group_members',
    Base.metadata,
    Column('group_id', Integer, ForeignKey('ad_groups.id', ondelete='CASCADE'), primary_key=True),
    Column('user_id', Integer, ForeignKey('ad_users.id', ondelete='CASCADE'), primary_key=True),
)


class ADGroup(Base):
    __tablename__ = "ad_groups"
    
    id = Column(Integer, primary_key=True, index=True)
    group_name = Column(String, unique=True, index=True, nullable=True)  # Deprecated - use encrypted_group_name
    encrypted_group_name = Column(String, unique=True, index=True, nullable=True)  # Şifrelenmiş group name
    distinguished_name = Column(String, unique=True, index=True, nullable=True)  # Deprecated - use encrypted_distinguished_name
    encrypted_distinguished_name = Column(String, unique=True, index=True, nullable=True)  # Şifrelenmiş distinguished name
    sam_account_name = Column(String, nullable=True)  # Deprecated - use encrypted_sam_account_name
    encrypted_sam_account_name = Column(String, nullable=True)  # Şifrelenmiş SAM account name
    group_role = Column(Enum(ADGroupRole), default=ADGroupRole.NONE, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    
    # Many-to-many relationship with ADUser
    members = relationship(
        "ADUser",
        secondary=ad_group_members,
        back_populates="groups"
    )

    # Host targets (tags) assigned to this AD group
    host_targets = relationship(
        "ADGroupHostTarget",
        back_populates="ad_group",
        cascade="all, delete-orphan",
    )

    # Host permissions (Console, Power, ISO)
    host_permissions = relationship(
        "ADGroupHostPermissions",
        back_populates="ad_group",
        uselist=False,
        cascade="all, delete-orphan",
    )
    
    @property
    def get_group_name(self) -> Optional[str]:
        """Şifrelenmiş group name'i çöz"""
        if self.encrypted_group_name:
            return decrypt_secret(self.encrypted_group_name)
        return self.group_name
    
    @property
    def get_distinguished_name(self) -> Optional[str]:
        """Şifrelenmiş distinguished name'i çöz"""
        if self.encrypted_distinguished_name:
            return decrypt_secret(self.encrypted_distinguished_name)
        return self.distinguished_name
    
    @property
    def get_sam_account_name(self) -> Optional[str]:
        """Şifrelenmiş SAM account name'i çöz"""
        if self.encrypted_sam_account_name:
            return decrypt_secret(self.encrypted_sam_account_name)
        return self.sam_account_name

