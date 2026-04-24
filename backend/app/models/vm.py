from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON, Enum, Boolean, Index, Float, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from typing import Optional
import enum
from app.core.database import Base
from app.core.security import decrypt_secret


class PowerState(str, enum.Enum):
    POWERED_ON = "poweredOn"
    POWERED_OFF = "poweredOff"
    SUSPENDED = "suspended"
    UNKNOWN = "unknown"


class VM(Base):
    __tablename__ = "vms"
    
    id = Column(Integer, primary_key=True, index=True)
    vcenter_id = Column(Integer, ForeignKey("vcenters.id", ondelete="CASCADE"), nullable=False)
    vm_id = Column(String, nullable=False, index=True)  # VMware VM ID (unique with vcenter_id)
    name = Column(String, nullable=False, index=True)
    ip_address = Column(String, nullable=True)  # Deprecated - use encrypted_ip_address
    encrypted_ip_address = Column(String, nullable=True)  # Şifrelenmiş IP adresi
    power_state = Column(Enum(PowerState), default=PowerState.UNKNOWN)
    cpu_count = Column(Integer, default=0)
    memory_mb = Column(Integer, default=0)
    os_version = Column(String, nullable=True)
    tags = Column(JSON, default=list)  # VMware tags
    # Denormalized for indexed search (lowercase tag key/value tokens); kept in sync on write.
    tags_search_text = Column(Text, nullable=True)
    vm_metadata = Column(JSON, default=dict)  # Ek metadata (metadata is reserved in SQLAlchemy)
    disk_total_gb_cached = Column(Float, nullable=True)
    vm_tools_version_cached = Column(String(512), nullable=True)
    # Plaintext IP search/sort helpers (sync path); encrypted column remains source of truth.
    ip_search_text = Column(Text, nullable=True)
    ip_sort_key = Column(Text, nullable=True)
    summary_data = Column(JSON, nullable=True)  # VM özet bilgileri (summary page data)
    summary_data_generated_at = Column(DateTime(timezone=True), nullable=True)  # Summary data oluşturulma zamanı
    iso_mounted = Column(Boolean, default=False, nullable=False)  # ISO mount durumu
    iso_mounted_path = Column(String, nullable=True)  # ISO path'i (datastore path)
    iso_mounted_last_check = Column(DateTime(timezone=True), nullable=True)  # Son kontrol zamanı
    last_console_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # Son console açan kullanıcı
    last_console_access_time = Column(DateTime(timezone=True), nullable=True)  # Son console erişim zamanı
    last_sync = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Composite unique constraint: (vcenter_id, vm_id) must be unique
    __table_args__ = (
        Index('idx_vm_vcenter_vm_id_unique', 'vcenter_id', 'vm_id', unique=True),
        Index('idx_vm_vcenter_power_state', 'vcenter_id', 'power_state'),
        Index('idx_vm_vcenter_name', 'vcenter_id', 'name'),
    )
    
    # Relationships
    vcenter = relationship("VCenter", back_populates="vms")
    
    @property
    def get_ip_address(self) -> Optional[str]:
        """Şifrelenmiş IP adresini çöz"""
        if self.encrypted_ip_address:
            try:
                return decrypt_secret(self.encrypted_ip_address)
            except Exception as e:
                # Decrypt hatası durumunda eski IP adresini döndür (backward compatibility)
                from app.core.logging import get_logger
                logger = get_logger(__name__)
                logger.warning(f"Failed to decrypt IP address for VM {self.id}: {e}, using deprecated ip_address field")
                return self.ip_address
        return self.ip_address


class VMTag(Base):
    __tablename__ = "vm_tags"
    
    id = Column(Integer, primary_key=True, index=True)
    vm_id = Column(Integer, ForeignKey("vms.id"), nullable=False)
    tag_name = Column(String, nullable=False)
    tag_value = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

