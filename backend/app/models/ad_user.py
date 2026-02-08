from sqlalchemy import Column, Integer, String, Enum, DateTime, Boolean
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from typing import Optional
import enum
from app.core.database import Base
from app.core.security import decrypt_secret


class ADUserRole(str, enum.Enum):
    NONE = "none"
    ADMIN = "admin"
    CUSTOMER = "customer"


class ADUser(Base):
    __tablename__ = "ad_users"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, nullable=True)  # Deprecated - use encrypted_email
    encrypted_email = Column(String, nullable=True)  # Şifrelenmiş email
    display_name = Column(String, nullable=True)  # Deprecated - use encrypted_display_name
    encrypted_display_name = Column(String, nullable=True)  # Şifrelenmiş display name
    distinguished_name = Column(String, nullable=True)  # Deprecated - use encrypted_distinguished_name
    encrypted_distinguished_name = Column(String, nullable=True)  # Şifrelenmiş distinguished name
    sam_account_name = Column(String, nullable=True)  # Deprecated - use encrypted_sam_account_name
    encrypted_sam_account_name = Column(String, nullable=True)  # Şifrelenmiş SAM account name
    user_principal_name = Column(String, nullable=True)  # Deprecated - use encrypted_user_principal_name
    encrypted_user_principal_name = Column(String, nullable=True)  # Şifrelenmiş user principal name
    user_role = Column(Enum(ADUserRole), default=ADUserRole.NONE, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    
    # Many-to-many relationship with ADGroup
    groups = relationship(
        "ADGroup",
        secondary="ad_group_members",
        back_populates="members"
    )

    # Host targets (tags) assigned directly to this AD user
    host_targets = relationship(
        "ADUserHostTarget",
        back_populates="ad_user",
        cascade="all, delete-orphan",
    )

    # Host permissions (Console, Power, ISO)
    host_permissions = relationship(
        "ADUserHostPermissions",
        back_populates="ad_user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    @property
    def get_email(self) -> Optional[str]:
        """Şifrelenmiş email'i çöz"""
        if self.encrypted_email:
            return decrypt_secret(self.encrypted_email)
        return self.email
    
    @property
    def get_display_name(self) -> Optional[str]:
        """Şifrelenmiş display name'i çöz"""
        if self.encrypted_display_name:
            return decrypt_secret(self.encrypted_display_name)
        return self.display_name
    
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
    
    @property
    def get_user_principal_name(self) -> Optional[str]:
        """Şifrelenmiş user principal name'i çöz"""
        if self.encrypted_user_principal_name:
            return decrypt_secret(self.encrypted_user_principal_name)
        return self.user_principal_name



