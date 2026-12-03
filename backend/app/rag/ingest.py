import logging
from pathlib import Path

from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings
from app.rag.examples import SQL_EXAMPLES

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DOCS_DIR = PROJECT_ROOT / "docs"
DOC_FILES = (
    "business_rules.md",
    "database_schema.md",
    "glossary.md",
)


def build_documents() -> list[Document]:
    documents: list[Document] = []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=150,
    )

    for filename in DOC_FILES:
        file_path = DOCS_DIR / filename
        if not file_path.exists():
            logger.warning("Archivo de documentación no encontrado: %s", file_path)
            continue

        content = file_path.read_text(encoding="utf-8")
        chunks = splitter.create_documents(
            texts=[content],
            metadatas=[{"source": f"docs/{filename}", "type": "documentation"}],
        )
        documents.extend(chunks)

    for example in SQL_EXAMPLES:
        text = (
            f"Ejemplo SQL ({example['topic']}):\n"
            f"Pregunta típica: {example['question']}\n"
            f"Regla de negocio: {example['rule']}\n"
            f"SQL de referencia:\n{example['sql']}"
        )
        documents.append(
            Document(
                page_content=text,
                metadata={"source": "sql_example", "topic": example["topic"]},
            )
        )

    return documents


def ingest_documents() -> int:
    db_url = settings.database_admin_url or settings.database_url
    if not db_url:
        raise RuntimeError(
            "Debes configurar DATABASE_ADMIN_URL (o DATABASE_URL con permisos de escritura) para ingestar."
        )
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY es obligatoria para generar embeddings.")

    connection_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    embeddings = GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        google_api_key=settings.gemini_api_key,
    )
    documents = build_documents()

    vector_store = PGVector(
        embeddings=embeddings,
        collection_name=settings.rag_collection_name,
        connection=connection_url,
        use_jsonb=True,
        pre_delete_collection=True,
        create_extension=False,
    )
    vector_store.add_documents(documents)
    logger.info(
        "Ingesta RAG completada: %d documentos indexados en la colección '%s'.",
        len(documents),
        settings.rag_collection_name,
    )
    return len(documents)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    total = ingest_documents()
    print(f"Documentos indexados correctamente en pgvector: {total}")
