from fastapi import APIRouter
from app.api.v1.auth import routes

router = APIRouter()
router.include_router(routes.router, prefix="/auth", tags=["auth"])










