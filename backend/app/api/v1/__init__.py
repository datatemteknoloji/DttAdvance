from fastapi import APIRouter
from app.api.v1 import auth, vcenter, vm, export, grafana, logs, problems, jobs, iam, settings, announcements, mfa, sso, docs, profile, backup, email, dev_tools, vmperformance, license, about

api_router = APIRouter()

# Health check endpoint - for CSRF token initialization
@api_router.get("/health")
async def health():
    """Health check endpoint - also used for CSRF token cookie initialization"""
    return {"status": "healthy"}

api_router.include_router(auth.router)
api_router.include_router(vcenter.router)
api_router.include_router(vm.router)
api_router.include_router(export.router)
api_router.include_router(grafana.router)
api_router.include_router(logs.router, prefix="/logs", tags=["logs"])
# Audit log endpoint at root level (for TestHTML5ConsoleDialog)
from app.api.v1.logs.routes import create_audit_log, AuditLogCreateRequest
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from fastapi import Depends
api_router.add_api_route(
    "/audit-logs",
    create_audit_log,
    methods=["POST"],
    tags=["logs"],
    response_model=dict
)
api_router.include_router(problems.router, prefix="/problems", tags=["problems"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["jobs"])
api_router.include_router(iam.router)
api_router.include_router(settings.router, prefix="/settings", tags=["settings"])
api_router.include_router(announcements.router, tags=["announcements"])
api_router.include_router(mfa.router)
api_router.include_router(sso.router)
api_router.include_router(docs.router)
api_router.include_router(profile.router, prefix="/profile", tags=["profile"])
api_router.include_router(backup.router, prefix="/backup", tags=["backup"])
api_router.include_router(email.router)
api_router.include_router(dev_tools.router)
api_router.include_router(vmperformance.router, prefix="/vmperformance", tags=["vmperformance"])
api_router.include_router(license.router)
api_router.include_router(about.router)


