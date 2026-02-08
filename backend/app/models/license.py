"""
License Model
License system için lisans bilgilerini saklar
"""
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, Index
from sqlalchemy.sql import func
from app.core.database import Base


class License(Base):
    __tablename__ = "licenses"
    
    id = Column(Integer, primary_key=True, index=True)
    license_key_hash = Column(String(64), unique=True, nullable=False, index=True)  # SHA256 hash of license_id
    license_data = Column(Text, nullable=False)  # Encrypted JSON (encrypted with Fernet)
    customer_name = Column(Text, nullable=False)  # Encrypted customer name
    license_type = Column(String(50), nullable=False)  # trial/standard/enterprise
    subscription_period = Column(String(50), nullable=False)  # monthly/yearly
    issued_at = Column(DateTime(timezone=True), nullable=False)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    grace_period_days = Column(Integer, nullable=False, default=30)  # Grace period after expiration
    is_active = Column(Boolean, default=True, nullable=False)
    activated_at = Column(DateTime(timezone=True), nullable=True)
    last_validated_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    
    # Index for active licenses
    __table_args__ = (
        Index('idx_licenses_active', 'is_active'),
    )
    
    def __repr__(self):
        return f"<License(id={self.id}, license_type={self.license_type}, active={self.is_active}, expires_at={self.expires_at})>"

