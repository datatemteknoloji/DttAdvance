from sqlalchemy import Column, Integer, String, DateTime, Table, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


local_group_members = Table(
    "local_group_members",
    Base.metadata,
    Column("local_group_id", Integer, ForeignKey("local_groups.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


class LocalGroup(Base):
    __tablename__ = "local_groups"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    description = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    users = relationship(
        "User",
        secondary=local_group_members,
        back_populates="local_groups",
    )

    host_targets = relationship(
        "LocalGroupHostTarget",
        back_populates="local_group",
        cascade="all, delete-orphan",
    )

    host_permissions = relationship(
        "LocalGroupHostPermissions",
        back_populates="local_group",
        uselist=False,
        cascade="all, delete-orphan",
    )
