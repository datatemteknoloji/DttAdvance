from fastapi import APIRouter
from app.api.v1.grafana import routes

router = APIRouter()
router.include_router(routes.router, prefix="/grafana", tags=["grafana"])






















