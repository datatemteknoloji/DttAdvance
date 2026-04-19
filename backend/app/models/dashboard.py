from sqlalchemy import Column, Integer, Float, String, DateTime, ForeignKey, Index, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class VCenterSummary(Base):
    """vCenter özetleri (CPU/Memory/Storage/VM/Host)"""
    __tablename__ = "vcenter_summaries"
    
    id = Column(Integer, primary_key=True, index=True)
    vcenter_id = Column(Integer, ForeignKey("vcenters.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    
    # CPU bilgileri
    cpu_total_ghz = Column(Float, nullable=True)
    cpu_used_ghz = Column(Float, nullable=True)
    cpu_free_ghz = Column(Float, nullable=True)
    
    # Memory bilgileri
    memory_total_gb = Column(Float, nullable=True)
    memory_used_gb = Column(Float, nullable=True)
    memory_free_gb = Column(Float, nullable=True)
    
    # Storage bilgileri
    storage_total_tb = Column(Float, nullable=True)
    storage_used_tb = Column(Float, nullable=True)
    storage_free_tb = Column(Float, nullable=True)
    
    # VM sayıları
    vms_total = Column(Integer, default=0)
    vms_powered_on = Column(Integer, default=0)
    vms_powered_off = Column(Integer, default=0)
    vms_suspended = Column(Integer, default=0)
    
    # Host sayıları
    hosts_total = Column(Integer, default=0)
    hosts_connected = Column(Integer, default=0)
    hosts_disconnected = Column(Integer, default=0)
    hosts_maintenance = Column(Integer, default=0)
    # ESXi host power breakdown + per-host names (from live vCenter summary)
    hosts_inventory = Column(JSON, nullable=True)
    
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), index=True)
    
    # Relationships
    vcenter = relationship("VCenter", foreign_keys=[vcenter_id])


class VCenterAlarmCount(Base):
    """vCenter alarm sayıları"""
    __tablename__ = "vcenter_alarm_counts"
    
    id = Column(Integer, primary_key=True, index=True)
    vcenter_id = Column(Integer, ForeignKey("vcenters.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    
    critical_count = Column(Integer, default=0)
    warning_count = Column(Integer, default=0)
    info_count = Column(Integer, default=0)
    
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), index=True)
    
    # Relationships
    vcenter = relationship("VCenter", foreign_keys=[vcenter_id])


class VMPerformanceMetric(Base):
    """VM performans metrikleri (top N VM'ler)"""
    __tablename__ = "vm_performance_metrics"
    
    id = Column(Integer, primary_key=True, index=True)
    vm_id = Column(Integer, ForeignKey("vms.id", ondelete="CASCADE"), nullable=False, index=True)
    vcenter_id = Column(Integer, ForeignKey("vcenters.id", ondelete="CASCADE"), nullable=False, index=True)
    
    hours = Column(Integer, nullable=False, index=True)  # 1 veya 24
    
    cpu_percent = Column(Float, nullable=True)
    memory_percent = Column(Float, nullable=True)
    network_mbps = Column(Float, nullable=True)
    total_score = Column(Float, nullable=True, index=True)
    
    calculated_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    
    # Relationships
    vm = relationship("VM", foreign_keys=[vm_id])
    vcenter = relationship("VCenter", foreign_keys=[vcenter_id])
    
    # Index for faster queries
    __table_args__ = (
        Index('idx_vm_perf_vcenter_hours', 'vcenter_id', 'hours', 'calculated_at'),
    )


class VMTopTalker(Base):
    """En çok kaynak kullanan VM'ler (top N)"""
    __tablename__ = "vm_top_talkers"
    
    id = Column(Integer, primary_key=True, index=True)
    vm_id = Column(Integer, ForeignKey("vms.id", ondelete="CASCADE"), nullable=False, index=True)
    vcenter_id = Column(Integer, ForeignKey("vcenters.id", ondelete="CASCADE"), nullable=False, index=True)
    
    # CPU metrikleri
    cpu_usage_mhz = Column(Float, nullable=True)
    cpu_allocated_mhz = Column(Float, nullable=True)
    cpu_percent = Column(Float, nullable=True)
    
    # Memory metrikleri
    memory_usage_mb = Column(Float, nullable=True)
    memory_allocated_mb = Column(Float, nullable=True)
    memory_percent = Column(Float, nullable=True)
    
    # Disk metrikleri
    disk_usage_gb = Column(Float, nullable=True)
    disk_allocated_gb = Column(Float, nullable=True)
    disk_percent = Column(Float, nullable=True)
    
    # Network metrikleri
    network_received_mbps = Column(Float, nullable=True)
    network_transmitted_mbps = Column(Float, nullable=True)
    
    # Toplam skor
    total_score = Column(Float, nullable=True, index=True)
    
    calculated_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    
    # Relationships
    vm = relationship("VM", foreign_keys=[vm_id])
    vcenter = relationship("VCenter", foreign_keys=[vcenter_id])
    
    # Index for faster queries
    __table_args__ = (
        Index('idx_top_talker_score', 'total_score', 'calculated_at'),
    )

