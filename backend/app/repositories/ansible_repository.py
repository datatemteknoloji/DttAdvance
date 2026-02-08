from sqlalchemy.orm import Session
from typing import List, Optional
from app.models.ansible import AnsibleScript, AnsibleExecution
from app.core.security import encrypt_secret


class AnsibleScriptRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(self) -> List[AnsibleScript]:
        return self.db.query(AnsibleScript).all()
    
    def get_by_id(self, script_id: int) -> Optional[AnsibleScript]:
        return self.db.query(AnsibleScript).filter(AnsibleScript.id == script_id).first()
    
    def create(self, script: AnsibleScript) -> AnsibleScript:
        self.db.add(script)
        self.db.commit()
        self.db.refresh(script)
        return script
    
    def update(self, script: AnsibleScript) -> AnsibleScript:
        self.db.commit()
        self.db.refresh(script)
        return script
    
    def delete(self, script_id: int) -> bool:
        script = self.get_by_id(script_id)
        if script:
            self.db.delete(script)
            self.db.commit()
            return True
        return False


class AnsibleExecutionRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(self, skip: int = 0, limit: int = 100) -> List[AnsibleExecution]:
        return self.db.query(AnsibleExecution).order_by(AnsibleExecution.created_at.desc()).offset(skip).limit(limit).all()
    
    def get_by_id(self, execution_id: int) -> Optional[AnsibleExecution]:
        return self.db.query(AnsibleExecution).filter(AnsibleExecution.id == execution_id).first()
    
    def create(self, execution: AnsibleExecution) -> AnsibleExecution:
        # Output ve error'u şifrele
        if execution.output and not execution.encrypted_output:
            execution.encrypted_output = encrypt_secret(execution.output)
            execution.output = None
        if execution.error and not execution.encrypted_error:
            execution.encrypted_error = encrypt_secret(execution.error)
            execution.error = None
        self.db.add(execution)
        self.db.commit()
        self.db.refresh(execution)
        return execution
    
    def update(self, execution: AnsibleExecution) -> AnsibleExecution:
        # Output ve error'u şifrele (güncellenmişse)
        if execution.output and not execution.encrypted_output:
            execution.encrypted_output = encrypt_secret(execution.output)
            execution.output = None
        if execution.error and not execution.encrypted_error:
            execution.encrypted_error = encrypt_secret(execution.error)
            execution.error = None
        self.db.commit()
        self.db.refresh(execution)
        return execution

    def append_output(self, execution: AnsibleExecution, log_line: str) -> AnsibleExecution:
        """Append log line to execution output"""
        if log_line is None:
            return execution
        # Mevcut output'u al (decrypt edilmiş)
        existing = execution.get_output or ""
        new_output = f"{existing}{log_line}"
        # Şifrele ve kaydet
        execution.encrypted_output = encrypt_secret(new_output)
        execution.output = None
        self.db.commit()
        self.db.refresh(execution)
        return execution






