"""Construcción compartida de proveedores LLM configurados en la aplicación."""

import logging

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from app.core.config import settings
from app.core.observability import current_request_id, request_log_context

logger = logging.getLogger(__name__)


def build_llm(provider: str, model: str):
    """Crea un cliente LLM con la configuración y credenciales existentes."""
    provider = provider.lower().strip()
    api_key = settings.get_api_key(provider)
    if not api_key:
        logger.warning(
            "API key no configurada para el proveedor '%s'; se omite request_id=%s.",
            provider,
            current_request_id(),
            extra=request_log_context(),
        )
        return None

    if provider == "groq":
        return ChatGroq(
            model=model,
            groq_api_key=api_key,
            temperature=settings.llm_temperature,
        )

    if provider == "gemini":
        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=api_key,
            temperature=settings.llm_temperature,
        )

    raise ValueError(f"Proveedor LLM no soportado: {provider}")
