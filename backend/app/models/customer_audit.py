from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class CustomerAuditLog(Base):
    __tablename__ = "customer_audit_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    action = Column(String, nullable=False, index=True)
    resource_type = Column(String, nullable=False)
    resource_id = Column(String, nullable=True)
    details = Column(JSON, default=dict, nullable=True)  # Deprecated - use encrypted_details
    encrypted_details = Column(Text, nullable=True)  # Şifrelenmiş details (JSON)
    ip_address = Column(String, nullable=True)  # Deprecated - use encrypted_ip_address
    encrypted_ip_address = Column(String, nullable=True)  # Şifrelenmiş IP adresi
    user_agent = Column(String, nullable=True)  # Deprecated - use encrypted_user_agent
    encrypted_user_agent = Column(String, nullable=True)  # Şifrelenmiş user agent
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    
    # Relationships
    user = relationship("User", foreign_keys=[user_id])

    def get_details(self):
        """Şifrelenmiş details'i çöz ve döndür"""
        if self.encrypted_details:
            from app.core.security import decrypt_json
            return decrypt_json(self.encrypted_details)
        return self.details or {}
    
    def get_ip_address(self):
        """Şifrelenmiş IP adresini çöz ve döndür"""
        if self.encrypted_ip_address:
            from app.core.security import decrypt_secret
            return decrypt_secret(self.encrypted_ip_address)
        return self.ip_address
    
    def get_user_agent(self):
        """Şifrelenmiş user agent'i çöz ve döndür"""
        if self.encrypted_user_agent:
            from app.core.security import decrypt_secret
            return decrypt_secret(self.encrypted_user_agent)
        return self.user_agent


