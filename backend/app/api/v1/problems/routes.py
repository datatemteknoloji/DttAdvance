from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin
from app.models.user import User
from app.models.problem import SystemProblem, ProblemType, ProblemStatus
from app.services.problem_service import ProblemService
from app.core.audit import AuditService
from app.core.logging import get_logger
import os

router = APIRouter()
logger = get_logger(__name__)


class ProblemResponse(BaseModel):
    id: int
    problem_type: str
    vm_id: Optional[int]
    severity: str
    status: str
    description: Optional[str]
    metadata: Optional[dict]
    created_at: str
    
    class Config:
        from_attributes = True


class AcknowledgeRequest(BaseModel):
    problem_id: int


@router.get("/problems", response_model=List[ProblemResponse])
async def list_problems(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Aktif problemleri listele"""
    problem_service = ProblemService(db)
    problems = problem_service.get_active_problems(limit=limit)
    
    return [
        ProblemResponse(
            id=p.id,
            problem_type=p.problem_type.value,
            vm_id=p.vm_id,
            severity=p.severity,
            status=p.status.value,
            description=p.description,
            metadata=p.problem_metadata,
            created_at=p.created_at.isoformat(),
        )
        for p in problems
    ]


@router.post("/problems/check")
async def check_problems(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Problem kontrolü yap (Admin only)"""
    problem_service = ProblemService(db)
    problems = await problem_service.check_and_create_problems()
    
    return {
        "message": f"{len(problems)} yeni problem tespit edildi",
        "problems_count": len(problems),
    }


@router.post("/problems/{problem_id}/acknowledge")
async def acknowledge_problem(
    problem_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Problemi onayla"""
    problem_service = ProblemService(db)
    problem = problem_service.acknowledge_problem(problem_id, current_user.id)
    
    if not problem:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Problem bulunamadı",
        )
    
    return ProblemResponse(
        id=problem.id,
        problem_type=problem.problem_type.value,
        vm_id=problem.vm_id,
        severity=problem.severity,
        status=problem.status.value,
        description=problem.description,
        metadata=problem.problem_metadata,
        created_at=problem.created_at.isoformat(),
    )


@router.post("/problems/node-exporter/install")
async def install_node_exporter_for_problems(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Node-exporter yüklü olmayan tüm VM'lere node-exporter yükle (Admin only) - REMOVED"""
    # Node-exporter feature removed
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Node Exporter özelliği kaldırıldı. Bu endpoint artık desteklenmiyor.",
    )

