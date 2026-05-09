from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)  # AD kullanıcıları için None olabilir
    action = Column(String, nullable=False, index=True)  # login, vm_power_on, etc.
    resource_type = Column(String, nullable=False)  # vm, vcenter, script, etc.
    resource_id = Column(String, nullable=True)
    details = Column(JSON, default=dict, nullable=True)  # Detaylı bilgiler JSON formatında (deprecated - use encrypted_details)
    encrypted_details = Column(Text, nullable=True)  # Şifrelenmiş details (JSON)
    ip_address = Column(String, nullable=True)  # Deprecated - use encrypted_ip_address
    encrypted_ip_address = Column(String, nullable=True)  # Şifrelenmiş IP adresi
    user_agent = Column(String, nullable=True)  # Deprecated - use encrypted_user_agent
    encrypted_user_agent = Column(String, nullable=True)  # Şifrelenmiş user agent
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    
    # Relationships
    user = relationship("User", back_populates="audit_logs")

    def get_details(self):
        """
        Okuma politikası: önce `encrypted_details`; çözüm başarısızsa veya yoksa legacy `details`.
        Yeni yazımlar yalnızca şifreli alanı doldurur.
        """
        if self.encrypted_details:
            from app.core.security import try_decrypt_json
            decrypted = try_decrypt_json(self.encrypted_details)
            if decrypted is not None:
                return decrypted
        return self.details or {}
    
    def get_ip_address(self):
        if self.encrypted_ip_address:
            from app.core.security import try_decrypt_secret
            decrypted = try_decrypt_secret(self.encrypted_ip_address)
            if decrypted is not None:
                return decrypted
        return self.ip_address
    
    def get_user_agent(self):
        if self.encrypted_user_agent:
            from app.core.security import try_decrypt_secret
            decrypted = try_decrypt_secret(self.encrypted_user_agent)
            if decrypted is not None:
                return decrypted
        return self.user_agent









