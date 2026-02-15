from sqlalchemy.orm import Session
from typing import List, Optional, Dict, Any
from datetime import datetime
from app.models.problem import SystemProblem, ProblemType, ProblemStatus
from app.models.vm import VM
from app.services.email_service import EmailService
from app.core.logging import get_logger
import asyncio

logger = get_logger(__name__)


class ProblemService:
    def __init__(self, db: Session):
        self.db = db
    
    async def check_and_create_problems(self) -> List[SystemProblem]:
        """Tüm VM'leri kontrol et ve problemleri oluştur"""
        from app.repositories.vm_repository import VMRepository
        
        vm_repo = VMRepository(self.db)
        vms = vm_repo.get_all(user=None)  # Get all VMs for problem checking
        
        problems = []
        
        for vm in vms:
            # Node-exporter check removed - feature no longer supported
            
            # Check for no IP address
            if vm.power_state.value == 'poweredOn' and (not vm.ip_address or vm.ip_address.strip() == ''):
                from sqlalchemy import cast, String
                existing = self.db.query(SystemProblem).filter(
                    SystemProblem.vm_id == vm.id,
                    SystemProblem.problem_type == ProblemType.NO_IP_ADDRESS.value,
                    cast(SystemProblem.status, String) == "active",  # Cast to string to bypass enum binding
                ).first()
                
                if not existing:
                    problem = SystemProblem(
                        problem_type=ProblemType.NO_IP_ADDRESS,
                        vm_id=vm.id,
                        severity="high",
                        status=ProblemStatus.ACTIVE,
                        description=f"VM {vm.name} Power On durumunda ancak IP adresi yok.",
                        problem_metadata={"vm_name": vm.name},
                    )
                    self.db.add(problem)
                    problems.append(problem)
                    
                    # E-posta bildirimi gönder (high severity)
                    try:
                        email_service = EmailService(self.db)
                        email_service.send_notification_email(
                            notification_type="problem_alerts",
                            context={
                                "problem_id": problem.id,
                                "problem_type": problem.problem_type.value,
                                "severity": problem.severity,
                                "vm_name": vm.name,
                                "vm_id": vm.id,
                                "description": problem.description,
                                "created_at": problem.created_at.isoformat() if problem.created_at else None
                            }
                        )
                    except Exception as e:
                        logger.error(f"Failed to send problem alert email notification: {e}", exc_info=True)
            
            # Check for powered off VMs (optional - might be intentional)
            # We'll skip this for now
        
        self.db.commit()
        
        # Resolve problems that are no longer valid
        await self.resolve_obsolete_problems()
        
        return problems
    
    async def resolve_obsolete_problems(self):
        """Artık geçerli olmayan problemleri çöz"""
        from sqlalchemy import cast, String
        # Cast to string to bypass SQLAlchemy enum binding
        active_problems = self.db.query(SystemProblem).filter(
            cast(SystemProblem.status, String) == "active"
        ).all()
        
        for problem in active_problems:
            if problem.vm_id:
                vm = self.db.query(VM).filter(VM.id == problem.vm_id).first()
                if not vm:
                    # VM deleted, resolve problem
                    problem.status = ProblemStatus.RESOLVED
                    problem.resolved_at = datetime.utcnow()
                    continue
                
                # Node-exporter check removed - feature no longer supported
                # Auto-resolve any existing NODE_EXPORTER_NOT_INSTALLED problems (if any exist in DB)
                # Note: ProblemType.NODE_EXPORTER_NOT_INSTALLED no longer exists, but we check by string value
                if hasattr(problem.problem_type, 'value') and problem.problem_type.value == 'node_exporter_not_installed':
                    problem.status = ProblemStatus.RESOLVED
                    problem.resolved_at = datetime.utcnow()
                
                elif problem.problem_type == ProblemType.NO_IP_ADDRESS:
                    if vm.ip_address and vm.ip_address.strip() != '':
                        problem.status = ProblemStatus.RESOLVED
                        problem.resolved_at = datetime.utcnow()
        
        self.db.commit()
    
    def get_active_problems(self, limit: int = 100) -> List[SystemProblem]:
        """Aktif problemleri getir"""
        from sqlalchemy.exc import ProgrammingError, OperationalError, DataError
        from sqlalchemy import text, cast, String
        
        try:
            # SQLAlchemy enum binding sorunları için: enum column'u string'e cast edip string literal ile karşılaştır
            # Bu şekilde SQLAlchemy'nin enum binding'i bypass edilir
            return self.db.query(SystemProblem).filter(
                cast(SystemProblem.status, String) == "active"
            ).order_by(SystemProblem.created_at.desc()).limit(limit).all()
        except (ProgrammingError, OperationalError) as e:
            # Handle missing table errors (e.g., during migration)
            error_str = str(e).lower()
            if "does not exist" in error_str or "relation" in error_str and "does not exist" in error_str:
                logger.warning(f"get_active_problems: system_problems table missing (likely during migration): {e}")
                return []  # Return empty list if table is missing
            raise
        except DataError as e:
            # Handle enum value mismatch errors (e.g., during migration or fresh install)
            error_str = str(e).lower()
            if "invalid input value for enum" in error_str or "invalidtextrepresentation" in error_str:
                logger.warning(f"get_active_problems: enum value mismatch (likely during migration or fresh install): {e}")
                self.db.rollback()
                return []  # Return empty list if enum mismatch
            raise
    
    def acknowledge_problem(self, problem_id: int, user_id: int) -> Optional[SystemProblem]:
        """Problemi onayla"""
        problem = self.db.query(SystemProblem).filter(SystemProblem.id == problem_id).first()
        if not problem:
            return None
        
        problem.status = ProblemStatus.ACKNOWLEDGED
        problem.acknowledged_by = user_id
        problem.acknowledged_at = datetime.utcnow()
        self.db.commit()
        return problem

