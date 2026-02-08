from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, JSON, Boolean
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import ENUM as PG_ENUM
from typing import Optional
import enum
from app.core.database import Base
from app.core.security import decrypt_secret


class ExecutionStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ScriptType(str, enum.Enum):
    PLAYBOOK = "playbook"
    PYTHON = "python"
    BASH = "bash"


class AnsibleScript(Base):
    __tablename__ = "ansible_scripts"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    script_type = Column(String, default="playbook", nullable=False)  # playbook, python, bash
    file_name = Column(String, nullable=True, unique=True)  # Kaynak dosya adı (templates altında)
    playbook_content = Column(Text, nullable=False)  # Script içeriği (playbook, python veya bash)
    requires_root = Column(Boolean, default=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    executions = relationship("AnsibleExecution", back_populates="script")


class AnsibleExecution(Base):
    __tablename__ = "ansible_executions"
    
    id = Column(Integer, primary_key=True, index=True)
    script_id = Column(Integer, ForeignKey("ansible_scripts.id"), nullable=True)  # Nullable for node-exporter install
    executed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_vms = Column(JSON, nullable=False)  # VM ID listesi
    become_user = Column(String, nullable=True)  # Customer için username
    become_password = Column(String, nullable=True)  # Şifrelenmiş
    status = Column(PG_ENUM(ExecutionStatus, name='executionstatus', create_type=False, values_callable=lambda x: [e.value for e in ExecutionStatus]), default=ExecutionStatus.PENDING)
    output = Column(Text, nullable=True)  # Deprecated - use encrypted_output
    encrypted_output = Column(Text, nullable=True)  # Şifrelenmiş Ansible output
    error = Column(Text, nullable=True)  # Deprecated - use encrypted_error
    encrypted_error = Column(Text, nullable=True)  # Şifrelenmiş Ansible error
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    script = relationship("AnsibleScript", back_populates="executions")
    
    @property
    def get_output(self) -> Optional[str]:
        """Şifrelenmiş output'u çöz"""
        if self.encrypted_output:
            return decrypt_secret(self.encrypted_output)
        return self.output
    
    @property
    def get_error(self) -> Optional[str]:
        """Şifrelenmiş error'u çöz"""
        if self.encrypted_error:
            return decrypt_secret(self.encrypted_error)
        return self.error

