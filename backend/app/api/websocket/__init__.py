from fastapi import APIRouter
from app.api.websocket import routes

router = APIRouter()
# Prefix'i kaldırıyoruz, path'i doğrudan /ws olarak routes içinde tanımlayacağız
router.include_router(routes.router, tags=["websocket"])










