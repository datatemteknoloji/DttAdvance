from fastapi import APIRouter
from app.api.v1.vm import routes
from app.api.v1.vm import routes_monitoring

router = APIRouter()
router.include_router(routes.router, prefix="/vms", tags=["vms"])
router.include_router(routes_monitoring.router, prefix="/vms", tags=["vm-monitoring"])










