"""
IAM Settings Model
Global settings for Identity and Access Management
"""
from sqlalchemy import Column, Integer, String, Boolean, Text
from app.core.database import Base


class IAMSettings(Base):
    __tablename__ = "iam_settings"
    
    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(255), unique=True, nullable=False, index=True)
    value = Column(Text, nullable=True)
    value_type = Column(String(50), nullable=False, default="string")  # string, boolean, integer, json
    description = Column(Text, nullable=True)
    
    def get_typed_value(self):
        """Get value with correct type"""
        if self.value is None:
            return None
        
        if self.value_type == "boolean":
            return self.value.lower() in ("true", "1", "yes", "on")
        elif self.value_type == "integer":
            try:
                return int(self.value)
            except (ValueError, TypeError):
                return None
        elif self.value_type == "json":
            import json
            try:
                return json.loads(self.value)
            except (ValueError, TypeError):
                return None
        else:  # string or default
            return self.value
    
    def set_typed_value(self, value):
        """Set value from any type"""
        if value is None:
            self.value = None
        elif isinstance(value, bool):
            self.value_type = "boolean"
            self.value = "true" if value else "false"
        elif isinstance(value, int):
            self.value_type = "integer"
            self.value = str(value)
        elif isinstance(value, (dict, list)):
            import json
            self.value_type = "json"
            self.value = json.dumps(value)
        else:
            self.value_type = "string"
            self.value = str(value)




