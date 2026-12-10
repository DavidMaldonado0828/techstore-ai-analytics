import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.observability import current_request_id, request_log_context
from app.database.connection import test_connection

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", summary="Verificar estado del servicio y conexión a Neon")
def health():
    try:
        db_info = test_connection()
        return {
            "status": "healthy",
            "database": db_info,
            "llm_model": settings.LLM_MODEL,
        }
    except Exception as exc:
        logger.error(
            "Health database check failed error_type=%s request_id=%s",
            type(exc).__name__,
            current_request_id(),
            extra=request_log_context(),
        )
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "database": {"error": "Database check unavailable"},
                "llm_model": settings.LLM_MODEL,
            },
        )
