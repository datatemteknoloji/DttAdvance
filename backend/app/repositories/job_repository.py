from sqlalchemy.orm import Session
from typing import List, Optional
from app.models.job import ScheduledJob


class ScheduledJobRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(self) -> List[ScheduledJob]:
        return self.db.query(ScheduledJob).all()
    
    def get_by_id(self, job_id: int) -> Optional[ScheduledJob]:
        return self.db.query(ScheduledJob).filter(ScheduledJob.id == job_id).first()
    
    def create(self, job: ScheduledJob) -> ScheduledJob:
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job
    
    def update(self, job: ScheduledJob) -> ScheduledJob:
        self.db.commit()
        self.db.refresh(job)
        return job
    
    def delete(self, job_id: int) -> bool:
        job = self.get_by_id(job_id)
        if job:
            self.db.delete(job)
            self.db.commit()
            return True
        return False








