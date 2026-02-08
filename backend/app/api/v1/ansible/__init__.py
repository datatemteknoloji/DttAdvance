from fastapi import APIRouter
from app.api.v1.ansible import routes

router = APIRouter()
router.include_router(routes.router, prefix="/ansible", tags=["ansible"])








