from fastapi import APIRouter
from app.api.v1.export import routes

router = APIRouter()
router.include_router(routes.router, prefix="/export", tags=["export"])










