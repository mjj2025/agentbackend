"""API routes package."""
from app.api.chat import router as chat_router
from app.api.files import router as files_router

__all__ = ["chat_router", "files_router"]
