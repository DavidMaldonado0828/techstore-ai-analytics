import logging
from functools import lru_cache

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_postgres import PGVector

from app.core.config import settings
from app.database.connection import get_engine

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_vector_store() -> PGVector | None:
    if not settings.gemini_api_key or not settings.database_url:
        logger.warning(
            "RAG deshabilitado: falta GEMINI_API_KEY o DATABASE_URL en configuración."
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


def retrieve_context(question: str, k: int | None = None) -> str:
    try:
        vector_store = get_vector_store()
        if vector_store is None:
            return "No hay contexto adicional recuperado."

        top_k = k or settings.rag_top_k
        docs = vector_store.similarity_search(question, k=top_k)
        if not docs:
            return "No se encontraron ejemplos o reglas adicionales relevantes."

        sections: list[str] = []
        for idx, doc in enumerate(docs, 1):
            source = doc.metadata.get("source", "contexto")
            sections.append(f"[{idx} | {source}]\n{doc.page_content.strip()}")

        return "\n\n---\n\n".join(sections)
    except Exception as exc:
        logger.warning(
            "No se pudo recuperar contexto RAG (se continúa sin RAG): %s", exc
        )
        return "No hay contexto adicional recuperado."
