from sqlalchemy import Column, Integer, Boolean, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class UserHostPermissions(Base):
    """Local users için host function yetkileri (Console, Power, ISO, Snapshot)."""
    __tablename__ = "user_host_permissions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    console_permission = Column(Boolean, default=True, nullable=False)
    power_permission = Column(Boolean, default=False, nullable=False)
    iso_permission = Column(Boolean, default=False, nullable=False)
    snapshot_permission = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="host_permissions")

