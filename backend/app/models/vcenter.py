from sqlalchemy import Column, Integer, String, DateTime, Boolean, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class VCenter(Base):
    __tablename__ = "vcenters"
    
    id = Column(Integer, primary_key=True, index=True)
    environment_name = Column(String, nullable=False, index=True)
    vcenter_name = Column(String, nullable=True)  # VMware'den alınan gerçek vCenter adı
    hostname = Column(String, nullable=False)  # IP veya FQDN olabilir
    connection_ip = Column(String, nullable=True)  # Metadata: hostname IP ise buraya, FQDN ise resolve edilen IP
    port = Column(Integer, default=443)
    username = Column(String, nullable=False)
    encrypted_password = Column(String, nullable=False)  # Fernet ile şifrelenmiş
    iso_path = Column(String, nullable=True)  # ISO dosyalarının upload edileceği path
    is_active = Column(Boolean, default=True)
    last_sync = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Unique constraint: aynı hostname tekrar edemez
    __table_args__ = (
        Index('idx_vcenter_hostname_unique', 'hostname', unique=True),
    )
    
    # Relationships
    vms = relationship("VM", back_populates="vcenter", cascade="all, delete-orphan")










