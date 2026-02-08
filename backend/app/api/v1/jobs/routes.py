from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin
from app.models.user import User
from app.models.job import ScheduledJob, JobType, JobStatus
from app.services.vm_service import VMService
from app.services.problem_service import ProblemService
from app.core.audit import AuditService
from app.core.logging import get_logger
import os
import asyncio

router = APIRouter()
logger = get_logger(__name__)


class JobCreate(BaseModel):
    name: str
    description: Optional[str] = None
    job_type: str
    script_id: Optional[int] = None
    schedule_cron: Optional[str] = None
    config: Optional[dict] = None


class JobResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    job_type: str
    script_id: Optional[int]
    schedule_cron: Optional[str]
    is_active: bool
    last_run_at: Optional[str]
    last_run_status: Optional[str]
    config: Optional[dict]
    created_at: str
    
    class Config:
        from_attributes = True


class JobRunRequest(BaseModel):
    job_id: int
    target_vms: Optional[List[int]] = None  # None = all applicable VMs


@router.post("/jobs", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
async def create_job(
    job_data: JobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Yeni job oluştur (Admin only)"""
    from app.repositories.job_repository import ScheduledJobRepository
    
    job_repo = ScheduledJobRepository(db)
    
    try:
        job_type = JobType(job_data.job_type)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Geçersiz job_type: {job_data.job_type}",
        )
    
    job = ScheduledJob(
        name=job_data.name,
        description=job_data.description,
        job_type=job_type,
        script_id=job_data.script_id,
        schedule_cron=job_data.schedule_cron,
        is_active=True,
        config=job_data.config,
        created_by=current_user.id,
    )
    
    job = job_repo.create(job)
    
    # Audit log
    audit_service = AuditService()
    audit_service.log_action(
        db=db,
        user_id=current_user.id,
        action="job_created",
        resource_type="scheduled_job",
        resource_id=str(job.id),
    )
    
    return JobResponse(
        id=job.id,
        name=job.name,
        description=job.description,
        job_type=job.job_type.value,
        script_id=job.script_id,
        schedule_cron=job.schedule_cron,
        is_active=job.is_active,
        last_run_at=job.last_run_at.isoformat() if job.last_run_at else None,
        last_run_status=job.last_run_status.value if job.last_run_status else None,
        config=job.config,
        created_at=job.created_at.isoformat(),
    )


@router.get("/jobs", response_model=List[JobResponse])
async def list_jobs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Job listesi"""
    from app.repositories.job_repository import ScheduledJobRepository
    
    job_repo = ScheduledJobRepository(db)
    jobs = job_repo.get_all()
    
    return [
        JobResponse(
            id=j.id,
            name=j.name,
            description=j.description,
            job_type=j.job_type.value,
            script_id=j.script_id,
            schedule_cron=j.schedule_cron,
            is_active=j.is_active,
            last_run_at=j.last_run_at.isoformat() if j.last_run_at else None,
            last_run_status=j.last_run_status.value if j.last_run_status else None,
            config=j.config,
            created_at=j.created_at.isoformat(),
        )
        for j in jobs
    ]


@router.post("/jobs/{job_id}/run")
async def run_job(
    job_id: int,
    request: JobRunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Job'u manuel olarak çalıştır (Admin only)"""
    from app.repositories.job_repository import ScheduledJobRepository
    
    job_repo = ScheduledJobRepository(db)
    job = job_repo.get_by_id(job_id)
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job bulunamadı",
        )
    
    vm_service = VMService(db)
    problem_service = ProblemService(db)
    
    # Determine target VMs based on job type
    if job.job_type == JobType.NODE_EXPORTER_CHECK:
        # Node-exporter feature removed
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Node Exporter özelliği kaldırıldı. Bu job tipi artık desteklenmiyor.",
        )
    
    elif job.job_type == JobType.HIGH_CPU_MEMORY_REPORT:
        # This would require Prometheus query - for now, return a placeholder
        # TODO: Implement Prometheus query for CPU/Memory usage
        return {
            "message": "CPU/Memory raporu özelliği yakında eklenecek",
            "execution_id": None,
        }
    
    elif job.job_type == JobType.CUSTOM and job.script_id:
        # Ansible execution removed - return error
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Ansible execution özelliği kaldırıldı. Custom script execution artık desteklenmiyor.",
        )
    
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Job tipi desteklenmiyor veya script_id eksik",
        )

