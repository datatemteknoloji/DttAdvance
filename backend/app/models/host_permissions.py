from sqlalchemy import Column, Integer, Boolean, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class ADUserHostPermissions(Base):
    """AD kullanıcıları için host function yetkileri (Console, Power, ISO, Snapshot)."""
    __tablename__ = "ad_user_host_permissions"

    id = Column(Integer, primary_key=True, index=True)
    ad_user_id = Column(Integer, ForeignKey("ad_users.id", ondelete="CASCADE"), nullable=False, unique=True)
    console_permission = Column(Boolean, default=True, nullable=False)
    power_permission = Column(Boolean, default=False, nullable=False)
    iso_permission = Column(Boolean, default=False, nullable=False)
    snapshot_permission = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    ad_user = relationship("ADUser", back_populates="host_permissions")


class ADGroupHostPermissions(Base):
    """AD grupları için host function yetkileri (Console, Power, ISO, Snapshot)."""
    __tablename__ = "ad_group_host_permissions"

    id = Column(Integer, primary_key=True, index=True)
    ad_group_id = Column(Integer, ForeignKey("ad_groups.id", ondelete="CASCADE"), nullable=False, unique=True)
    console_permission = Column(Boolean, default=True, nullable=False)
    power_permission = Column(Boolean, default=False, nullable=False)
    iso_permission = Column(Boolean, default=False, nullable=False)
    snapshot_permission = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    ad_group = relationship("ADGroup", back_populates="host_permissions")


class LocalGroupHostPermissions(Base):
    """Local gruplar için host function yetkileri (Console, Power, ISO, Snapshot)."""

    __tablename__ = "local_group_host_permissions"

    id = Column(Integer, primary_key=True, index=True)
    local_group_id = Column(Integer, ForeignKey("local_groups.id", ondelete="CASCADE"), nullable=False, unique=True)
    console_permission = Column(Boolean, default=True, nullable=False)
    power_permission = Column(Boolean, default=False, nullable=False)
    iso_permission = Column(Boolean, default=False, nullable=False)
    snapshot_permission = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    local_group = relationship("LocalGroup", back_populates="host_permissions")

