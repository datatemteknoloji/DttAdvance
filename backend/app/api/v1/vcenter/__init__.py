from fastapi import APIRouter
from app.api.v1.vcenter import routes

router = APIRouter()
router.include_router(routes.router, prefix="/vcenters", tags=["vcenters"])










