from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Enum, JSON, Boolean
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum
from app.core.database import Base


class ProblemType(str, enum.Enum):
    # NODE_EXPORTER_NOT_INSTALLED removed - feature no longer supported
    HIGH_CPU_USAGE = "high_cpu_usage"
    HIGH_MEMORY_USAGE = "high_memory_usage"
    VM_POWERED_OFF = "vm_powered_off"
    NO_IP_ADDRESS = "no_ip_address"


class ProblemStatus(str, enum.Enum):
    ACTIVE = "active"
    RESOLVED = "resolved"
    ACKNOWLEDGED = "acknowledged"


class SystemProblem(Base):
    __tablename__ = "system_problems"
    
    id = Column(Integer, primary_key=True, index=True)
    problem_type = Column(Enum(ProblemType, native_enum=False, length=50), nullable=False)
    vm_id = Column(Integer, ForeignKey("vms.id"), nullable=True)  # Nullable for system-wide problems
    severity = Column(String, nullable=False, default="medium")  # low, medium, high, critical
    status = Column(Enum(ProblemStatus, native_enum=False, length=50), default=ProblemStatus.ACTIVE)
    description = Column(Text, nullable=True)
    problem_metadata = Column(JSON, nullable=True)  # Additional problem-specific data
    acknowledged_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    vm = relationship("VM", foreign_keys=[vm_id])

