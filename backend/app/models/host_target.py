from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class HostTarget(Base):
    """VMware tag'lerinden türetilen, host erişim kısıtlaması için kullanılan hedef etiketi."""
    __tablename__ = "host_targets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships (back_populates ADUser/ADGroup tarafında tanımlanacak)


class ADUserHostTarget(Base):
    """AD kullanıcıları için host target (tag) eşlemesi."""
    __tablename__ = "ad_user_host_targets"

    id = Column(Integer, primary_key=True, index=True)
    ad_user_id = Column(Integer, ForeignKey("ad_users.id", ondelete="CASCADE"), nullable=False)
    host_target_id = Column(Integer, ForeignKey("host_targets.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    ad_user = relationship("ADUser", back_populates="host_targets")
    host_target = relationship("HostTarget")


class ADGroupHostTarget(Base):
    """AD grupları için host target (tag) eşlemesi."""
    __tablename__ = "ad_group_host_targets"

    id = Column(Integer, primary_key=True, index=True)
    ad_group_id = Column(Integer, ForeignKey("ad_groups.id", ondelete="CASCADE"), nullable=False)
    host_target_id = Column(Integer, ForeignKey("host_targets.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    ad_group = relationship("ADGroup", back_populates="host_targets")
    host_target = relationship("HostTarget")


class LocalGroupHostTarget(Base):
    """Local gruplar için host target (tag) eşlemesi."""

    __tablename__ = "local_group_host_targets"

    id = Column(Integer, primary_key=True, index=True)
    local_group_id = Column(Integer, ForeignKey("local_groups.id", ondelete="CASCADE"), nullable=False)
    host_target_id = Column(Integer, ForeignKey("host_targets.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    local_group = relationship("LocalGroup", back_populates="host_targets")
    host_target = relationship("HostTarget")






