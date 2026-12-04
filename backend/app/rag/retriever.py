import logging
from functools import lru_cache

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_postgres import PGVector

from app.contracts.context import RetrievedContext, RetrievedContextItem
from app.core.config import settings
from app.core.observability import (
    current_request_id,
    record_error,
    request_log_context,
)
from app.database.connection import get_engine

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_vector_store() -> PGVector | None:
    if not settings.gemini_api_key or not settings.database_url:
        logger.warning(
            "RAG deshabilitado por configuración request_id=%s.",
            current_request_id(),
            extra=request_log_context(),
        )
        return None

    embeddings = GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        google_api_key=settings.gemini_api_key,
    )
    return PGVector(
        embeddings=embeddings,
        collection_name=settings.rag_collection_name,
        connection=get_engine(),
        use_jsonb=True,
        create_extension=False,
    )


def retrieve_context(question: str, k: int | None = None) -> RetrievedContext:
    try:
        vector_store = get_vector_store()
        if vector_store is None:
            return RetrievedContext()

        top_k = k or settings.rag_top_k
        docs = vector_store.similarity_search(question, k=top_k)
        if not docs:
            return RetrievedContext()

        return RetrievedContext(
            items=[
                RetrievedContextItem(
                    content=doc.page_content.strip(),
                    source=str(doc.metadata.get("source", "contexto")),
                    metadata=doc.metadata,
                )
                for doc in docs
            ]
        )
    except Exception as exc:
        record_error("rag")
        logger.error(
            "RAG retrieval failed; continuing without retrieved context error_type=%s request_id=%s",
            type(exc).__name__,
            current_request_id(),
            extra=request_log_context(),
        )
        return RetrievedContext()
