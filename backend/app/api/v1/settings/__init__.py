from app.api.v1.settings import routes, pgcrypto_routes
from fastapi import APIRouter

router = APIRouter()
router.include_router(routes.router)
router.include_router(pgcrypto_routes.router)  # No prefix needed, already under /settings




