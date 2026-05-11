"""Local kullanıcı: gruptan gelen host target ismini kullanıcı bazında devre dışı bırakma (grup kaydı değişmez)."""

from sqlalchemy import Column, Integer, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class UserHostTargetExclusion(Base):
    __tablename__ = "user_host_target_exclusions"
    __table_args__ = (
        UniqueConstraint("user_id", "host_target_id", name="uq_user_host_target_exclusion_user_target"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    host_target_id = Column(Integer, ForeignKey("host_targets.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="host_target_exclusions")
    host_target = relationship("HostTarget")
