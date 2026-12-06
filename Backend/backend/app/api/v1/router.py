from fastapi import APIRouter, Depends
from app.core.auth import require_login
from .health import public as health_public, router as health_router
from .auth import router as auth_router
from .documents import router as documents_router
from .chapters import router as chapters_router
from .questions import router as questions_router
from .chat import router as chat_router
from .ocr import router as ocr_router
from .media import router as media_router

api_router = APIRouter()

# Open: uptime checks and the login itself. Everything else needs the shared password (when one is set).
api_router.include_router(health_public, tags=["health"])
api_router.include_router(auth_router, tags=["auth"])
locked = [Depends(require_login)]
api_router.include_router(health_router, tags=["settings"], dependencies=locked)
api_router.include_router(documents_router, tags=["documents"], dependencies=locked)
api_router.include_router(chapters_router, tags=["chapters"], dependencies=locked)
api_router.include_router(questions_router, tags=["questions"], dependencies=locked)
api_router.include_router(chat_router, tags=["chat"], dependencies=locked)
api_router.include_router(ocr_router, tags=["ocr"], dependencies=locked)
api_router.include_router(media_router, tags=["media"], dependencies=locked)
