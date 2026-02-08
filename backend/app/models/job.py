from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Enum, JSON, Boolean
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum
from app.core.database import Base


class JobType(str, enum.Enum):
    # NODE_EXPORTER_CHECK removed - feature no longer supported
    HIGH_CPU_MEMORY_REPORT = "high_cpu_memory_report"
    CUSTOM = "custom"


class JobStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    RUNNING = "running"
    FAILED = "failed"


class ScheduledJob(Base):
    __tablename__ = "scheduled_jobs"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    job_type = Column(Enum(JobType, native_enum=False, length=50), nullable=False)
    script_id = Column(Integer, nullable=True)  # For custom jobs (Ansible removed - kept for backward compatibility)
    schedule_cron = Column(String, nullable=True)  # Cron expression (e.g., "0 0 * * 0" for weekly)
    is_active = Column(Boolean, default=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    last_run_status = Column(Enum(JobStatus, native_enum=False, length=50), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # For job-specific configuration
    config = Column(JSON, nullable=True)  # e.g., {"cpu_threshold": 80, "memory_threshold": 80}
    
    # Relationships
    # AnsibleScript relationship removed - Ansible execution feature removed

