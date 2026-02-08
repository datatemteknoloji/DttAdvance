from sqlalchemy import Column, Integer, String, Boolean, DateTime
from sqlalchemy.sql import func
from app.core.database import Base


class ADConfig(Base):
    __tablename__ = "ad_config"
    
    id = Column(Integer, primary_key=True, index=True)
    domain = Column(String, nullable=False)
    server = Column(String, nullable=False)  # AD server IP or hostname
    port = Column(Integer, default=389)  # LDAP port
    base_dn = Column(String, nullable=False)  # Base DN for LDAP search
    bind_username = Column(String, nullable=False)  # Service account username
    bind_password = Column(String, nullable=False)  # Encrypted password
    use_ssl = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())



