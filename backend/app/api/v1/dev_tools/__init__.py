from fastapi import APIRouter
from app.api.v1.dev_tools import routes

router = APIRouter()
router.include_router(routes.router, prefix="/dev-tools", tags=["dev-tools"])

